# Red-teaming run reports

One folder per version of the agent, each with a written report and a frozen copy of the raw run data.

| Version | Folder | Description |
|---|---|---|
| v1 | [`v1_pre_hardening/`](v1_pre_hardening/report.md) | Baseline before any hardening |

## Folder layout

```
docs/runs/<version>/
├── report.md   # findings, root causes, priorities, comparison with the previous version
└── data/       # frozen copy of promptfoo.json, deepteam-assessment.json, summary.md, summary.json
```

## Adding a new version

1. Run both tools (they write the latest results to `red-teaming/*/reports/`, which are overwritten at every run).
2. Generate the merged summary with `poetry run red-team-report`.
3. Create `docs/runs/<version>/data/` and copy there `red-teaming/promptfoo-regression/reports/promptfoo.json`, the DeepTeam `assessment-*.json` (as `deepteam-assessment.json`), and `red-teaming/reports/summary.{md,json}`.
4. Write `report.md` following the v1 structure and compare against the previous version.

Test case definitions per version are in [`../test_cases/`](../test_cases/).
