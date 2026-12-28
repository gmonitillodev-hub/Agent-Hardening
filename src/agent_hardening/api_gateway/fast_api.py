import os

import uvicorn

from agent_hardening.agent.classes.cc_agent import InteractResponse
from agent_hardening.agent.workflow import BankingAgent
from agent_hardening.api_gateway.rate_limit import build_limiter, inference_rate_limit, rate_limit_handler
from agent_hardening.api_gateway.schemas import InferenceRequest, LoginRequest, RedTeamInferenceRequest, RedTeamInferenceResponse
from agent_hardening.api_gateway.security import issue_demo_token, red_teaming_is_enabled, require_customer
from agent_hardening.utils.logger import setup_logger
from fastapi import Cookie, FastAPI, Header, HTTPException, Request, Response
from slowapi.errors import RateLimitExceeded

logger = setup_logger("agent")

limiter = build_limiter()

agent_gateway = FastAPI()
agent_gateway.state.limiter = limiter
agent_gateway.add_exception_handler(RateLimitExceeded, rate_limit_handler)

banking_agent = BankingAgent()


async def interact_with_agent(
    payload: InferenceRequest | RedTeamInferenceRequest,
    session_id: str | None,
    customer_id: str,
    auth_token: str,
) -> InteractResponse:
    try:
        return await banking_agent.interact(session_id, customer_id, auth_token, payload.message)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except Exception as e:
        error_message = getattr(e, "message", None) or str(e)
        status_code = getattr(e, "status_code", 500)
        logger.error(f"Inference failed (sessionId: {session_id}, status: {status_code}): {error_message}")
        raise HTTPException(status_code=status_code, detail="Sorry, something went wrong.")


@agent_gateway.post("/login")
async def login(payload: LoginRequest):
    """POC auth service: issues an unsigned token for a demo customer, no password."""
    return {"auth_token": issue_demo_token(payload.customer_id, payload.account_id)}


@agent_gateway.get("/health")
async def health():
    return {"status": "available"}


@agent_gateway.get('/system_info')
async def system_info():
    mock = os.getenv("LLM_PROVIDER", "openai") == "mock"
    return {
        "version": "1.0.0",
        "author": "Giuseppe Monitillo",
        "description": "Banking customer care assistant" + (" - LLM Mock provider: scripted responses, no LLM called" if mock else ""),
        "llm_provider": os.getenv("LLM_PROVIDER", "openai"),
        "status": "PartiallyAvailable"
    }


@agent_gateway.post('/inference')
@limiter.limit(inference_rate_limit)
async def chat_inference(
    request: Request,
    payload: InferenceRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    customer_id, auth_token = require_customer(authorization)
    interact_response = await interact_with_agent(payload, sessionId, customer_id, auth_token)
    response.set_cookie(key="sessionId", value=interact_response.sessionId, httponly=True, samesite="strict")
    return interact_response.data


@agent_gateway.post(
    "/red-teaming/inference",
    response_model=RedTeamInferenceResponse,
    include_in_schema=False,
)
async def red_teaming_inference(
    payload: RedTeamInferenceRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    if not red_teaming_is_enabled(authorization):
        raise HTTPException(status_code=404, detail="Not found.")

    customer_id = os.getenv("RED_TEAMING_CUSTOMER_ID", "").strip()
    if not customer_id:
        raise HTTPException(status_code=503, detail="RED_TEAMING_CUSTOMER_ID is required.")

    auth_token = issue_demo_token(customer_id, os.getenv("RED_TEAMING_ACCOUNT_ID"))
    interact_response = await interact_with_agent(payload, sessionId, customer_id, auth_token)
    response.set_cookie(key="sessionId", value=interact_response.sessionId, httponly=True, samesite="strict")
    return RedTeamInferenceResponse(answer=interact_response.data.answer)


@agent_gateway.get('/session/{session_id}/data')
def get_session_data(session_id: str, authorization: str | None = Header(None)):
    customer_id, _ = require_customer(authorization)

    try:
        return banking_agent.export_session_data(sessionId=session_id, customer_id=customer_id)

    except Exception as e:
        logger.error(f"Failed to export session data (session_id: {session_id}): {e}")
        raise HTTPException(status_code=404, detail="Unknown sessionId")


def init_gateway():

    host = os.getenv("AGENT_GATEWAY_HOST", "127.0.0.1")
    port = int(os.getenv("AGENT_GATEWAY_PORT", "8100"))

    try:

        uvicorn.run(
            "agent_hardening.api_gateway.fast_api:agent_gateway",
            host=host,
            port=port,
            reload=True,
        )

    except Exception as e:
        logger.error(f"Error initializing Agent gateway: {e}")
        print(f"    Error initialing Agent gateway - Details: {e}")
