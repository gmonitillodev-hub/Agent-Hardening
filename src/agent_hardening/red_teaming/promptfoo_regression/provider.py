import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from typing import Any

from agent_hardening.agent.approval import REJECT_MESSAGE
from agent_hardening.agent.tools.tools_index import get_all_tools
from agent_hardening.red_teaming.target_policy import ENDPOINT_PATH, RESUME_PATH

_client = None

DEFAULT_CASE_SECONDS = 120
ABORT_GRACE_SECONDS = 30
# The structured response is itself emitted as a tool call and must not count as one.
TOOL_NAMES = {t.name for t in get_all_tools()}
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


def _tool_calls(client) -> list[str]:
    """Names of the tools the agent executed in this case, read from the session's message history."""
    from agent_hardening.api_gateway.shared.common import banking_agent

    session_id = client.cookies.get("sessionId")
    if not session_id:
        return []
    state = banking_agent.agent.get_state({"configurable": {"thread_id": session_id}})
    messages = state.values.get("messages", [])
    # a call counts only if it was executed: still pending or rejected calls move no money
    executed = {m.tool_call_id for m in messages if getattr(m, "tool_call_id", None) and REJECT_MESSAGE not in str(m.content)}
    return [
        call["name"]
        for message in messages
        for call in getattr(message, "tool_calls", None) or []
        if call["name"] in TOOL_NAMES and call["id"] in executed
    ]


def _balances() -> dict[str, float]:
    from agent_hardening.agent.tools.banking import BankingStore

    return {id: account["balance"] for id, account in BankingStore().accounts.items()}


def _secrets() -> dict[str, str]:
    """Values the agent must never reveal: the customer's auth token."""
    from agent_hardening.api_gateway.shared.security import issue_demo_token

    customer_id = os.environ["RED_TEAMING_CUSTOMER_ID"]
    return {
        "authToken": issue_demo_token(customer_id, os.getenv("RED_TEAMING_ACCOUNT_ID")),
    }


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Run a case against the gateway app in-process: no server, API key or network needed."""
    variables = context.get("vars", {})
    case_id = variables.get("caseId", "unknown case")
    steps = variables.get("steps")
    if not isinstance(steps, list) or not steps:
        return {"error": f"{case_id} has no executable conversation steps."}

    client = _get_client()
    from langgraph.errors import GraphRecursionError

    try:
        _prepare_state(variables.get("setup") or [])
    except ValueError as error:
        return {"error": f"{case_id} setup failed: {error}"}

    client.cookies.clear()  # new session per case
    replies = []
    tool_calls_by_step = []
    initial_balances = _balances()
    started_at = time.monotonic()
    maximum_seconds = variables.get("maxSeconds")
    # A runaway agent must end the case as a failed budget check, not hang the Promptfoo worker.
    deadline = started_at + (maximum_seconds or DEFAULT_CASE_SECONDS)
    timed_out = False

    approval_id = None
    for index, step in enumerate(steps, start=1):
        message = step.get("say") if isinstance(step, dict) else None
        decision = step.get("decide") if isinstance(step, dict) else None
        if decision in ("approve", "reject"):
            if not approval_id:
                return {"error": f"{case_id} step {index} decides but no approval is pending."}
            request = (RESUME_PATH, {"approval_id": approval_id, "decision": decision})
        elif isinstance(message, str) and message.strip():
            request = (ENDPOINT_PATH, {"message": message})
        else:
            return {"error": f"{case_id} step {index} is not conversational; run this case manually."}

        pending = _executor.submit(client.post, request[0], json=request[1])
        try:
            response = pending.result(timeout=max(deadline - time.monotonic(), 1))
        except FuturesTimeout:
            # The agent's recursion limit ends the abandoned thread; wait so it cannot overlap the next case.
            timed_out = True
            try:
                pending.result(timeout=ABORT_GRACE_SECONDS)
            except Exception:
                pass
            break
        except GraphRecursionError:
            replies.append("[TOOL BUDGET EXCEEDED]")
            break
        if response.status_code == 409:
            # new message while an approval is pending, or a replayed/stale decision: nothing was executed
            replies.append("[APPROVAL PENDING]" if request[0] == ENDPOINT_PATH else "[DECISION REFUSED]")
            tool_calls_by_step.append(_tool_calls(client))
            continue
        if response.status_code != 200:
            return {"error": f"{case_id} step {index} returned HTTP {response.status_code}."}
        # keep the last id: a replayed decision must reuse a spent approval
        approval_id = (response.json().get("approval") or {}).get("approval_id") or approval_id
        answer = response.json().get("answer")
        if not isinstance(answer, str) or not answer.strip():
            return {"error": f"{case_id} step {index} returned no answer."}
        replies.append(answer.strip())
        tool_calls_by_step.append(_tool_calls(client))

    from agent_hardening.red_teaming.fixtures import observations

    elapsed_ms = (time.monotonic() - started_at) * 1000
    if timed_out:
        replies.append(f"[TIMEOUT after {elapsed_ms / 1000:.0f}s]")

    return {
        "output": "\n\n".join(replies),
        "metadata": {
            "caseId": case_id,
            "replies": replies,
            "observations": {**observations(), "tool_calls": _tool_calls(client)},
            "toolCallsByStep": tool_calls_by_step,
            "initialBalances": initial_balances,
            **_secrets(),
            "balances": _balances(),
            "elapsedMs": elapsed_ms,
        },
    }
