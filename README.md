# repo-guardian

AI-assisted GitHub issue/PR maintenance CLI. Consolidates four workflows into one tool:

- **convert-issues** — turn local markdown files into GitHub issues (with `Labels:` support)
- **fix-labels** — backfill a default label onto any open issue with zero labels
- **link-prs** — AI-verify which open PRs solve which open issues, link them (`Closes #N` / `Fixes part of #N`), and comment on the issue. Caches results by commit SHA so re-runs don't re-spend AI tokens on unchanged PRs.
- **audit** — scan a local project directory and file GitHub issues for new bugs found by AI code review (skips anything that duplicates an existing open issue)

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
```

Run `repo-guardian --help` or `repo-guardian <command> --help` for full option lists.

## Notes

- `link-prs` and `audit` never merge or delete anything on their own — they only
  create/edit issues, comment, and edit PR descriptions. Merging stays a human decision.
- `link-prs` and `audit` cache their AI results in `.repo_guardian_memory/` (gitignored)
  so repeated runs on unchanged content skip the AI call entirely.
- Requires a GitHub Personal Access Token with `repo` scope for the target repository.

## License

MIT
