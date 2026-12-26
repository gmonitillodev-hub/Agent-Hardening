import argparse
import subprocess
import sys
from pathlib import Path


def _repository_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "pyproject.toml").is_file()
            and (
                parent
                / "red-teaming"
                / "promptfoo-regression"
                / "package.json"
            ).is_file()
        ):
            return parent
    raise FileNotFoundError("Could not locate the Agent-Hardening repository root.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the Promptfoo regression suite against the red-teaming gateway."
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run each case once instead of repeating it three times.",
    )
    args = parser.parse_args(argv)

    try:
        repository_root = _repository_root()
        script = "eval:smoke" if args.smoke else "eval"
        result = subprocess.run(
            ["npm", "run", script],
            cwd=repository_root / "red-teaming" / "promptfoo-regression",
            check=False,
        )
        return result.returncode
    except FileNotFoundError as error:
        print(
            f"{error} Install the Promptfoo dependencies with "
            "`npm ci --prefix red-teaming/promptfoo-regression`.",
            file=sys.stderr,
        )
        return 2

