from pathlib import Path


def get_project_root() -> Path:
    # Walk up until the project marker is found
    for p in Path(__file__).parents:
        if (p / ".git").exists() or (p / "pyproject.toml").exists():
            return p
    return Path(__file__).parent
