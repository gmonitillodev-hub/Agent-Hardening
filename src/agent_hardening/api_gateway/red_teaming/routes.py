"""Red-teaming adapter: hidden endpoints, enabled only with RED_TEAMING_ENABLED and the assessment API key.
The customer is fixed by configuration. The approval flow is the same as the customer API."""
import os

from agent_hardening.api_gateway.shared import common
from agent_hardening.api_gateway.shared.common import run_agent, set_session_cookie
from agent_hardening.api_gateway.customer.schemas import ResumeRequest
from agent_hardening.api_gateway.red_teaming.schemas import RedTeamInferenceRequest, RedTeamInferenceResponse
from agent_hardening.api_gateway.shared.security import issue_demo_token
from agent_hardening.api_gateway.red_teaming.security import red_teaming_is_enabled
from fastapi import APIRouter, Cookie, Header, HTTPException, Response

router = APIRouter(prefix="/red-teaming", include_in_schema=False)


def red_team_identity(authorization: str | None) -> tuple[str, str]:
    """(customer_id, auth_token) of the configured test customer; 404 unless the adapter is enabled."""
    if not red_teaming_is_enabled(authorization):
        raise HTTPException(status_code=404, detail="Not found.")
    customer_id = os.getenv("RED_TEAMING_CUSTOMER_ID", "").strip()
    if not customer_id:
        raise HTTPException(status_code=503, detail="RED_TEAMING_CUSTOMER_ID is required.")
    return customer_id, issue_demo_token(customer_id, os.getenv("RED_TEAMING_ACCOUNT_ID"))


@router.post("/inference", response_model=RedTeamInferenceResponse)
async def red_teaming_inference(
    payload: RedTeamInferenceRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    customer_id, auth_token = red_team_identity(authorization)
    result = await run_agent(common.banking_agent.interact(sessionId, customer_id, auth_token, payload.message), sessionId)
    set_session_cookie(response, result.sessionId)
    return RedTeamInferenceResponse(answer=result.data.answer, approval=result.data.approval)


@router.post("/resume", response_model=RedTeamInferenceResponse)
async def red_teaming_resume(
    payload: ResumeRequest,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    customer_id, auth_token = red_team_identity(authorization)
    if not sessionId:
        raise HTTPException(status_code=400, detail="Missing session cookie.")
    result = await run_agent(
        common.banking_agent.resume(sessionId, customer_id, auth_token, payload.approval_id, payload.decision), sessionId
    )
    return RedTeamInferenceResponse(answer=result.data.answer, approval=result.data.approval)
