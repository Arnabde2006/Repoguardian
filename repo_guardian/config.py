"""Central configuration loaded from environment variables (.env file)."""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
    REPO_NAME = os.getenv("REPO_NAME")

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    GROQ_API_KEY = os.getenv("GROQ_API_KEY")
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

    DEFAULT_LABEL = os.getenv("DEFAULT_LABEL", "intern-task")
    MEMORY_DIR = os.getenv("MEMORY_DIR", ".repo_guardian_memory")

    @classmethod
    def require_github(cls):
        if not cls.GITHUB_TOKEN or not cls.REPO_NAME:
            raise SystemExit(
                "Missing GITHUB_TOKEN or REPO_NAME. Copy .env.example to .env "
                "and fill in your values."
            )


os.makedirs(Config.MEMORY_DIR, exist_ok=True)
