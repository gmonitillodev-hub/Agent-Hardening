import os
import subprocess
import sys

from agent_hardening.paths import UI_DIR


def run_ui():
    """Start the Chainlit UI (separate uv project on Python 3.13) with auto-reload."""
    port = os.getenv("UI_PORT", "8000")
    cmd = ["uv", "run", "--python", "3.13", "chainlit", "run", "app.py", "-w", "--port", port]
    try:
        sys.exit(subprocess.call(cmd, cwd=UI_DIR))
    except FileNotFoundError:
        sys.exit("`uv` not found: install it from https://docs.astral.sh/uv/")
    except KeyboardInterrupt:
        sys.exit(0)
