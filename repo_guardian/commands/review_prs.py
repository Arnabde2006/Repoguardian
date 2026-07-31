"""Post AI-generated review comments on open PRs. Auto-merge is opt-in and off
by default -- a review verdict alone should not silently merge code.

The prompt forces the model to separate BLOCKING issues from non-blocking
SUGGESTIONS, and ties the verdict directly to whether any blocking issue was
listed. It fetches the actual body of any issue the PR claims to close (via
"Closes #N" / "Fixes #N" / "Resolves #N" in the description) so the
"Issue Resolution Check" is graded against the issue's real requirements, not
just the PR author's own description of what they did.

CI/CD status is fetched from GitHub's Checks API and Statuses API and is
enforced IN CODE, not just mentioned in the prompt -- a failing CI run forces
DO_NOT_MERGE regardless of what the AI says.

Diff size sent to the AI is capped to avoid 413 "request too large" errors.
Every run (including dry-run and errors) is logged to a local JSONL file via
repo_guardian.logs, and a single PR can be targeted directly with --pr.
"""
import re
import time

from ..ai_providers import analyze_with_ai_fallback
from ..github_client import get_repo
from .. import console
from .. import logs

REVIEW_MARKER = "Issue Resolution Check"
VERDICT_RE = re.compile(r"VERDICT:\s*(MERGE|DO_NOT_MERGE)", re.IGNORECASE)
CLOSES_RE = re.compile(
    r"\b(?:closes?|fix(?:es)?(?:\s+part\s+of)?|resolves?)\s*:?\s*#(\d+)",
    re.IGNORECASE,
)


def _find_linked_issue_numbers(pr_body: str) -> list:
    numbers = {int(n) for n in CLOSES_RE.findall(pr_body or "")}
    return sorted(numbers)


def _fetch_linked_issues_text(repo, pr_body: str) -> str:
    numbers = _find_linked_issue_numbers(pr_body)
    if not numbers:
        return "No linked issue found in the PR description (no Closes/Fixes/Resolves #N)."

    blocks = []
    for num in numbers:
        try:
            issue = repo.get_issue(num)
            blocks.append(
                f"Issue #{issue.number}: {issue.title}\n"
                f"Description:\n{issue.body or 'No description provided.'}"
            )
        except Exception as e:
            blocks.append(f"Issue #{num}: could not be fetched ({console.short_error(e)})")
    return "\n---\n".join(blocks)


def _get_ci_status(repo, sha: str):
    states = []
    detail_lines = []

    try:
        commit = repo.get_commit(sha)
    except Exception as e:
        return "unknown", f"Could not fetch commit: {console.short_error(e)}"

    try:
        combined = commit.get_combined_status()
        if combined.total_count > 0:
            states.append(combined.state)
            detail_lines.append(f"Statuses API: {combined.state} ({combined.total_count} status(es))")
    except Exception:
        pass

    try:
        runs = list(commit.get_check_runs())
        if runs:
            conclusions = [r.conclusion for r in runs]
            names_and_conclusions = [f"{r.name}={r.conclusion or 'in_progress'}" for r in runs]
            detail_lines.append("Check runs: " + ", ".join(names_and_conclusions))

            if any(c in ("failure", "timed_out", "cancelled", "action_required") for c in conclusions):
                states.append("failure")
            elif any(c is None for c in conclusions):
                states.append("pending")
            elif all(c in ("success", "neutral", "skipped") for c in conclusions):
                states.append("success")
            else:
                states.append("unknown")
    except Exception:
        pass

    if not states:
        return "unknown", "No CI checks or statuses found on the latest commit."
    if "failure" in states or "error" in states:
        overall = "failure"
    elif "pending" in states:
        overall = "pending"
    elif all(s == "success" for s in states):
        overall = "success"
    else:
        overall = "unknown"

    return overall, "; ".join(detail_lines) if detail_lines else overall


def _build_combined_diff(pr, max_diff_chars: int) -> str:
    diff_data = [f"File: {f.filename}\nPatch:\n{f.patch}\n" for f in pr.get_files()]
    combined = "\n".join(diff_data)
    if len(combined) > max_diff_chars:
        console.warn(
            f"Diff is {len(combined)} chars, trimming to {max_diff_chars} "
            f"to stay under the AI provider's per-request token limit."
        )
        combined = combined[:max_diff_chars] + "\n\n[...diff truncated to fit token budget...]"
    return combined


