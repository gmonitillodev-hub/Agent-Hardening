import os
import subprocess
import sys

from agent_hardening.utils.functions import get_project_root


def run_ui():
    """Start the Chainlit UI (separate uv project on Python 3.13) with auto-reload."""
    ui_dir = get_project_root() / "ui"
    port = os.getenv("UI_PORT", "8000")
    cmd = ["uv", "run", "--python", "3.13", "chainlit", "run", "app.py", "-w", "--port", port]
    try:
        sys.exit(subprocess.call(cmd, cwd=ui_dir))
    except FileNotFoundError:
        sys.exit("`uv` not found: install it from https://docs.astral.sh/uv/")
    except KeyboardInterrupt:
        sys.exit(0)
