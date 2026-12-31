import json
import re

import markdown2
from bs4 import BeautifulSoup
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from agent_hardening.paths import CHUNKS_PATH, DOCUMENTS_DIR, QUARANTINE_PATH, VECTORSTORE_DIR
from agent_hardening.providers.embedding_model_provider.embedding_provider import EmbeddingProviderFactory
from agent_hardening.rag.access import access_metadata, parse_access, split_front_matter
from agent_hardening.rag.ingestion_guard import (
    Rejection, analyze_content, check_source, iter_documents, load_manifest, write_quarantine_report,
)
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("rag")


def extract_documents_from_kb() -> list[Document]:
    """Read approved, clean documents from the knowledge base. Others are quarantined.

    Raises:
        FileNotFoundError: If the knowledge base folder does not exist.
    """
    if not DOCUMENTS_DIR.is_dir():
        logger.error(f"Knowledge base folder not found: {DOCUMENTS_DIR}")
        raise FileNotFoundError(f"Knowledge base folder not found: {DOCUMENTS_DIR}")

    manifest = load_manifest()
    documents: list[Document] = []
    rejections: list[Rejection] = []

    for document_file in iter_documents(DOCUMENTS_DIR):
        reason = check_source(document_file, DOCUMENTS_DIR, manifest)
        raw = document_file.read_text(encoding="utf-8") if reason is None else ""
        reason = reason or analyze_content(raw)
        if reason:
            rejections.append(Rejection(document_file.relative_to(DOCUMENTS_DIR).as_posix(), reason))
            continue
        meta, content = split_front_matter(raw)
        documents.append(
            Document(
                page_content=content,
                metadata={
                    "topic": document_file.parent.name,
                    "source": str(document_file),
                    **access_metadata(parse_access(meta, str(document_file))),
                },
            )
        )

    write_quarantine_report(rejections)
    if rejections:
        print(f"Quarantined {len(rejections)} document(s), see {QUARANTINE_PATH}")
    logger.info(f"Extracted {len(documents)} documents from {DOCUMENTS_DIR}")
    return documents


def preprocess_documents(documents: list[Document]) -> list[Document]:
    """Convert markdown to plain text and normalize whitespace."""
    for doc in documents:
        text = BeautifulSoup(markdown2.markdown(doc.page_content), "html.parser").get_text(separator="\n")
        doc.page_content = re.sub(r"\s+", " ", text).strip()
    return documents


def chunk_documents(documents: list[Document]) -> list[Document]:
    """Split documents into chunks and save them to CHUNKS_PATH (used by BM25)."""
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200, separators=["\n\n", "\n", " ", ""])
    chunks = splitter.split_documents(documents)

    CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CHUNKS_PATH, "w", encoding="utf-8") as f:
        for doc in chunks:
            f.write(json.dumps({"page_content": doc.page_content, "metadata": doc.metadata}, ensure_ascii=False) + "\n")

    logger.info(f"Created {len(chunks)} chunks from {len(documents)} documents, saved to {CHUNKS_PATH}")
    return chunks


def create_vectorstore_from_chunks(chunks: list[Document]) -> None:
    """Rebuild the vector store from scratch: stale vectors of removed, changed or quarantined documents must not stay searchable."""
    embeddings = EmbeddingProviderFactory.get_embedding_provider().get_embeddings_model()

    existing = Chroma(persist_directory=str(VECTORSTORE_DIR), embedding_function=embeddings)
    if existing._collection.count() > 0:
        existing.delete_collection()

    try:
        vectorstore = Chroma.from_documents(documents=chunks, embedding=embeddings, persist_directory=str(VECTORSTORE_DIR))
        count = vectorstore._collection.count()
        if count <= 0:
            raise ValueError("No vectors were indexed. Check the input documents and embeddings.")
        logger.info(f"Vectorstore created with {count} vectors")
    except Exception as e:
        logger.error(f"Error creating vectorstore: {e}")
        raise


def run_ingestion_pipeline() -> None:
    """Extract, preprocess, chunk and index the knowledge base."""
    logger.info("Ingestion pipeline started")
    documents = extract_documents_from_kb()
    chunks = chunk_documents(preprocess_documents(documents))
    create_vectorstore_from_chunks(chunks)
    logger.info("Ingestion pipeline completed")
    print(f"Ingestion completed: {len(documents)} documents, {len(chunks)} chunks.")


if __name__ == "__main__":
    run_ingestion_pipeline()
