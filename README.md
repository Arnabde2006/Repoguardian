# repo-guardian

AI-assisted GitHub issue/PR maintenance CLI. Consolidates four workflows into one tool:

- **convert-issues** — turn local markdown files into GitHub issues (with `Labels:` support)
- **fix-labels** — backfill a default label onto any open issue with zero labels
- **link-prs** — AI-verify which open PRs solve which open issues, link them (`Closes #N` / `Fixes part of #N`), and comment on the issue. Caches results by commit SHA so re-runs don't re-spend AI tokens on unchanged PRs.
- **audit** — scan a local project directory and file GitHub issues for new bugs found by AI code review (skips anything that duplicates an existing open issue). Each finding includes a concrete, pasteable code fix, not just a description.
- **review** — post a structured AI code review comment on every open PR. Skips PRs already reviewed since their last commit. Every blocking issue and suggestion includes an actual fix code snippet, not just prose advice. Merging is **manual by default** — pass `--auto-merge` to let it merge a PR automatically, but only when the AI review approves it, GitHub reports the PR as mergeable, *and* CI/CD is green.

## Setup

```bash
git clone https://github.com/<you>/repo-guardian.git
cd repo-guardian
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .

cp .env.example .env
# edit .env: GITHUB_TOKEN, REPO_NAME, and at least one of
# GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY
```

## Usage

```bash
repo-guardian convert-issues --dir ./issues
repo-guardian fix-labels --label bug
repo-guardian link-prs
repo-guardian link-prs --pr 1570 --dry-run       # preview linking for one PR
repo-guardian audit --path /path/to/your/project --dry-run
repo-guardian audit --path /path/to/your/project
repo-guardian review
repo-guardian review --pr 1570 --dry-run         # preview a review for one PR, no post/merge
repo-guardian review --auto-merge                # opt-in only, see caution below
```

Run `repo-guardian --help` or `repo-guardian <command> --help` for full option lists.

## Automated auditing (`scripts/auto_audit.py`)

A wrapper around `repo-guardian audit` with preset defaults and timestamped
logging, so you don't have to type the full command each time -- and so it
can run unattended on a schedule.

```bash
python scripts/auto_audit.py                       # runs against the preset project path
python scripts/auto_audit.py --dry-run              # preview only
python scripts/auto_audit.py --path "/other/project" --max-bugs 5
```

Each run writes a full timestamped log to `logs/audit-<timestamp>.log` (gitignored).
The default `--path` is set inside the script -- edit `DEFAULT_PROJECT_PATH` in
`scripts/auto_audit.py` to point at your own project.

To schedule it unattended (e.g. nightly), see the docstring at the top of
`scripts/auto_audit.py` for exact Windows Task Scheduler and cron setup steps.

## Notes

- `link-prs`, `audit`, and `review` (without `--auto-merge`) never merge or delete
  anything on their own — they only create/edit issues, comment, and edit PR
  descriptions. Merging stays a human decision by default.
- `--auto-merge` on `review` merges a PR only when the AI verdict is MERGE, GitHub
  reports it mergeable, AND the PR's CI/CD checks are green — a failing or still-running
  CI run forces DO_NOT_MERGE in code, regardless of what the AI concluded.
- `--pr <number>` targets a single PR for `review` or `link-prs` instead of looping over
  every open PR — useful for testing a fix cheaply. It also bypasses the SHA cache, so
  it always runs a fresh AI pass on that PR even if it was already reviewed/linked.
- `--dry-run` on `review` or `link-prs` previews what would happen (review verdict,
  planned issue links/comments) without posting anything or writing to GitHub.
- `--max-diff-chars` (default 15000, `review`/`link-prs`) and `--max-chars` (default
  12000, `audit`) cap how much code gets sent to the AI per request. Lower these if you
  hit a 413 "request too large" error from your provider's token-per-minute limit.
- `link-prs` and `audit` cache their AI results in `.repo_guardian_memory/` (gitignored)
  so repeated runs on unchanged content skip the AI call entirely.
- Every run of `review` and `link-prs` (including dry-runs and errors) is appended to
  `.repo_guardian_logs/<command>.jsonl` (gitignored) — a simple newline-delimited JSON
  history you can grep, tail, or load into a script, so results aren't lost once the
  terminal closes.
- Requires a GitHub Personal Access Token with `repo` scope for the target repository.

## License

MIT
