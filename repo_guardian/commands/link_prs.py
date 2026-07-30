"""Link open PRs to the issues they solve, using AI analysis cached by commit SHA
so re-runs don't re-spend tokens on unchanged PRs.

Brought up to the same standard as review_prs.py: diff size is capped to
avoid 413 errors, a single PR can be targeted with --pr (bypassing the SHA
cache so you can re-test one PR cheaply), --dry-run previews changes without
writing to GitHub, and every run is logged to a local JSONL file.
"""
import re

from ..ai_providers import analyze_with_ai_fallback
from ..github_client import get_repo
from .. import memory
from .. import console
from .. import logs

MEMORY_KEY = "pr_issue_links"

MATCH_BLOCK_RE = re.compile(
    r"ISSUE_MATCH:\s*#?(\d+)\s*"
    r"STATUS:\s*(FULL|PARTIAL)\s*"
    r"EXPLANATION:\s*(.+?)(?=ISSUE_MATCH:|\Z)",
    re.IGNORECASE | re.DOTALL,
)


def _parse_matches(ai_response: str) -> dict:
    """Regex-based parser: each match block is captured as one unit instead of
    the old line-by-line splitting, which was fragile against multi-line
    explanations or slightly reordered fields."""
    matches = {}
    if "NO_MATCH" in ai_response and not MATCH_BLOCK_RE.search(ai_response):
        return matches
    for m in MATCH_BLOCK_RE.finditer(ai_response):
        issue_num = int(m.group(1))
        status = m.group(2).upper()
        explanation = m.group(3).strip()
        matches[issue_num] = {"status": status, "explanation": explanation}
    return matches


def _build_combined_diff(pr, max_diff_chars: int, max_files: int = 10) -> str:
    diff_snippets = [f"File: {f.filename}\nPatch:\n{f.patch}\n" for f in pr.get_files()]
    combined = "\n".join(diff_snippets[:max_files])
    if len(combined) > max_diff_chars:
        console.warn(
            f"Diff is {len(combined)} chars, trimming to {max_diff_chars} "
            f"to stay under the AI provider's per-request token limit."
        )
        combined = combined[:max_diff_chars] + "\n\n[...diff truncated to fit token budget...]"
    return combined


def link_prs_and_issues(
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

    open_issues = [i for i in repo.get_issues(state="open") if not i.pull_request]

    if not open_issues:
        console.info("No open issues to link against.")
        return

    mem = memory.load(MEMORY_KEY)

    for pr in open_prs:
        console.rule(f"PR #{pr.number}: {pr.title}")
        commits = list(pr.get_commits())
        if not commits:
            continue
        latest_sha = commits[-1].sha

        cached = mem.get(str(pr.number), {})
        if pr_number is None and cached.get("last_analyzed_sha") == latest_sha:
            console.info(f"[cache hit] No new commits since last analysis (SHA {latest_sha[:7]}). Skipping AI call.")
            logs.log_event("link_prs", {
                "pr_number": pr.number, "title": pr.title, "action": "skipped_cached",
            })
            continue

        pr_body = pr.body or "No description provided."
        combined_diff = _build_combined_diff(pr, max_diff_chars)

        issues_summary = "\n".join(
            f"Issue #{i.number}: {i.title}\nDescription: {i.body or 'None'}\n---"
            for i in open_issues
        )

        prompt = f"""You are an expert technical project manager. Determine which of the open issues
below this Pull Request addresses, fully or partially.

Pull Request #{pr.number}
Title: {pr.title}
Description: {pr_body}

Code Changes (Diff):
{combined_diff}

Open Issues:
{issues_summary}

For each issue this PR addresses, output a block in exactly this format:
ISSUE_MATCH: [Issue Number]
STATUS: [FULL or PARTIAL]
EXPLANATION: [1-2 sentences on what work was done]

If none match, output exactly: NO_MATCH
Do not use emojis."""

        console.info("Running AI analysis...")
        log_record = {"pr_number": pr.number, "title": pr.title, "dry_run": dry_run}

        try:
            ai_response = analyze_with_ai_fallback(prompt)
            matches = _parse_matches(ai_response)
            log_record["matches"] = {k: v["status"] for k, v in matches.items()}

            existing_links = re.findall(r"(Closes|Fixes part of) #(\d+)", pr_body, re.IGNORECASE)
            existing_nums = {int(n) for _, n in existing_links}

            updated_body = pr_body
            new_link_lines = []
            planned_actions = []

            for old_num in existing_nums:
                if old_num not in matches:
                    updated_body = re.sub(rf"(Closes|Fixes part of) #{old_num}\b", "", updated_body)
                    target = next((i for i in open_issues if i.number == old_num), None)
                    if target:
                        planned_actions.append(f"Remove stale link to #{old_num}, comment on that issue.")
                        if not dry_run:
                            target.create_comment(
                                f"PR #{pr.number} was previously linked here, but re-verification found "
                                f"it no longer matches this issue. Link removed."
                            )

            for issue_num, data in matches.items():
                target = next((i for i in open_issues if i.number == issue_num), None)
                if not target:
                    continue
                tag = f"Closes #{issue_num}" if data["status"] == "FULL" else f"Fixes part of #{issue_num}"
                if tag not in updated_body:
                    updated_body = re.sub(rf"(Closes|Fixes part of) #{issue_num}\b", "", updated_body)
                    new_link_lines.append(tag)

                    already_commented = any(
                        f"PR #{pr.number}" in c.body for c in target.get_comments()
                    )
                    if not already_commented:
                        planned_actions.append(f"Add '{tag}', comment on issue #{issue_num}.")
                        if not dry_run:
                            target.create_comment(
                                f"**Linked PR:** #{pr.number} ({pr.title})\n"
                                f"**Resolution:** {data['status']}\n"
                                f"**Details:** {data['explanation']}\n\n{pr.html_url}"
                            )

            cleaned = "\n".join(l for l in updated_body.splitlines() if l.strip())
            if new_link_lines:
                cleaned += "\n\n" + "\n".join(new_link_lines)

            body_changed = cleaned.strip() != pr_body.strip()

            if dry_run:
                if planned_actions:
                    console.info("[dry-run] Would do:")
                    for a in planned_actions:
                        console.info(f"  - {a}")
                else:
                    console.info("[dry-run] No changes needed.")
                if body_changed:
                    console.info("[dry-run] Would update PR description.")
                log_record["action"] = "dry_run_preview"
                log_record["planned_actions"] = planned_actions
                logs.log_event("link_prs", log_record)
                continue

            if body_changed:
                pr.edit(body=cleaned)
                console.success(f"Updated PR #{pr.number} description.")

            mem[str(pr.number)] = {
                "last_analyzed_sha": latest_sha,
                "title": pr.title,
                "matches": matches,
            }
            memory.save(MEMORY_KEY, mem)

            log_record["action"] = "linked"
            logs.log_event("link_prs", log_record)

        except Exception as err:
            console.error(f"PR #{pr.number}: {console.short_error(err)}")
            log_record["action"] = "error"
            log_record["error"] = console.short_error(err)
            logs.log_event("link_prs", log_record)

    console.rule("Done linking PRs and issues")
