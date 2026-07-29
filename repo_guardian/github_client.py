"""Single shared GitHub client, so every command reuses the same authenticated repo handle."""
from github import Github, Auth
from .config import Config

_repo = None


def get_repo():
    global _repo
    if _repo is None:
        Config.require_github()
        auth = Auth.Token(Config.GITHUB_TOKEN)
        client = Github(auth=auth)
        _repo = client.get_repo(Config.REPO_NAME)
    return _repo
