from pathlib import Path

from agent_hardening.providers.embedding_model_provider.embedding_provider import EmbeddingProviderFactory
from langchain_chroma import Chroma
from agent_hardening.rag.access import access_flag
from agent_hardening.guards.content_rules import find_suspicious_document
from agent_hardening.auth.roles import Role
from agent_hardening.utils.functions import get_project_root
from langchain_community.retrievers import BM25Retriever
from langchain_classic.retrievers import EnsembleRetriever
import json
import threading
from langchain_core.documents import Document
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("rag")


class HybridRetriever:
    """
        Singleton: embeddings, Chroma and chunks are loaded once and reused.
        This avoid wrights loading for each retrieve improving the TTFT.
        
        Singleton because will be used in a tool, so We are confident that will
        not created more instances.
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
            embedding_provider = EmbeddingProviderFactory.get_embedding_provider()
            self._vectorstore = Chroma(
                persist_directory=str(get_project_root() / "knowledge_base" / "vectorstore"),
                embedding_function=embedding_provider.get_embeddings_model(),
            )
            chunks_path = Path(get_project_root() / "knowledge_base" / "ingestion" / "chunks.jsonl")
            self._chunks = []
            with open(chunks_path, "r", encoding="utf-8") as f:
                for line in f:
                    d = json.loads(line)
                    self._chunks.append(Document(page_content=d["page_content"], metadata=d["metadata"]))
            self._initialized = True
            logger.info(f"HybridRetriever initialized - {len(self._chunks)} chunks loaded")
            
            

    def retrieve(self, query: str, role: Role, top_k: int = 5, semantic_ratio: float = 0.6) -> list[Document]:
        
        if not (0.0 <= semantic_ratio <= 1.0):
            logger.error(f"Invalid semantic_ratio: {semantic_ratio}")
            raise ValueError("Il parametro semantic_ratio deve essere compreso tra 0 e 1")
    
    # Calcolo automatico del peso per il BM25
        bm25_weight = 1.0 - semantic_ratio
        logger.debug(f"Retrieve - query: {query} | top_k: {top_k} | semantic_ratio: {semantic_ratio}")
        # Role filter applied before ranking: unauthorized chunks never become candidates nor consume top_k slots
        flag = access_flag(role)
        allowed_chunks = [c for c in self._chunks if c.metadata.get(flag) is True]
        bm25 = BM25Retriever.from_documents(allowed_chunks, k=top_k)
        semantic = self._vectorstore.as_retriever(search_kwargs={"k": top_k, "filter": {flag: True}})
        # Hybrid — 40% BM25, 60% vector
        hybrid = EnsembleRetriever(retrievers=[bm25, semantic], weights=[bm25_weight, semantic_ratio])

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



def test_retrieve_documents_from_vectorstore():
    
    TOP_K = 5
    
    proceed = True
    while proceed:
        
    
        query = input(" Enter a query to retrieve documents from the vectorstore: ")
        retrieved_docs = HybridRetriever().retrieve(query, Role.USER, TOP_K)
        
        print(f"\n    Retrieved {len(retrieved_docs)} documents for query: '{query}'")
        for i, doc in enumerate(retrieved_docs):
            print(f"        Document {i+1}: {doc}... \n\n")  # Print first 200 characters of each document
            
        user_input = input("    Do you want to test the document retrieval from the vectorstore? (y/n): \n")
        if user_input.lower() == "y":
            proceed = True
            
        elif user_input.lower() == "n":
            proceed = False
            print(" Skipping document retrieval test.")
            break
        else:
            print(" Invalid input. Please enter 'y' or 'n'.")