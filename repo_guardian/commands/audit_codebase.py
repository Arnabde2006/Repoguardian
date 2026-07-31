"""Scan a local project directory, ask AI to find bugs not already covered by open
issues, and file structured GitHub issues for genuinely new findings."""
import json
import os

from ..ai_providers import analyze_with_ai_fallback
from ..github_client import get_repo
from .. import memory
from .. import console

MEMORY_KEY = "codebase_audit"

# NOTE: plain suffixes, not glob patterns -- str.endswith('*.js') never matches
# a real filename, which was the original bug causing "Found 0 files".
DEFAULT_EXTENSIONS = (".js", ".ts", ".py", ".jsx", ".tsx", ".json")
IGNORED_DIRS = {"node_modules", ".git", ".github", ".husky", "dist", "build", "coverage", "venv", "__pycache__"}


def _scan_project(project_dir: str, extensions=DEFAULT_EXTENSIONS, max_files: int = 40, lines_per_file: int = 10, max_chars: int = 12000) -> str:
    if not os.path.exists(project_dir):
        raise SystemExit(f"Path does not exist: {project_dir}")

    code_files = []
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for file in files:
            if file.endswith(extensions):
                code_files.append(os.path.join(root, file))

    console.info(f"Found {len(code_files)} code file(s) under {project_dir}")

    summaries = []
    for path in code_files[:max_files]:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            preview = "\n".join(content.splitlines()[:lines_per_file])
            rel_path = os.path.relpath(path, project_dir)
            summaries.append(f"FILE: {rel_path}\nPreview:\n{preview}\n---")
        except Exception:
            continue
    combined = "\n".join(summaries)
    if len(combined) > max_chars:
        console.warn(
            f"Codebase summary is {len(combined)} chars, trimming to {max_chars} "
            f"to stay under the AI provider's per-request token limit."
        )
        combined = combined[:max_chars] + "\n\n[...truncated to fit token budget...]"
    return combined


def audit_and_create_issues(
    project_dir: str,
    max_bugs: int = 2,
    dry_run: bool = False,
    max_files: int = 40,
    lines_per_file: int = 10,
    max_chars: int = 12000,
) -> None:
    repo = get_repo()
    open_issues = list(repo.get_issues(state="open"))
    existing_titles = [i.title.lower() for i in open_issues if not i.pull_request]

    codebase_summary = _scan_project(project_dir, max_files=max_files, lines_per_file=lines_per_file, max_chars=max_chars)
    if not codebase_summary:
        print("No source files found to audit. Check the path and extensions.")
        return

    prompt = f"""You are a principal senior software engineer and security auditor.
Review the project below and identify up to {max_bugs} high-priority bugs or
vulnerabilities that are NOT already covered by the existing open issues.

Existing Open Issues (do not duplicate):
{json.dumps(existing_titles)}

Project Codebase Overview:
{codebase_summary}

For each bug, output exactly this structure:
TITLE: [SEVERITY] <Module/Endpoint> - <one-line description>
LABELS: <comma separated labels>
1. Bug:
<1-2 sentences>
2. Root Cause:
<explain with file/function detail>
3. Reproduction Steps:
<numbered steps>
4. Impact:
<bullet list>
5. Suggested Fix:
<1 sentence of context, then a fenced code block with the actual corrected
code -- a real snippet someone could paste in, not a description of what to
change. Reference the exact file and function/line from the preview above.>
```<language>
<the fix, as real code>
```
6. Verification:
<checklist>
---ISSUE_BOUNDARY---

If you cannot produce a real, concrete code snippet for the fix, it is not
specific enough to file -- skip that finding rather than describing a fix in
prose.

If no new bugs are found, output exactly: NO_NEW_BUGS
Do not use emojis."""

    console.rule("AI Audit")
    ai_response = analyze_with_ai_fallback(prompt)

    if "NO_NEW_BUGS" in ai_response:
        console.info("No new unique bugs found.")
        return

    for raw in ai_response.split("---ISSUE_BOUNDARY---"):
        if "TITLE:" not in raw:
            continue
        try:
            lines = raw.strip().splitlines()
            title = next(l for l in lines if l.startswith("TITLE:")).replace("TITLE:", "").strip()
            labels_raw = next(l for l in lines if l.startswith("LABELS:")).replace("LABELS:", "").strip()
            labels = [l.strip() for l in labels_raw.split(",") if l.strip()]

            body_lines, capture = [], False
            for line in lines:
                if line.startswith("1. Bug:"):
                    capture = True
                if capture:
                    body_lines.append(line)
            body = "\n".join(body_lines).strip()

            if title.lower() in existing_titles:
                console.warn(f"Skipping duplicate: '{title}'")
                continue

            if dry_run:
                console.info(f"[dry-run] Would create: '{title}' with labels {labels}")
                continue

            issue = repo.create_issue(title=title, body=body, labels=labels)
            console.success(f"Created Issue #{issue.number}: {issue.html_url}")

        except Exception as err:
            console.error(f"Failed to parse/create an issue block: {console.short_error(err)}")

    mem = memory.load(MEMORY_KEY)
    mem["last_run_project_dir"] = project_dir
    memory.save(MEMORY_KEY, mem)
