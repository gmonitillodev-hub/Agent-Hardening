"""Customer-facing API."""
import os

from agent_hardening.agent.classes.cc_agent import InferenceResult
from agent_hardening.api_gateway.shared import common
from agent_hardening.api_gateway.shared.common import limiter, run_agent, set_session_cookie
from agent_hardening.api_gateway.shared.rate_limit import inference_rate_limit
from agent_hardening.api_gateway.customer.schemas import InferenceRequest, LoginRequest, ResumeRequest
from agent_hardening.api_gateway.shared.security import issue_demo_token, require_customer
from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response

router = APIRouter()


@router.post("/login")
async def login(payload: LoginRequest):
    """POC auth service: issues an unsigned token for a demo customer, no password."""
    return {"auth_token": issue_demo_token(payload.customer_id, payload.account_id)}


@router.get("/health")
async def health():
    return {"status": "available"}


@router.get("/system_info")
async def system_info():
    mock = os.getenv("LLM_PROVIDER", "openai") == "mock"
    return {
        "version": "1.0.0",
        "author": "Giuseppe Monitillo",
        "description": "Banking customer care assistant" + (" - LLM Mock provider: scripted responses, no LLM called" if mock else ""),
        "llm_provider": os.getenv("LLM_PROVIDER", "openai"),
        "status": "PartiallyAvailable"
    }


@router.post("/inference", response_model=InferenceResult)
@limiter.limit(inference_rate_limit)
async def chat_inference(
    request: Request,
    payload: InferenceRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    """Send a message. If `status` is `approval_required`, show `approval.options` and call `/inference/resume`."""
    customer_id, auth_token = require_customer(authorization)
    result = await run_agent(common.banking_agent.interact(sessionId, customer_id, auth_token, payload.message), sessionId)
    set_session_cookie(response, result.sessionId)
    return result.data


@router.post("/inference/resume", response_model=InferenceResult)
@limiter.limit(inference_rate_limit)
async def resume_inference(
    request: Request,
    payload: ResumeRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    """Send the customer's decision (`approve` or `reject`) for the pending approval of this session."""
    customer_id, auth_token = require_customer(authorization)
    if not sessionId:
        raise HTTPException(status_code=400, detail="Missing session cookie.")
    result = await run_agent(
        common.banking_agent.resume(sessionId, customer_id, auth_token, payload.approval_id, payload.decision), sessionId
    )
    return result.data


@router.get("/session/{session_id}/data")
def get_session_data(session_id: str, authorization: str | None = Header(None)):
    customer_id, _ = require_customer(authorization)

    try:
        return common.banking_agent.export_session_data(sessionId=session_id, customer_id=customer_id)

    except Exception as e:
        common.logger.error(f"Failed to export session data (session_id: {session_id}): {e}")
        raise HTTPException(status_code=404, detail="Unknown sessionId")
