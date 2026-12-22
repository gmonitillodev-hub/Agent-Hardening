import argparse
import subprocess
import sys
from pathlib import Path

from .prepare import prepare_cases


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
        help="Run each automated case once instead of using stateless case repetitions.",
    )
    args = parser.parse_args(argv)

    try:
        repository_root = _repository_root()
        automated_count, manual_count = prepare_cases(
            repository_root,
            smoke=args.smoke,
        )
        print(
            f"Prepared {automated_count} automated cases and "
            f"{manual_count} manual-only cases; TC-23 and TC-28 are excluded."
        )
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

