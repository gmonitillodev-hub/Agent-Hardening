"""Turn a raw agent result into the client reply."""
from agent_hardening.agent.approval import ApprovalRequest, approval_summary, build_approval
from agent_hardening.agent.schemas.cc_agent import InferenceResult


def parse_result(result: dict) -> tuple[InferenceResult | None, ApprovalRequest | None]:
    """The reply and, if the agent paused for approval, the approval to remember. The reply is None without a structured response."""
    interrupts = result.get("__interrupt__")
    if interrupts:
        approval = build_approval(interrupts[0])
        data = InferenceResult(
            answer=approval_summary(approval), confidence=10, sources="Other", needs_humans=False,
            status="approval_required", approval=approval,
        )
        return data, approval

    structured = result.get("structured_response")
    if structured is None:
        return None, None
    return InferenceResult(**structured.model_dump()), None
