"""Conversation memory of the agent: run config, history trimming and replacement of a turn."""
import os

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, trim_messages
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.graph.message import REMOVE_ALL_MESSAGES

MAX_MEMORY_TOKEN = 2000


def run_config(sessionId: str) -> dict:
    # recursion_limit caps agent steps (model + tool turns) so a looping agent fails instead of running forever
    return {
        "configurable": {"thread_id": sessionId},
        "recursion_limit": int(os.getenv("AGENT_RECURSION_LIMIT", "25")),
    }


def trim_history(agent, config: dict) -> None:
    history = agent.get_state(config).values.get("messages", [])
    if history:
        trimmed = trim_messages(
            history,
            max_tokens=MAX_MEMORY_TOKEN,
            strategy="last",
            token_counter=count_tokens_approximately,
            include_system=True, start_on="human",
        )
        if len(trimmed) < len(history):
            agent.update_state(config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *trimmed]})


async def replace_last_turn(agent, config: dict, text: str) -> None:
    """Replace everything after the last user message with a single assistant message."""
    history = (await agent.aget_state(config)).values.get("messages", [])
    last_human = max((i for i, m in enumerate(history) if isinstance(m, HumanMessage)), default=-1)
    await agent.aupdate_state(config, {"messages": [*(RemoveMessage(id=m.id) for m in history[last_human + 1:]), AIMessage(content=text)]})
