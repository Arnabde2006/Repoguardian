"""Convert local markdown files into GitHub issues, and backfill labels on unlabeled issues."""
import glob
import os

from ..config import Config
from ..github_client import get_repo


def convert_markdown_dir(markdown_dir: str, delete_after: bool = True) -> None:
    repo = get_repo()
    md_files = glob.glob(os.path.join(markdown_dir, "*.md"))

    if not md_files:
        print(f"No .md files found in '{markdown_dir}'.")
        return

    for file_path in md_files:
        filename = os.path.basename(file_path)
        print(f"Processing file: {filename}")

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            lines = content.splitlines()
            title = filename.replace(".md", "").replace("-", " ").title()
            body_lines = lines

            if lines and lines[0].startswith("# "):
                title = lines[0].replace("# ", "").strip()
                body_lines = lines[1:]

            labels = [Config.DEFAULT_LABEL]
            cleaned_body_lines = []
            labels_found = False

            for line in body_lines:
                if not labels_found and line.lower().startswith(("labels:", "label:")):
                    raw_labels = line.split(":", 1)[1]
                    parsed = [l.strip() for l in raw_labels.split(",") if l.strip()]
                    if parsed:
                        labels = parsed
                    labels_found = True
                    continue
                cleaned_body_lines.append(line)

            body = "\n".join(cleaned_body_lines).strip()

            issue = repo.create_issue(title=title, body=body, labels=labels)
            print(f"  Created Issue #{issue.number} with labels {labels}: {issue.html_url}")

            if delete_after:
                os.remove(file_path)
                print(f"  Removed local file: {filename}")

        except Exception as err:
            print(f"  FAILED on {filename}: {err}")


def fix_unlabeled_issues(default_label: str = None) -> None:
    """Applies a fallback label to any currently-open issue with zero labels."""
    repo = get_repo()
    label = default_label or Config.DEFAULT_LABEL
    open_issues = repo.get_issues(state="open")

    updated = 0
    for issue in open_issues:
        if issue.pull_request:
            continue
        if len(list(issue.get_labels())) == 0:
            print(f"Issue #{issue.number} has no labels. Adding '{label}'...")
            issue.add_to_labels(label)
            updated += 1

    print(f"Done. Labeled {updated} issue(s).")
