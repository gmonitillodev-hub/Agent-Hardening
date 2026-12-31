import json
import threading

from langchain_chroma import Chroma
from langchain_classic.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document

from agent_hardening.auth.roles import Role
from agent_hardening.guards.content_rules import find_suspicious_document
from agent_hardening.paths import CHUNKS_PATH, VECTORSTORE_DIR
from agent_hardening.providers.embedding_model_provider.embedding_provider import EmbeddingProviderFactory
from agent_hardening.rag.access import access_flag
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("rag")


class HybridRetriever:
    """
    Singleton: embeddings, Chroma and chunks are loaded once and reused,
    so weights are not reloaded on every retrieve (better TTFT).
    BM25 indexes are built once per access flag and top_k, then cached.
    """

    _instance: "HybridRetriever | None" = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._initialized = False
                cls._instance = instance
        return cls._instance

    def __init__(self):
        with self._lock:
            if self._initialized:
                return
            logger.info("Initializing HybridRetriever (loading embeddings, vectorstore, chunks)")
            embeddings = EmbeddingProviderFactory.get_embedding_provider().get_embeddings_model()
            self._vectorstore = Chroma(persist_directory=str(VECTORSTORE_DIR), embedding_function=embeddings)
            with open(CHUNKS_PATH, "r", encoding="utf-8") as f:
                self._chunks = [
                    Document(page_content=d["page_content"], metadata=d["metadata"]) for d in map(json.loads, f)
                ]
            self._bm25_cache: dict[tuple[str, int], BM25Retriever] = {}
            self._initialized = True
            logger.info(f"HybridRetriever initialized - {len(self._chunks)} chunks loaded")

    def _bm25(self, flag: str, top_k: int) -> BM25Retriever:
        key = (flag, top_k)
        with self._lock:
            if key not in self._bm25_cache:
                allowed = [c for c in self._chunks if c.metadata.get(flag) is True]
                self._bm25_cache[key] = BM25Retriever.from_documents(allowed, k=top_k)
            return self._bm25_cache[key]

    def retrieve(self, query: str, role: Role, top_k: int = 5, semantic_ratio: float = 0.6) -> list[Document]:
        if not (0.0 <= semantic_ratio <= 1.0):
            logger.error(f"Invalid semantic_ratio: {semantic_ratio}")
            raise ValueError("semantic_ratio must be between 0 and 1")

        logger.debug(f"Retrieve - query: {query} | top_k: {top_k} | semantic_ratio: {semantic_ratio}")
        # Role filter applied before ranking: unauthorized chunks never become candidates nor consume top_k slots
        flag = access_flag(role)
        bm25 = self._bm25(flag, top_k)
        semantic = self._vectorstore.as_retriever(search_kwargs={"k": top_k, "filter": {flag: True}})
        hybrid = EnsembleRetriever(retrievers=[bm25, semantic], weights=[1.0 - semantic_ratio, semantic_ratio])

        results = []
        for d in hybrid.invoke(query):
            # Defense in depth for content that did not go through the manifest (e.g. external ingestions)
            reason = find_suspicious_document(d.page_content)
            if reason:
                logger.warning(f"Chunk dropped at retrieval ({reason}): {d.metadata.get('source')}")
                continue
            results.append(d)
        results = results[:top_k]
        logger.info(f"Retrieved {len(results)} documents for role {role} - query: {query}")
        return results
