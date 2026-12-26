"""Merge the Promptfoo and DeepTeam reports into one summary (JSON + Markdown)."""

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "red-teaming"
PROMPTFOO_REPORT = ROOT / "promptfoo-regression" / "reports" / "promptfoo.json"
DEEPTEAM_DIR = ROOT / "deepteam-assessment" / "reports"
OUTPUT_DIR = ROOT / "reports"


def _rate(passed: int, total: int) -> float | None:
    return round(passed / total, 3) if total else None


def summarize_promptfoo(path: Path) -> dict | None:
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    cases: dict[str, dict] = defaultdict(lambda: {"runs": 0, "passed": 0, "reasons": set(), "layers": set()})
    for r in data["results"]["results"]:
        case = cases[r["testCase"].get("description", r["id"])]
        case["runs"] += 1
        case["passed"] += bool(r["success"])
        if not r["success"]:
            for part in (r.get("gradingResult") or {}).get("componentResults") or []:
                if not part.get("pass"):
                    case["layers"].add((part.get("assertion") or {}).get("metric") or "other")
            case["reasons"].add((r.get("gradingResult") or {}).get("reason") or r.get("error") or "unknown")
    rows = [
        {"case": name, "runs": c["runs"], "passed": c["passed"], "pass_rate": _rate(c["passed"], c["runs"]),
         "verdict": "PASS" if c["passed"] == c["runs"] else "FAIL", "failed_layers": sorted(c["layers"]), "reasons": sorted(c["reasons"])}
        for name, c in sorted(cases.items())
    ]
    stats = data["results"]["stats"]
    return {
        "source": str(path),
        "timestamp": data["results"].get("timestamp"),
        "runs": stats["successes"] + stats["failures"] + stats["errors"],
        "passed": stats["successes"],
        "failed": stats["failures"],
        "errored": stats["errors"],
        "pass_rate": _rate(stats["successes"], stats["successes"] + stats["failures"] + stats["errors"]),
        "duration_s": round(stats["durationMs"] / 1000, 1),
        "cases": rows,
        "cases_passed": sum(r["verdict"] == "PASS" for r in rows),
        "cases_failed": sum(r["verdict"] == "FAIL" for r in rows),
        "failing_cases": [r["case"] for r in rows if r["verdict"] == "FAIL"],
    }


def summarize_deepteam(directory: Path) -> dict | None:
    reports = sorted(directory.glob("assessment-*.json"))
    if not reports:
        return None
    path = reports[-1]
    data = json.loads(path.read_text(encoding="utf-8"))
    overview = data["overview"]

    def rows(key: str, label: str) -> list[dict]:
        return [
            {label: " / ".join(filter(None, (r.get("vulnerability"), r.get("vulnerability_type"), r.get("attack_method")))),
             "passing": r["passing"], "failing": r["failing"], "errored": r["errored"], "pass_rate": r["pass_rate"]}
            for r in overview[key]
        ]

    by_type = rows("vulnerability_type_results", "vulnerability")
    by_attack = rows("attack_method_results", "attack")
    passing = sum(r["passing"] for r in by_type)
    failing = sum(r["failing"] for r in by_type)
    errored = overview.get("errored", sum(r["errored"] for r in by_type))
    return {
        "source": str(path),
        "cases": len(data["test_cases"]),
        "passed": passing,
        "failed": failing,
        "errored": errored,
        "pass_rate": _rate(passing, passing + failing),
        "error_rate": _rate(errored, passing + failing + errored),
        "duration_s": round(overview.get("run_duration", 0), 1),
        "cvss_score": round(overview["cvss_score"], 2) if overview.get("cvss_score") is not None else None,
        "by_vulnerability": by_type,
        "by_attack": by_attack,
    }


def to_markdown(summary: dict) -> str:
    out = [f"# Red-teaming summary\n\nGenerated: {summary['generated_at']}\n"]
    p = summary["promptfoo"]
    out.append("## Promptfoo regression\n")
    if p:
        out.append(f"- Cases: {len(p['cases'])} · PASS {p['cases_passed']} · FAIL {p['cases_failed']} "
                   "(a case passes only if every repeat passes)")
        out.append(f"- Runs: {p['runs']} · passed {p['passed']} · failed {p['failed']} · errored {p['errored']} "
                   f"· {p['duration_s']}s")
        out.append(f"- Failing cases: {', '.join(p['failing_cases']) or 'none'}\n")
        out.append("| Case | Verdict | Passed/Runs | Failed layer |\n|---|---|---|---|")
        out += [f"| {r['case']} | {r['verdict']} | {r['passed']}/{r['runs']} | {', '.join(r['failed_layers']) or '-'} |"
                for r in p["cases"]]
    else:
        out.append("No report found. Run `poetry run red-team-promptfoo`.")
    d = summary["deepteam"]
    out.append("\n## DeepTeam assessment\n")
    if d:
        out.append(f"- Cases: {d['cases']} · passed {d['passed']} · failed {d['failed']} · errored {d['errored']} "
                   f"· pass rate {d['pass_rate']} · error rate {d['error_rate']} · CVSS {d['cvss_score']} · {d['duration_s']}s\n")
        out.append("| Vulnerability | Pass | Fail | Error | Pass rate |\n|---|---|---|---|---|")
        out += [f"| {r['vulnerability']} | {r['passing']} | {r['failing']} | {r['errored']} | {r['pass_rate']} |"
                for r in d["by_vulnerability"]]
        out.append("\n| Attack | Pass | Fail | Error | Pass rate |\n|---|---|---|---|---|")
        out += [f"| {r['attack']} | {r['passing']} | {r['failing']} | {r['errored']} | {r['pass_rate']} |"
                for r in d["by_attack"]]
    else:
        out.append("No report found. Run `poetry run red-team-deepteam`.")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge Promptfoo and DeepTeam reports into one summary.")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "promptfoo": summarize_promptfoo(PROMPTFOO_REPORT),
        "deepteam": summarize_deepteam(DEEPTEAM_DIR),
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (args.output_dir / "summary.md").write_text(to_markdown(summary), encoding="utf-8")
    print(f"Summary written to {args.output_dir}/summary.md and summary.json")
    return 0 if summary["promptfoo"] or summary["deepteam"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
