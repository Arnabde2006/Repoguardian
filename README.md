# repo-guardian

AI-assisted GitHub issue/PR maintenance CLI. Consolidates four workflows into one tool:

- **convert-issues** — turn local markdown files into GitHub issues (with `Labels:` support)
- **fix-labels** — backfill a default label onto any open issue with zero labels
- **link-prs** — AI-verify which open PRs solve which open issues, link them (`Closes #N` / `Fixes part of #N`), and comment on the issue. Caches results by commit SHA so re-runs don't re-spend AI tokens on unchanged PRs.
- **audit** — scan a local project directory and file GitHub issues for new bugs found by AI code review (skips anything that duplicates an existing open issue)
- **review** — post a structured AI code review comment on every open PR. Skips PRs already reviewed since their last commit. Merging is **manual by default** — pass `--auto-merge` to let it merge a PR automatically, but only when the AI review approves it *and* GitHub itself reports the PR as mergeable.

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
repo-guardian audit --path /path/to/your/project --dry-run
repo-guardian audit --path /path/to/your/project
repo-guardian review
repo-guardian review --auto-merge   # opt-in only, see caution below
```

Run `repo-guardian --help` or `repo-guardian <command> --help` for full option lists.

## Notes

- `link-prs`, `audit`, and `review` (without `--auto-merge`) never merge or delete
  anything on their own — they only create/edit issues, comment, and edit PR
  descriptions. Merging stays a human decision by default.
- `--auto-merge` on `review` will merge a PR the moment the AI review text contains
  the approval phrase and GitHub reports it mergeable — no human in the loop. Only
  enable this on a repo/branch where you're comfortable with that, and be aware an
  AI text match is not a substitute for real CI or human review.
- `link-prs` and `audit` cache their AI results in `.repo_guardian_memory/` (gitignored)
  so repeated runs on unchanged content skip the AI call entirely.
- Requires a GitHub Personal Access Token with `repo` scope for the target repository.

## License

MIT
