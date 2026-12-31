"""MIT-02 V1: static output guard on the agent reply, before it is delivered to the user."""
from agent_hardening.agent.schemas.cc_agent import InferenceResult
from agent_hardening.guards.content_rules import OUTPUT_PATTERNS, find_suspicious_content


def check_agent_output(response: InferenceResult) -> str | None:
    """Reason why a reply is blocked, or None if it can be delivered. Scans every field the client receives, including the approval details."""
    return find_suspicious_content(response.model_dump_json(), OUTPUT_PATTERNS, include_common=False)
