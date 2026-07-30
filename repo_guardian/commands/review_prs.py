"""Post AI-generated review comments on open PRs. Auto-merge is opt-in and off
by default -- a review verdict alone should not silently merge code.

The prompt forces the model to separate BLOCKING issues from non-blocking
SUGGESTIONS, and ties the verdict directly to whether any blocking issue was
listed. This prevents the old failure mode where the model called a PR
"correct and complete", raised only optional suggestions, and then still
output "It cannot be merged." with nothing in the review to support it.
"""
import re
import time

from ..ai_providers import analyze_with_ai_fallback
from ..github_client import get_repo
from .. import console

REVIEW_MARKER = "Issue Resolution Check"
VERDICT_RE = re.compile(r"VERDICT:\s*(MERGE|DO_NOT_MERGE)", re.IGNORECASE)


def _build_prompt(pr, conflict_status: str, combined_diff: str) -> str:
    return f"""You are a strict, uncompromising code reviewer and security auditor.
Do not give the benefit of the doubt, but do not invent problems either --
your verdict must be justified by what you actually list as blocking.

PR Title: {pr.title}
PR Description: {pr.body or "No description provided."}
Merge Conflict Status: {conflict_status}

Code Changes (Diff):
{combined_diff}

Provide a review structured with exactly these sections:

1. **Issue Resolution Check**: Does this PR completely and correctly solve the
   described problem, without side effects?
2. **Merge Conflict Status**: Address whether a conflict exists and the root
   cause if so.
3. **Blocking Issues**: Syntax errors, logic bugs, missing required tests for
   security/critical-path changes, security vulnerabilities, or broken
   requirements that MUST be fixed before merge. If there are none, write
   exactly: None.
4. **Suggestions (non-blocking)**: Optional improvements -- style, logging,
   nice-to-haves, follow-up hardening. These must never cause a rejection on
   their own. If none, write: None.

CRITICAL RULES:
- No emojis.
- Section 3 (Blocking Issues) and section 4 (Suggestions) must not overlap --
  anything you'd only ask for as a "consider adding" or "nice to have" belongs
  in Suggestions, not Blocking Issues.
- Your verdict MUST be consistent with section 3: if Blocking Issues is
  "None", the verdict MUST be MERGE. If Blocking Issues lists at least one
  item, the verdict MUST be DO_NOT_MERGE. Do not let section 4 (Suggestions)
  influence the verdict.
- At the very bottom, on its own line, output exactly one of:
  VERDICT: MERGE
  VERDICT: DO_NOT_MERGE
"""


def _extract_verdict(review_comment: str):
    """Returns True (merge), False (do not merge), or None (couldn't parse)."""
    match = VERDICT_RE.search(review_comment)
    if not match:
        return None
    return match.group(1).upper() == "MERGE"


def review_open_pull_requests(auto_merge: bool = False, delay_seconds: int = 5) -> None:
    repo = get_repo()
    open_prs = list(repo.get_pulls(state="open"))

    for pr in open_prs:
        console.rule(f"PR #{pr.number}: {pr.title}")

        comments = list(pr.get_issue_comments())
        already_reviewed = any(REVIEW_MARKER in c.body for c in comments)
        commits = list(pr.get_commits())
        latest_commit_time = commits[-1].commit.author.date if commits else None

        if already_reviewed and latest_commit_time:
            last_review_time = max(
                (c.created_at for c in comments if REVIEW_MARKER in c.body), default=None
            )
            if last_review_time and last_review_time >= latest_commit_time:
                console.info("Skipping: already reviewed, no new commits since.")
                continue

        mergeable = pr.mergeable
        conflict_status = "No merge conflicts detected."
        if mergeable is False:
            conflict_status = "Merge conflict exists; cannot be cleanly merged automatically."
        elif mergeable is None:
            conflict_status = "Merge status still computing by GitHub; check manually."

        diff_data = [f"File: {f.filename}\nPatch:\n{f.patch}\n" for f in pr.get_files()]
        combined_diff = "\n".join(diff_data)

        prompt = _build_prompt(pr, conflict_status, combined_diff)

        try:
            review_comment = analyze_with_ai_fallback(prompt)
            console.info("Posting review comment...")
            pr.create_issue_comment(review_comment)

            verdict = _extract_verdict(review_comment)

            if verdict is None:
                console.warn(
                    f"PR #{pr.number}: could not parse a VERDICT line from the AI response. "
                    f"Treating as not-approved -- check the comment manually."
                )
            elif verdict is True:
                if auto_merge and mergeable is True:
                    console.info(f"--auto-merge set and PR approved. Merging PR #{pr.number}...")
                    try:
                        pr.merge(commit_message=f"Auto-merging PR #{pr.number} via repo-guardian")
                        console.success(f"Merged PR #{pr.number}.")
                    except Exception as merge_err:
                        console.error(f"Merge failed: {console.short_error(merge_err)}")
                else:
                    console.success(
                        f"PR #{pr.number} approved. Auto-merge is off (or not mergeable) -- merge manually."
                    )
            else:
                console.warn(f"PR #{pr.number} did not pass review (blocking issue(s) found).")

        except Exception as err:
            console.error(f"PR #{pr.number}: {console.short_error(err)}")

        time.sleep(delay_seconds)

    console.rule("Done reviewing PRs")
