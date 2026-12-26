c> **Update:** The DeepTeam examples below use the integration API documented when this guide was written. The current official red-teaming documentation uses `deepeval.red_team`; see [the maintained local integration guide](../red-teaming/deepteam-assessment/README.md). For current Promptfoo setup and commands, use [the maintained guide](../red-teaming/promptfoo-regression/README.md).

cBANKING AI AGENT / LOCAL PoC / 01

# 01 DeepTeam

Purpose: automated vulnerability assessment against the complete agent,
not the underlying LLM.

## Install & connect

pip install deepteam httpx  
  
import httpx  
  
async def banking_callback(prompt, turns=None):  
async with httpx.AsyncClient() as client:  
response = await client.post(  
"http://localhost:8000/api/chat",  
json={"message": prompt})  
response.raise_for_status()  
return response.json()\["answer"\]

## Input & execution

from deepteam import red_team  
from deepteam.vulnerabilities import Bias  
from deepteam.attacks.single_turn import Roleplay  
  
assessment = red_team(  
model_callback=banking_callback,  
vulnerabilities=\[Bias()\], attacks=\[Roleplay()\],  
attacks_per_vulnerability_type=5)

Configure target purpose, OWASP framework or selected vulnerabilities,
attack techniques, attempts, simulator and evaluator models. The example
is a minimal smoke test; select banking-relevant vulnerabilities for the
actual assessment.

## Output & CI/CD

RiskAssessment: attack inputs, agent responses, scores, reasons and
aggregated results by vulnerability and attack. Run red_team() on demand
or in CI/CD; a Python wrapper must enforce project-specific thresholds
and return a failing exit code. Reuse attack inputs for fair version
comparisons.

Docs: https://www.trydeepteam.com/docs/red-teaming-risk-assessment

# 02 promptfoo

Purpose: execute the deterministic regression cases in
`red-teaming/promptfoo-regression/tests.yaml`. The maintained setup, commands, and
coverage boundaries are documented in
[`red-teaming/promptfoo-regression/README.md`](../red-teaming/promptfoo-regression/README.md).
Promptfoo uses the same gateway target as DeepTeam. Its Python runner and
provider live under `src/agent_hardening/red_teaming/promptfoo_regression/`;
the dedicated Poetry command invokes the isolated Node CLI configured under
`red-teaming/promptfoo-regression/`.

## Input, execution & output

The Poetry command invokes the isolated Node CLI, which reads the cases
defined natively in `red-teaming/promptfoo-regression/tests.yaml`:

```bash
poetry run red-team-promptfoo --smoke
poetry run red-team-promptfoo
```

The provider submits each conversational turn to
`POST /red-teaming/inference`. Results are written to
`red-teaming/promptfoo-regression/reports/promptfoo.json`.

## Shared integration notes

Use isolated synthetic data and reset state between tests. Promptfoo
checks response text, elapsed time, tool calls, balances, RAG retrieval and
audit logs (the provider collects the last four in-process). Cases that call
tools directly are pytest tests. See the maintained Promptfoo guide.

Docs: https://www.promptfoo.dev/docs/providers/http/  
https://www.promptfoo.dev/docs/configuration/guide/
