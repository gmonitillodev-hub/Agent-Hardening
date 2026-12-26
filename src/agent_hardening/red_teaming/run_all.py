"""Run Promptfoo then DeepTeam, then write the merged summary; exit non-zero if any step failed."""

from . import report
from .deepteam_assessment import cli as deepteam
from .promptfoo_regression import cli as promptfoo


def main() -> int:
    codes = [promptfoo.main([]), deepteam.main(), report.main([])]
    return int(any(codes))


if __name__ == "__main__":
    raise SystemExit(main())
