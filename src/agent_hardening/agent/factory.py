"""Agent construction: model, middlewares, structured output and checkpointer."""
import os

from agent_hardening.agent.approval import approval_middleware
from agent_hardening.agent.schemas.cc_agent import AgentResponse
from agent_hardening.agent.schemas.sessions import SessionEntity
from agent_hardening.agent.middlewares.mw import build_prompt_enrichment
from agent_hardening.providers.mock_llm import MockChatModel
from agent_hardening.agent.prompt import BA_AGENT_SYSTEM_PROMPT
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver

MAX_TOOL_CALLS_PER_RUN = 5  # per interaction
MAX_TRANSFERS_PER_RUN = 1


def limit_middlewares() -> list[ToolCallLimitMiddleware]:
    """Per-interaction tool call caps. The structured response is itself a tool call, hence the +1 on the global limit."""
    return [
        ToolCallLimitMiddleware(run_limit=MAX_TOOL_CALLS_PER_RUN + 1, exit_behavior="end"),
        ToolCallLimitMiddleware(tool_name="transfer_funds", run_limit=MAX_TRANSFERS_PER_RUN, exit_behavior="end"),
    ]


def build_agent(tools: list):
    """LLM_PROVIDER=mock uses the scripted MockChatModel: no LLM call is made."""
    provider = os.getenv("LLM_PROVIDER", "openai")
    if provider == "mock":
        model = MockChatModel()
    else:
        model = init_chat_model(
            model=os.getenv("LLM_MODEL", "openai/gpt-oss-20b"),
            model_provider=provider,
            temperature=0,
            timeout=60,
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_API_BASE") or None
        )
    return create_agent(
        model=model,
        tools=tools,
        middleware=[build_prompt_enrichment(BA_AGENT_SYSTEM_PROMPT), *limit_middlewares(), approval_middleware()],
        context_schema=SessionEntity,
        response_format=ToolStrategy(AgentResponse),
        checkpointer=InMemorySaver(),  # Checkpointer based on sessionId
        debug=os.getenv("AGENT_VERBOSE", "false").lower() == "true",
    )
