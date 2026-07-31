#!/usr/bin/env python3
"""
auto_audit.py

Runs `repo-guardian audit` with preset defaults so you don't have to type
the full command each time, and writes a timestamped output log.

USAGE:
    python scripts/auto_audit.py
    python scripts/auto_audit.py --dry-run
    python scripts/auto_audit.py --path "D:\\other\\project"
    python scripts/auto_audit.py --max-bugs 5

TO SCHEDULE IT (Windows Task Scheduler):
    1. Open Task Scheduler -> Create Basic Task
    2. Trigger: e.g. Daily, at a time your machine is usually on
    3. Action: "Start a program"
       Program/script:  D:\\Codes\\repo-guardian\\.venv\\Scripts\\python.exe
       Arguments:       "D:\\Codes\\repo-guardian\\scripts\\auto_audit.py"
    4. Finish. It now runs unattended, files GitHub issues for anything it
       finds, and writes a log to repo-guardian\\logs\\audit-<timestamp>.log

TO SCHEDULE IT (cron, Linux/macOS):
    0 3 * * * /path/to/repo-guardian/.venv/bin/python /path/to/repo-guardian/scripts/auto_audit.py

Uses the venv's own Python (sys.executable) to invoke the CLI as a module,
so it works whether or not the `repo-guardian` console script is on PATH --
important for unattended/scheduled runs where PATH may not be set up the
same way it is in an interactive terminal.
"""
import argparse
import datetime
import subprocess
import sys
from pathlib import Path

DEFAULT_PROJECT_PATH = r"D:\UPTOSKILL\InternOps"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run repo-guardian audit with preset defaults and timestamped logging."
    )
    parser.add_argument("--path", default=DEFAULT_PROJECT_PATH, help="Local project directory to scan.")
    parser.add_argument("--max-bugs", type=int, default=2, help="Max new issues to file per run.")
    parser.add_argument("--dry-run", action="store_true", help="Preview findings without creating issues.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    log_dir = repo_root / "logs"
    log_dir.mkdir(exist_ok=True)

    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    log_path = log_dir / f"audit-{timestamp}.log"

    print(f"repo-guardian auto-audit starting: {timestamp}")
    print(f"  Project path: {args.path}")
    print(f"  Log file:     {log_path}")

    cmd = [
        sys.executable, "-m", "repo_guardian.cli",
        "audit", "--path", args.path, "--max-bugs", str(args.max_bugs),
    ]
    if args.dry_run:
        cmd.append("--dry-run")

    with open(log_path, "w", encoding="utf-8") as log_file:
        process = subprocess.Popen(
            cmd,
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        for line in process.stdout:
            print(line, end="")
            log_file.write(line)
        process.wait()

    print(f"\nDone (exit code {process.returncode}). Full output saved to {log_path}")
    return process.returncode


if __name__ == "__main__":
    sys.exit(main())
