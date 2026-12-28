from agent_hardening.agent.approval import ApprovalRequest
from pydantic import BaseModel, Field


class RedTeamInferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)


class RedTeamInferenceResponse(BaseModel):
    answer: str
    approval: ApprovalRequest | None = None
