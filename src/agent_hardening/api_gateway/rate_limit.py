import os

from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.auth.service import InvalidTokenError, decode_token
from agent_hardening.utils.logger import setup_logger
from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

logger = setup_logger("agent")


def rate_limit_key(request: Request) -> str:
    """Customer of a valid bearer token; the client IP otherwise, so forged or unknown identities cannot dodge the limit."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer":
        try:
            customer_id = decode_token(token.strip()).customer_id
        except InvalidTokenError:
            customer_id = None
        if customer_id in BankingStore().customers:
            return f"customer:{customer_id}"
    return f"ip:{get_remote_address(request)}"


def inference_rate_limit() -> str:
    return os.getenv("RATE_LIMIT_INFERENCE", "10/minute")


def build_limiter() -> Limiter:
    return Limiter(key_func=rate_limit_key)


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    logger.warning(f"Rate limit exceeded: {rate_limit_key(request)} on {request.url.path} ({exc.detail})")
    return JSONResponse(status_code=429, content={"detail": "Too many requests. Please try again later."}, headers={"Retry-After": "60"})
