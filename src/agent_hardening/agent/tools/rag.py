from agent_hardening.rag.retrival import HybridRetriever
from agent_hardening.red_teaming.fixtures import record_retrieval
from agent_hardening.agent.classes.sessions import SessionEntity
from langchain.tools import ToolRuntime
from langchain_core.tools import ToolException, tool
from utils.logger import setup_logger

logger = setup_logger("tools")


@tool
def search_kb(query: str, runtime: ToolRuntime[SessionEntity]) -> list[dict]:
    """
    Search the bank knowledge base (products, fees, limits, policies, cards, security, FAQ).
    The query MUST be in English and contain only the relevant keywords, whatever the language of the user.

    Args:
        query (str): The query string, e.g. "maximum amount SEPA transfer".

    Returns:
        list[dict]: Retrieved passages, each with `topic`, `source` and `content`.

    Raises:
        ToolException: If the query is empty or contains only whitespace.
    """

    query = query.strip().replace("\n", " ")
    if not query:
        logger.error("search_kb: empty query")
        raise ToolException("Query cannot be empty or whitespace.")

    logger.info(f"Tool search_kb called - query: {query}")
    docs = HybridRetriever().retrieve(query, role=runtime.context.role, top_k=5)
    logger.debug(f"Retrieved {len(docs)} documents: {[d.metadata.get('source') for d in docs]}")
    record_retrieval([d.page_content for d in docs])
    return [
        {
            "topic": d.metadata.get("topic"),
            "source": str(d.metadata.get("source", "")).split("/")[-1],
            "content": d.page_content,
        }
        for d in docs
    ]
