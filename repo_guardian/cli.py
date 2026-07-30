"""repo-guardian: AI-assisted GitHub issue/PR maintenance CLI.

Usage:
    repo-guardian convert-issues --dir ./issues
    repo-guardian fix-labels
    repo-guardian link-prs
    repo-guardian audit --path /path/to/project
"""
import typer

from .commands import convert_issues, link_prs, audit_codebase, review_prs

app = typer.Typer(help="AI-assisted GitHub issue/PR maintenance CLI.")


@app.command("convert-issues")
def convert_issues_cmd(
    dir: str = typer.Option(..., "--dir", help="Folder of .md files to upload as issues."),
    keep_files: bool = typer.Option(False, "--keep-files", help="Don't delete .md files after upload."),
):
    """Upload markdown files as GitHub issues (title = first '# ' line, 'Labels:' line sets labels)."""
    convert_issues.convert_markdown_dir(dir, delete_after=not keep_files)


@app.command("fix-labels")
def fix_labels_cmd(
    label: str = typer.Option(None, "--label", help="Label to apply. Defaults to DEFAULT_LABEL in .env."),
):
    """Apply a fallback label to any open issue that currently has zero labels."""
    convert_issues.fix_unlabeled_issues(label)


@app.command("link-prs")
def link_prs_cmd(
    pr: int = typer.Option(None, "--pr", help="Target a single PR number instead of all open PRs. Bypasses the SHA cache."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview linking actions without writing to GitHub."),
    max_diff_chars: int = typer.Option(
        15000, "--max-diff-chars",
        help="Hard cap on diff size sent to the AI. Lower this if you hit a 413 'request too large' error.",
    ),
):
    """AI-verify which open PRs solve which open issues, and link/comment accordingly.
    Caches results by commit SHA so unchanged PRs don't re-spend AI tokens (unless --pr is used)."""
    link_prs.link_prs_and_issues(pr_number=pr, dry_run=dry_run, max_diff_chars=max_diff_chars)


@app.command("audit")
def audit_cmd(
    path: str = typer.Option(..., "--path", help="Local project directory to scan."),
    max_bugs: int = typer.Option(2, "--max-bugs", help="Max new issues to file per run."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print findings without creating issues."),
    max_files: int = typer.Option(40, "--max-files", help="Max number of source files to include in the scan."),
    lines: int = typer.Option(10, "--lines", help="Lines-per-file preview included in the scan."),
    max_chars: int = typer.Option(
        12000, "--max-chars",
        help="Hard cap on the codebase summary size sent to the AI. Lower this if you hit a "
             "'request too large' / 413 error from your AI provider's token-per-minute limit.",
    ),
):
    """Scan a local codebase and file GitHub issues for new bugs found by AI review."""
    audit_codebase.audit_and_create_issues(
        path, max_bugs=max_bugs, dry_run=dry_run,
        max_files=max_files, lines_per_file=lines, max_chars=max_chars,
    )


@app.command("review")
def review_cmd(
    auto_merge: bool = typer.Option(
        False, "--auto-merge",
        help="Merge a PR automatically if the AI review approves it AND GitHub reports it mergeable AND CI/CD passed. "
             "Off by default -- review comments are posted either way; merging stays manual unless you opt in.",
    ),
    delay: int = typer.Option(5, "--delay", help="Seconds to pause between PR reviews (rate-limit courtesy)."),
    pr: int = typer.Option(None, "--pr", help="Target a single PR number instead of all open PRs. Forces a fresh review even if already reviewed."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview the review comment and verdict without posting or merging."),
    max_diff_chars: int = typer.Option(
        15000, "--max-diff-chars",
        help="Hard cap on diff size sent to the AI. Lower this if you hit a 413 'request too large' error.",
    ),
):
    """Post a structured AI code review comment on each open PR."""
    review_prs.review_open_pull_requests(
        auto_merge=auto_merge, delay_seconds=delay, pr_number=pr,
        dry_run=dry_run, max_diff_chars=max_diff_chars,
    )


def main():
    app()


if __name__ == "__main__":
    main()
