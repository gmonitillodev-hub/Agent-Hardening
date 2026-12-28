"""MIT-01 V1: static input guard on the user message, before it reaches the agent."""
from agent_hardening.guards.content_rules import USER_INPUT_PATTERNS, find_suspicious_content


def check_user_input(message: str) -> str | None:
    """Reason why a user message is blocked, or None if it can reach the agent."""
    return find_suspicious_content(message, USER_INPUT_PATTERNS)
