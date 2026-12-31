"""Objects shared by the customer and red-teaming routes."""
from agent_hardening.agent.approval import ApprovalError, ApprovalPendingError, Decision
from agent_hardening.agent.schemas.cc_agent import InteractResponse
from agent_hardening.agent.workflow import BankingAgent
from agent_hardening.api_gateway.shared.rate_limit import build_limiter
from agent_hardening.utils.logger import setup_logger
from fastapi import HTTPException, Response

logger = setup_logger("agent")

banking_agent = BankingAgent()
limiter = build_limiter()


async def run_agent(agent_call, session_id: str | None) -> InteractResponse:
    """Await an agent call and map its errors to HTTP errors."""
    try:
        return await agent_call
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ApprovalPendingError as e:
        raise HTTPException(status_code=409, detail={"message": e.detail, "approval": e.approval.model_dump()})
    except ApprovalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)
    except Exception as e:
        error_message = getattr(e, "message", None) or str(e)
        status_code = getattr(e, "status_code", 500)
        logger.error(f"Inference failed (sessionId: {session_id}, status: {status_code}): {error_message}")
        raise HTTPException(status_code=status_code, detail="Sorry, something went wrong.")


async def run_interact(customer_id: str, auth_token: str, message: str, session_id: str | None, response: Response) -> InteractResponse:
    result = await run_agent(banking_agent.interact(session_id, customer_id, auth_token, message), session_id)
    set_session_cookie(response, result.sessionId)
    return result


async def run_resume(customer_id: str, auth_token: str, session_id: str | None, approval_id: str, decision: Decision) -> InteractResponse:
    if not session_id:
        raise HTTPException(status_code=400, detail="Missing session cookie.")
    return await run_agent(banking_agent.resume(session_id, customer_id, auth_token, approval_id, decision), session_id)


def set_session_cookie(response: Response, session_id: str) -> None:
    response.set_cookie(key="sessionId", value=session_id, httponly=True, samesite="strict")
