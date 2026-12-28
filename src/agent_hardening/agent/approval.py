"""Human approval of sensitive tool calls (MIT-06).

The agent pauses before `transfer_funds` (LangGraph interrupt). The customer decides through the
`/inference/resume` API, never through the chat: the model cannot approve on its own.
"""
import os
import time
from typing import Literal

from langchain.agents.middleware import HumanInTheLoopMiddleware
from pydantic import BaseModel, Field

APPROVAL_TTL_SECONDS = int(os.getenv("APPROVAL_TTL_SECONDS", "300"))
GATED_TOOLS = ("transfer_funds",)
REJECT_MESSAGE = "The customer declined the operation. It was not executed."

Decision = Literal["approve", "reject"]


class ApprovalError(Exception):
    """Invalid use of the approval flow; `status_code` is the HTTP status the gateway returns."""
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class ApprovalOption(BaseModel):
    id: Decision
    label: str


class ApprovalRequest(BaseModel):
    """What the client must show to the customer; built by the code from the real tool call, not by the model."""
    approval_id: str
    action: str
    details: dict
    options: list[ApprovalOption]
    expires_at: float  # unix timestamp
    actions: int = Field(default=1, exclude=True)  # gated calls in the paused model turn; only the first one is shown and can be approved


class ApprovalPendingError(ApprovalError):
    """A new message arrived while an approval is still waiting for a decision."""
    def __init__(self, approval: "ApprovalRequest"):
        super().__init__(409, "An approval is pending: confirm or cancel it first.")
        self.approval = approval


OPTIONS = [ApprovalOption(id="approve", label="Confirm"), ApprovalOption(id="reject", label="Cancel")]


def approval_middleware() -> HumanInTheLoopMiddleware:
    return HumanInTheLoopMiddleware(
        interrupt_on={tool: {"allowed_decisions": ["approve", "reject"]} for tool in GATED_TOOLS}
    )


def build_approval(interrupt) -> ApprovalRequest:
    """Build the request from the pending interrupt (first gated call)."""
    call = interrupt.value["action_requests"][0]
    return ApprovalRequest(
        approval_id=interrupt.id,
        action=call["name"],
        details=call["args"],
        options=OPTIONS,
        expires_at=time.time() + APPROVAL_TTL_SECONDS,
        actions=len(interrupt.value["action_requests"]),
    )


def approval_summary(approval: ApprovalRequest) -> str:
    """Neutral text for `answer` while waiting, so the model never describes its own pending action."""
    d = approval.details
    return f"Transfer of {d.get('amount')} EUR to {d.get('destination')} is waiting for your confirmation."


def resume_value(decision: Decision, actions: int = 1) -> dict:
    """One decision per gated call of the paused turn: the customer decides the first one, any extra call is rejected."""
    first = {"type": "approve"} if decision == "approve" else {"type": "reject", "message": REJECT_MESSAGE}
    return {"decisions": [first] + [{"type": "reject", "message": REJECT_MESSAGE}] * (actions - 1)}
