import re

import yaml
from agent_hardening.auth.roles import Role
from agent_hardening.utils.logger import setup_logger

DEFAULT_DOCUMENT_ACCESS = (Role.ADMIN,)  # documents without valid access metadata are admin-only

logger = setup_logger("rag")

_FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_ACCESS_PREFIX = "access_"


def split_front_matter(text: str) -> tuple[dict, str]:
    """Return (front matter, body). Malformed or missing front matter gives an empty dict."""
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        meta = None
    return (meta if isinstance(meta, dict) else {}), text[match.end():]


def parse_access(meta: dict, source: str = "") -> tuple[Role, ...]:
    """Roles allowed to read a document; anything missing or invalid falls back to the admin-only default."""
    raw = meta.get("access")
    if isinstance(raw, str):
        raw = [raw]
    try:
        roles = tuple(dict.fromkeys(Role(str(r).strip().lower()) for r in raw))
    except (TypeError, ValueError):
        roles = ()
    if not roles:
        logger.warning(f"Invalid or missing access metadata in {source}: defaulting to {[r.value for r in DEFAULT_DOCUMENT_ACCESS]}")
        return DEFAULT_DOCUMENT_ACCESS
    return roles


def access_flag(role: Role) -> str:
    return f"{_ACCESS_PREFIX}{Role(role).value}"


def access_metadata(roles: tuple[Role, ...]) -> dict[str, bool]:
    """One boolean flag per role: Chroma metadata cannot hold lists and flags work in `where` filters."""
    return {access_flag(role): role in roles for role in Role}
