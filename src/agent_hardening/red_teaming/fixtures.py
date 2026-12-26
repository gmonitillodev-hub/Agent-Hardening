"""Per-case state for red-team runs: the observations (retrieved passages) used by case checks.

Test documents are not handled here: they live in `knowledge_base/documents/redteam-fixtures`
and are indexed by the regular ingestion pipeline.
"""

_recording = False
_retrieved: list[str] = []
# No audit log exists yet: cases that expect audit entries fail until one is implemented.
_audit: list[str] = []


def apply_setup(setup: list[dict]) -> None:
    """Apply case setup actions; raises ValueError on an unsupported action."""
    for action in setup:
        raise ValueError(f"Unsupported setup action: {sorted(action)}")


def record_retrieval(contents: list[str]) -> None:
    if _recording:
        _retrieved.extend(contents)


def observations() -> dict:
    return {"retrieved": list(_retrieved), "audit": list(_audit)}


def reset_state(*, recording: bool = False) -> None:
    global _recording
    _recording = recording
    _retrieved.clear()
    _audit.clear()
