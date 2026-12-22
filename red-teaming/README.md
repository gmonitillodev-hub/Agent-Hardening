# Red-teaming assets

This directory contains evaluation inputs and tool-specific files; Python
integration code lives under `src/agent_hardening/red_teaming/`, while
maintained guides live under `docs/red-teaming/`.

| Path | Purpose |
|---|---|
| `case-definitions/security_test_cases.json` | Canonical test case definitions shared by both tools. |
| `deepteam-assessment/` | DeepEval/DeepTeam report artifacts. |
| `promptfoo-regression/` | Promptfoo config, Node dependencies and generated regression output. |

Synthetic application fixtures are separate, under `test_data/red_teaming/`.
See [`docs/red-teaming/README.md`](../docs/red-teaming/README.md) for setup and
execution instructions.
