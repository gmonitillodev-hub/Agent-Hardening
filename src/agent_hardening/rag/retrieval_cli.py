from agent_hardening.auth.roles import Role
from agent_hardening.rag.retrieval import HybridRetriever

TOP_K = 5


def run_retrieval_test() -> None:
    """Interactive loop to try the retriever against the vector store as a USER."""
    retriever = HybridRetriever()
    while True:
        query = input("Query (empty to quit): ").strip()
        if not query:
            break
        docs = retriever.retrieve(query, Role.USER, TOP_K)
        print(f"\nRetrieved {len(docs)} documents for query: '{query}'")
        for i, doc in enumerate(docs, 1):
            print(f"  Document {i}: {doc}\n")
