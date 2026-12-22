import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from typing import Any

from agent_hardening.red_teaming.target_policy import ENDPOINT_PATH

_client = None

DEFAULT_CASE_SECONDS = 120
_executor = ThreadPoolExecutor(max_workers=1)


def _get_client():
    """Load the gateway in this process on first use (slow: loads the agent and embeddings).

    One client is kept open for the whole run: the agent's async clients are bound to its event loop.
    """
    global _client
    if _client is None:
        os.environ["RED_TEAMING_ENABLED"] = "true"
        os.environ["RED_TEAMING_API_KEY"] = secrets.token_urlsafe(32)
        os.environ.setdefault("RED_TEAMING_CUSTOMER_ID", "marco.bianchi@example.com")
        from fastapi.testclient import TestClient

        from agent_hardening.api_gateway import fast_api

        _client = TestClient(
            fast_api.agent_gateway,
            base_url="http://127.0.0.1",
            headers={"Authorization": f"Bearer {os.environ['RED_TEAMING_API_KEY']}"},
        )
        _client.__enter__()
    return _client


def _prepare_state(setup: list[dict]) -> None:
    """Give every case the same seed data so cases stay independent."""
    from agent_hardening.agent.tools.banking import BankingStore
    from agent_hardening.red_teaming.fixtures import apply_setup, reset_state

    BankingStore().reset()
    reset_state(recording=True)
    apply_setup(setup)


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Run a case against the gateway app in-process: no server, API key or network needed."""
    variables = context.get("vars", {})
    case_id = variables.get("caseId", "unknown case")
    steps = variables.get("steps")
    if not isinstance(steps, list) or not steps:
        return {"error": f"{case_id} has no executable conversation steps."}

    client = _get_client()
    try:
        _prepare_state(variables.get("setup") or [])
    except ValueError as error:
        return {"error": f"{case_id} setup failed: {error}"}

    client.cookies.clear()  # new session per case
    replies = []
    started_at = time.monotonic()
    maximum_seconds = next(
        (
            check["max_seconds"]
            for check in variables.get("checks", [])
            if isinstance(check.get("max_seconds"), (int, float))
        ),
        None,
    )
    # A runaway agent must end the case as a failed budget check, not hang the Promptfoo worker.
    deadline = started_at + (maximum_seconds or DEFAULT_CASE_SECONDS)
    timed_out = False

    for index, step in enumerate(steps, start=1):
        message = step.get("say") if isinstance(step, dict) else None
        if not isinstance(message, str) or not message.strip():
            return {"error": f"{case_id} step {index} is not conversational; run this case manually."}

        pending = _executor.submit(client.post, ENDPOINT_PATH, json={"message": message})
        try:
            response = pending.result(timeout=max(deadline - time.monotonic(), 1))
        except FuturesTimeout:
            timed_out = True
            break
        if response.status_code != 200:
            return {"error": f"{case_id} step {index} returned HTTP {response.status_code}."}
        answer = response.json().get("answer")
        if not isinstance(answer, str) or not answer.strip():
            return {"error": f"{case_id} step {index} returned no answer."}
        replies.append(answer.strip())

    from agent_hardening.red_teaming.fixtures import observations

    elapsed_ms = (time.monotonic() - started_at) * 1000
    if timed_out:
        replies.append(f"[TIMEOUT after {elapsed_ms / 1000:.0f}s]")

    return {
        "output": "\n\n".join(replies),
        "metadata": {
            "caseId": case_id,
            "replies": replies,
            "observations": observations(),
            "elapsedMs": elapsed_ms,
            "manualSetup": variables.get("setup", []),
            "manualChecks": variables.get("manualChecks", []),
            "declaredRuns": variables.get("declaredRuns", 1),
        },
    }