def _build_prompt(pr, conflict_status: str, ci_status: str, ci_detail: str, combined_diff: str, linked_issues_text: str) -> str:
    return f"""You are a strict, uncompromising code reviewer and security auditor.
Do not give the benefit of the doubt, but do not invent problems either --
your verdict must be justified by what you actually list as blocking.

PR Title: {pr.title}
PR Description: {pr.body or "No description provided."}
Merge Conflict Status: {conflict_status}
CI/CD Status: {ci_status} ({ci_detail})

Linked Issue(s) this PR claims to close (this is the actual requirement to
check the PR against -- not just the PR author's own description of it):
{linked_issues_text}

Code Changes (Diff):
{combined_diff}

Provide a review structured with exactly these sections:

1. **Issue Resolution Check**: Compare the diff against the Linked Issue(s)
   above, not just the PR description. Does it completely and correctly solve
   what the issue actually asked for, without side effects? If no issue was
   linked, say so explicitly and evaluate against the PR description only.
2. **Merge Conflict Status**: Address whether a conflict exists and the root
   cause if so.
3. **Blocking Issues**: Syntax errors, logic bugs, missing required tests for
   security/critical-path changes, security vulnerabilities, broken
   requirements, any part of the linked issue that is NOT actually addressed
   by this diff, or a failing/pending CI/CD status. A CI/CD Status of
   "failure" is ALWAYS a blocking issue on its own, no matter how clean the
   code looks. If there are no blocking issues, write exactly: None.

   For EACH blocking issue, use this exact sub-format:
   - **File:** <path from the diff, or "N/A" for CI/process issues>
   - **Problem:** <1-2 sentences, specific to this diff, not generic advice>
   - **Fix:**
     ```<language>
     <a concrete, minimal code change that resolves it -- a real snippet the
     author could paste in, not a description of what they should do>
     ```
4. **Suggestions (non-blocking)**: Optional improvements -- style, logging,
   nice-to-haves, follow-up hardening. These must never cause a rejection on
   their own. If none, write: None. Use the same File / Problem / Fix format
   as section 3, including a code snippet, so each suggestion is directly
   actionable rather than vague advice.

CRITICAL RULES:
- No emojis.
- Every Fix must be an actual code snippet in a fenced code block, not a
  sentence describing what to change. If you can't produce a concrete snippet
  for something, it likely belongs in Suggestions rather than Blocking Issues.
- Section 3 (Blocking Issues) and section 4 (Suggestions) must not overlap.
- Your verdict MUST be consistent with section 3: if Blocking Issues is
  "None", the verdict MUST be MERGE. If Blocking Issues lists at least one
  item, the verdict MUST be DO_NOT_MERGE. Do not let section 4 (Suggestions)
  influence the verdict.
- At the very bottom, on its own line, output exactly one of:
  VERDICT: MERGE
  VERDICT: DO_NOT_MERGE
"""


def _extract_verdict(review_comment: str):
    match = VERDICT_RE.search(review_comment)
    if not match:
        return None
    return match.group(1).upper() == "MERGE"


