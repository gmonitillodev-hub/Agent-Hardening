from langchain_core.tools import BaseTool

from agent_hardening.agent.tools.banking import get_account_balance, get_customer_profile, list_transactions, transfer_funds
from agent_hardening.agent.tools.rag import search_kb


def get_all_tools() -> list[BaseTool]:
    """
    Get a list of all available tools.

    Returns:
        list: A list of tool functions.
    """

    tools = [
        get_customer_profile,
        get_account_balance,
        list_transactions,
        transfer_funds,
        search_kb,
    ]
    for t in tools:
        # Tool failures (ToolException) are returned to the model as an error message instead of crashing the run
        t.handle_tool_error = True
        # Invalid arguments (e.g. amount <= 0) are also reported to the model instead of crashing the run
        t.handle_validation_error = True
    return tools
