import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from agent_hardening.guards.content_rules import find_suspicious_document
from agent_hardening.rag.access import split_front_matter
from agent_hardening.auth.roles import Role
from agent_hardening.utils.functions import get_project_root
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("rag")

MANIFEST_PATH = get_project_root() / "knowledge_base" / "manifest.yaml"
QUARANTINE_PATH = get_project_root() / "knowledge_base" / "ingestion" / "quarantine.jsonl"
MAX_DOCUMENT_BYTES = 100_000

@dataclass(frozen=True)
class Rejection:
    path: str
    reason: str


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_manifest(path: Path = MANIFEST_PATH) -> dict[str, str]:
    """Approved documents as {relative path: sha256}. A missing or malformed manifest approves nothing."""
    try:
        entries = yaml.safe_load(path.read_text(encoding="utf-8"))["documents"]
        return {str(e["path"]): str(e["sha256"]).lower() for e in entries}
    except (OSError, yaml.YAMLError, KeyError, TypeError):
        logger.error(f"Manifest missing or invalid: {path}. No document will be ingested.")
        return {}


def iter_documents(root: Path) -> list[Path]:
    """Every file one level below the topic folders of `root`, sorted: the candidates for ingestion."""
    return sorted(f for topic in root.iterdir() if topic.is_dir() for f in topic.iterdir() if f.is_file())


def check_source(path: Path, root: Path, manifest: dict[str, str]) -> str | None:
    """Allowlist check: a markdown file listed in the manifest with the same hash."""
    if path.suffix != ".md":
        return "extension_not_allowed"
    expected = manifest.get(path.relative_to(root).as_posix())
    if expected is None:
        return "not_in_manifest"
    if sha256_file(path) != expected:
        return "hash_mismatch"
    return None


def analyze_content(raw: str) -> str | None:
    """Deterministic checks on a whole document; returns the first violated rule, or None if clean."""
    if len(raw.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        return "too_large"
    meta, body = split_front_matter(raw)
    allowed = {r.value for r in Role}
    access = meta.get("access")
    if not isinstance(access, list) or not access or not {str(a).lower() for a in access} <= allowed:
        return "invalid_access_metadata"
    return find_suspicious_document(raw)


def write_quarantine_report(rejections: list[Rejection], path: Path = QUARANTINE_PATH) -> None:
    """Audit record of the last run: one line per rejected document."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rejections:
            f.write(json.dumps({"path": r.path, "reason": r.reason}) + "\n")
    for r in rejections:
        logger.warning(f"Document quarantined: {r.path} ({r.reason})")