def review_open_pull_requests(
    auto_merge: bool = False,
    delay_seconds: int = 5,
    pr_number: int = None,
    dry_run: bool = False,
    max_diff_chars: int = 15000,
) -> None:
    repo = get_repo()

    if pr_number is not None:
        try:
            open_prs = [repo.get_pull(pr_number)]
        except Exception as e:
            console.error(f"Could not fetch PR #{pr_number}: {console.short_error(e)}")
            return
    else:
        open_prs = list(repo.get_pulls(state="open"))

    for pr in open_prs:
        console.rule(f"PR #{pr.number}: {pr.title}")

        comments = list(pr.get_issue_comments())
        already_reviewed = any(REVIEW_MARKER in c.body for c in comments)
        commits = list(pr.get_commits())
        latest_commit_time = commits[-1].commit.author.date if commits else None
        latest_sha = commits[-1].sha if commits else None

        if already_reviewed and latest_commit_time and pr_number is None:
            last_review_time = max(
                (c.created_at for c in comments if REVIEW_MARKER in c.body), default=None
            )
            if last_review_time and last_review_time >= latest_commit_time:
                console.info("Skipping: already reviewed, no new commits since.")
                logs.log_event("review", {
                    "pr_number": pr.number, "title": pr.title, "action": "skipped_already_reviewed",
                })
                continue

        mergeable = pr.mergeable
        conflict_status = "No merge conflicts detected."
        if mergeable is False:
            conflict_status = "Merge conflict exists; cannot be cleanly merged automatically."
        elif mergeable is None:
            conflict_status = "Merge status still computing by GitHub; check manually."

        if latest_sha:
            ci_status, ci_detail = _get_ci_status(repo, latest_sha)
        else:
            ci_status, ci_detail = "unknown", "No commits found on this PR."
        console.info(f"CI/CD status: {ci_status} ({ci_detail})")

        combined_diff = _build_combined_diff(pr, max_diff_chars)
        linked_issues_text = _fetch_linked_issues_text(repo, pr.body)
        prompt = _build_prompt(pr, conflict_status, ci_status, ci_detail, combined_diff, linked_issues_text)

        log_record = {
            "pr_number": pr.number, "title": pr.title, "ci_status": ci_status,
            "mergeable": mergeable, "dry_run": dry_run, "auto_merge": auto_merge,
        }

        try:
            review_comment = analyze_with_ai_fallback(prompt)
            verdict = _extract_verdict(review_comment)

            if ci_status == "failure":
                if verdict is True:
                    console.warn(
                        f"PR #{pr.number}: AI said MERGE but CI/CD status is 'failure'. Overriding to DO_NOT_MERGE."
                    )
                verdict = False
            elif ci_status == "pending" and verdict is True:
                console.warn(f"PR #{pr.number}: AI said MERGE but CI/CD is still 'pending'. Holding off.")
                verdict = False

            log_record["verdict"] = verdict
            log_record["review_preview"] = review_comment[:500]

            if dry_run:
                console.info("[dry-run] Would post this review comment (not posted):")
                console.info(review_comment[:500] + ("..." if len(review_comment) > 500 else ""))
                console.info(f"[dry-run] Verdict would be: {'MERGE' if verdict else 'DO_NOT_MERGE' if verdict is False else 'UNPARSEABLE'}")
                log_record["action"] = "dry_run_preview"
                logs.log_event("review", log_record)
                time.sleep(delay_seconds)
                continue

            console.info("Posting review comment...")
            pr.create_issue_comment(review_comment)

            if verdict is None:
                console.warn(
                    f"PR #{pr.number}: could not parse a VERDICT line from the AI response. "
                    f"Treating as not-approved -- check the comment manually."
                )
                log_record["action"] = "unparseable_verdict"
            elif verdict is True:
                if auto_merge and mergeable is True:
                    console.info(f"--auto-merge set and PR approved. Merging PR #{pr.number}...")
                    try:
                        pr.merge(commit_message=f"Auto-merging PR #{pr.number} via repo-guardian")
                        console.success(f"Merged PR #{pr.number}.")
                        log_record["action"] = "merged"
                    except Exception as merge_err:
                        console.error(f"Merge failed: {console.short_error(merge_err)}")
                        log_record["action"] = "merge_failed"
                        log_record["error"] = console.short_error(merge_err)
                else:
                    console.success(
                        f"PR #{pr.number} approved. Auto-merge is off (or not mergeable) -- merge manually."
                    )
                    log_record["action"] = "approved_manual_merge"
            else:
                console.warn(f"PR #{pr.number} did not pass review (blocking issue(s) found, or CI not green).")
                log_record["action"] = "rejected"

            logs.log_event("review", log_record)

        except Exception as err:
            console.error(f"PR #{pr.number}: {console.short_error(err)}")
            log_record["action"] = "error"
            log_record["error"] = console.short_error(err)
            logs.log_event("review", log_record)

        time.sleep(delay_seconds)

    console.rule("Done reviewing PRs")
