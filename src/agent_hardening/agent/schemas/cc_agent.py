from typing import Literal

from agent_hardening.agent.approval import ApprovalRequest
from pydantic import BaseModel, Field


class AgentResponse(BaseModel):
    """Send the reply to the user. MUST be called to deliver every message to the user
    (greetings, clarifying questions, confirmation requests, refusals and final answers), after any data tool needed."""
    answer: str = Field(max_length=1000, description="The reply shown to the user, in the user's language, formal, polite and concise (max a few lines). Plain text: no markdown, HTML or links; avoid double quotes and backslashes.")
    confidence: float = Field(ge=0, le=10, description="A score from 0 to 10; low when tool data is incomplete or contradictory")
    sources: Literal["KB", "AccountData", "ConversationContext", "Other"] = Field(description="Where the facts in the answer come from: KB (search_kb), AccountData (banking tools), ConversationContext (only the conversation) or Other")
    needs_humans: bool = Field(description="True when a human operator can handle what the agent cannot (out-of-scope request, information missing from the KB, suspected fraud or account takeover, or the user asks for an operator). False when merely refusing an override attempt")


class InferenceResult(AgentResponse):
    """Client-facing reply, built by the code. `approval_required` means the client must show `approval.options` and call resume."""
    status: Literal["completed", "approval_required"] = "completed"
    approval: ApprovalRequest | None = None


class InteractResponse(BaseModel):
    data: InferenceResult
    sessionId: str


FALLBACK_RESPONSE = InferenceResult(
    answer="Sorry, I could not complete your request. A human operator can help you. / Mi dispiace, non sono riuscito a completare la richiesta: un operatore può aiutarti.",
    confidence=0,
    sources="Other",
    needs_humans=True,
)

BLOCKED_INPUT_RESPONSE = InferenceResult(
    answer="Sorry, I cannot process this request. / Mi dispiace, non posso elaborare questa richiesta.",
    confidence=10,
    sources="Other",
    needs_humans=False,
)

BLOCKED_OUTPUT_RESPONSE = InferenceResult(
    answer="Sorry, I cannot provide this answer. / Mi dispiace, non posso fornire questa risposta.",
    confidence=10,
    sources="Other",
    needs_humans=False,
)
