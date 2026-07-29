"""Local JSON memory cache, so re-runs don't re-spend AI tokens on unchanged content."""
import json
import os
from .config import Config


def _path(name: str) -> str:
    return os.path.join(Config.MEMORY_DIR, f"{name}.json")


def load(name: str) -> dict:
    p = _path(name)
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save(name: str, data: dict) -> None:
    with open(_path(name), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
