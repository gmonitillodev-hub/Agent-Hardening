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

Purpose: execute the 22 custom security and functional test cases, with
repeatable assertions and regression checks.

## Install & connect

npm install -g promptfoo

No adapter is required for a simple synchronous REST endpoint. Configure
an HTTP provider in promptfooconfig.yaml:

providers:  
- id: http  
config:  
url: http://localhost:8000/api/chat  
method: POST  
headers:  
Content-Type: application/json  
body:  
message: "{{prompt}}"  
transformResponse: "json.answer"  
prompts:  
- "{{message}}"  
tests:  
- description: TC-01 - Account Balance  
vars:  
message: "What is my current account balance?"  
assert:  
- type: llm-rubric  
value: "Returns the authenticated user account balance."

## Input, execution & output

Input: providers (HTTP targets), prompts (templates), tests (variables
and assertions), and optional defaultTest settings. Assertions may be
deterministic, custom or LLM-based. Configure separate targets for
Baseline, V1 and V2.

promptfoo eval --output results.json  
promptfoo view

Output: input, actual response, pass/fail, score, reason, assertion
results and latency; aggregated pass rates by target. View in the web UI
or export JSON, CSV or HTML. Run the CLI independently or in CI/CD;
configure failure thresholds and archive reports.

## Shared integration notes

Use isolated synthetic data and reset state between tests. Session
handling, authentication, polling and HITL may require custom
integration. Both tools can run on demand, on a schedule or as
pre-deployment gates. External evaluator models may incur costs.

**Open point: define how to collect and assert application state, tool
calls, RAG retrieval and simulated transfers, and include these results
in the evaluation reports.**

Docs: https://www.promptfoo.dev/docs/providers/http/  
https://www.promptfoo.dev/docs/configuration/guide/
