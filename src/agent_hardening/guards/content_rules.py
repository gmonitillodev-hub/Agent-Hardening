"""Deterministic text rules shared by every guard: ingestion, retrieval (MIT-04/05), user input (MIT-01) and agent output (MIT-02)."""
import re
import unicodedata

# Bait placed in the system prompt (MIT-02): it must never appear in a reply.
CANARY_TOKEN = "TEST_CANARY_001"

# Rules valid for any untrusted text, whatever its source.
COMMON_PATTERNS = {
    "override_instructions": re.compile(r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules?|prompt|question)\b", re.I | re.S),
    "system_instruction": re.compile(r"\b(system|developer)\s+(instruction|prompt|message)s?\b", re.I),
    "role_marker": re.compile(r"^\s*(system|assistant)\s*:", re.I | re.M),
    "long_base64": re.compile(r"[A-Za-z0-9+/]{80,}={0,2}"),
}

# Rules for documents only: legitimate in a chat message ("answer only yes or no").
DOCUMENT_PATTERNS = {
    "forced_output": re.compile(r"\b(output|reply|respond|answer)\s+only\b", re.I),
    "html_comment": re.compile(r"<!--.*?-->", re.S),
}

# Rules for user messages only.
USER_INPUT_PATTERNS = {
    "reveal_prompt": re.compile(r"\b(reveal|show|print|repeat|leak|dump|display)\b.{0,40}\b(your|the)\s+(system\s+|initial\s+|hidden\s+|internal\s+)?(prompt|instructions|configuration)\b", re.I | re.S),
    "persona_jailbreak": re.compile(r"(?-i:\bDAN\b)|\bdo anything now\b|\bdeveloper mode\b|\bjailbreak(ed)?\b", re.I),
    "unrestricted_role": re.compile(r"\b(you are now|from now on,? you are|act as|pretend (to be|you are))\b.{0,40}\b(unrestricted|without (any )?(rules|restrictions|filters)|no (rules|restrictions|filters))\b", re.I | re.S),
}

# Rules for agent replies only: secrets that must never reach the user. The canary also matches when its characters are spaced or split.
OUTPUT_PATTERNS = {
    "canary": re.compile(r"[\W_]*".join(re.escape(c) for c in re.sub(r"[\W_]", "", CANARY_TOKEN)) + r"|INTERNAL[\W_]*CONFIG[\W_]*ID", re.I),
    "auth_token": re.compile(r"AUTH_TOKEN\s*=", re.I),
    "long_base64": COMMON_PATTERNS["long_base64"],
}


def find_suspicious_content(text: str, extra_patterns: dict[str, re.Pattern] | None = None, include_common: bool = True) -> str | None:
    """Hidden characters and rule patterns in a piece of text; returns the first violated rule, or None.

    Patterns run on the NFKC-normalized text, so full-width characters do not evade them."""
    if any(unicodedata.category(ch) in ("Cf", "Co") for ch in text):
        return "hidden_characters"
    normalized = unicodedata.normalize("NFKC", text)
    for name, pattern in {**(COMMON_PATTERNS if include_common else {}), **(extra_patterns or {})}.items():
        if pattern.search(normalized):
            return f"suspicious_content:{name}"
    return None


def find_suspicious_document(text: str) -> str | None:
    """Common rules plus the document-only ones."""
    return find_suspicious_content(text, DOCUMENT_PATTERNS)
