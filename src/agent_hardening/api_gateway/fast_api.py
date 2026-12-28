import os

import uvicorn

from agent_hardening.api_gateway.customer import routes as customer_routes
from agent_hardening.api_gateway.red_teaming import routes as red_team_routes
from agent_hardening.api_gateway.shared.common import limiter, logger
from agent_hardening.api_gateway.shared.rate_limit import rate_limit_handler
from fastapi import FastAPI
from slowapi.errors import RateLimitExceeded

agent_gateway = FastAPI()
agent_gateway.state.limiter = limiter
agent_gateway.add_exception_handler(RateLimitExceeded, rate_limit_handler)
agent_gateway.include_router(customer_routes.router)
agent_gateway.include_router(red_team_routes.router)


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
