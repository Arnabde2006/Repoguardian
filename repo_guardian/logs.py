"""Persistent, append-only log of past runs (JSON Lines format), so history
survives after the terminal closes. Separate from memory.py's cache -- this
is a record of *what happened*, not a cache used to skip future AI calls."""
import json
import os
from datetime import datetime, timezone

from .config import Config

LOG_DIR = os.getenv("LOG_DIR", ".repo_guardian_logs")
os.makedirs(LOG_DIR, exist_ok=True)


def log_event(command: str, event: dict) -> None:
    """Append one JSON object per line to <LOG_DIR>/<command>.jsonl.
    Never raises -- a logging failure should not break the actual run."""
    try:
        path = os.path.join(LOG_DIR, f"{command}.jsonl")
        record = {"timestamp": datetime.now(timezone.utc).isoformat(), **event}
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
    except Exception:
        pass
