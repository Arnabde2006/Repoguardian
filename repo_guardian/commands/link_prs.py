"""Link open PRs to the issues they solve, using AI analysis cached by commit SHA
so re-runs don't re-spend tokens on unchanged PRs."""
import re

from ..ai_providers import analyze_with_ai_fallback
from ..github_client import get_repo
from .. import memory

MEMORY_KEY = "pr_issue_links"


def _parse_matches(ai_response: str) -> dict:
    matches = {}
    if "NO_MATCH" in ai_response:
        return matches
    for block in ai_response.split("ISSUE_MATCH:")[1:]:
        lines = block.strip().splitlines()
        if not lines:
            continue
        try:
            issue_num = int(lines[0].strip().replace("#", ""))
            status_line = next(l for l in lines if "STATUS:" in l).upper()
            explanation = "\n".join(
                l for l in lines if "EXPLANATION:" in l
            ).replace("EXPLANATION:", "").strip()
            matches[issue_num] = {
                "status": "FULL" if "FULL" in status_line else "PARTIAL",
                "explanation": explanation,
            }
        except Exception:
            continue
    return matches


def link_prs_and_issues() -> None:
    repo = get_repo()
    open_prs = list(repo.get_pulls(state="open"))
    open_issues = [i for i in repo.get_issues(state="open") if not i.pull_request]

    if not open_issues:
        print("No open issues to link against.")
        return

    mem = memory.load(MEMORY_KEY)

    for pr in open_prs:
        print(f"Checking PR #{pr.number}: {pr.title}")
        commits = list(pr.get_commits())
        if not commits:
            continue
        latest_sha = commits[-1].sha

        cached = mem.get(str(pr.number), {})
        if cached.get("last_analyzed_sha") == latest_sha:
            print(f"  [cache hit] No new commits since last analysis (SHA {latest_sha[:7]}). Skipping AI call.")
            continue

        pr_body = pr.body or "No description provided."
        diff_snippets = []
        for f in pr.get_files():
            diff_snippets.append(f"File: {f.filename}\nPatch:\n{f.patch}\n")
        combined_diff = "\n".join(diff_snippets[:10])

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

For each issue this PR addresses, output a block:
ISSUE_MATCH: [Issue Number]
STATUS: [FULL or PARTIAL]
EXPLANATION: [1-2 sentences on what work was done]

If none match, output exactly: NO_MATCH
Do not use emojis."""

        print("  Running AI analysis...")
        ai_response = analyze_with_ai_fallback(prompt)
        matches = _parse_matches(ai_response)

        existing_links = re.findall(r"(Closes|Fixes part of) #(\d+)", pr_body, re.IGNORECASE)
        existing_nums = {int(n) for _, n in existing_links}

        updated_body = pr_body
        new_link_lines = []

        for old_num in existing_nums:
            if old_num not in matches:
                updated_body = re.sub(rf"(Closes|Fixes part of) #{old_num}\b", "", updated_body)
                target = next((i for i in open_issues if i.number == old_num), None)
                if target:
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
                    target.create_comment(
                        f"**Linked PR:** #{pr.number} ({pr.title})\n"
                        f"**Resolution:** {data['status']}\n"
                        f"**Details:** {data['explanation']}\n\n{pr.html_url}"
                    )

        cleaned = "\n".join(l for l in updated_body.splitlines() if l.strip())
        if new_link_lines:
            cleaned += "\n\n" + "\n".join(new_link_lines)

        if cleaned.strip() != pr_body.strip():
            pr.edit(body=cleaned)
            print(f"  Updated PR #{pr.number} description.")

        mem[str(pr.number)] = {
            "last_analyzed_sha": latest_sha,
            "title": pr.title,
            "matches": matches,
        }
        memory.save(MEMORY_KEY, mem)

    print("Done linking PRs and issues.")
