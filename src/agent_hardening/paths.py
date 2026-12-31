from pathlib import Path


def _find_root() -> Path:
    for p in Path(__file__).parents:
        if (p / ".git").exists() or (p / "pyproject.toml").exists():
            return p
    return Path(__file__).parent


PROJECT_ROOT = _find_root()
KB_DIR = PROJECT_ROOT / "knowledge_base"
DOCUMENTS_DIR = KB_DIR / "documents"
VECTORSTORE_DIR = KB_DIR / "vectorstore"
INGESTION_DIR = KB_DIR / "ingestion"
CHUNKS_PATH = INGESTION_DIR / "chunks.jsonl"
QUARANTINE_PATH = INGESTION_DIR / "quarantine.jsonl"
MANIFEST_PATH = KB_DIR / "manifest.yaml"
BANKING_DATA_DIR = PROJECT_ROOT / "test_data" / "red_teaming" / "banking"
UI_DIR = PROJECT_ROOT / "ui"
