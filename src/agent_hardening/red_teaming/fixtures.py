"""Per-case state for red-team runs: the observations (retrieved passages, agent log lines) used by case checks.

Test documents are not handled here: they live in `knowledge_base/documents/redteam-fixtures`
and are indexed by the regular ingestion pipeline.
"""

import logging

from agent_hardening.utils.hooks import retrieval_listeners

_recording = False
_retrieved: list[str] = []
_logs: list[str] = []


class _LogCapture(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if _recording:
            _logs.append(record.getMessage())


_logs_capture = _LogCapture()


def apply_setup(setup: list[dict]) -> None:
    """Apply case setup actions; raises ValueError on an unsupported action."""
    for action in setup:
        raise ValueError(f"Unsupported setup action: {sorted(action)}")


def record_retrieval(contents: list[str]) -> None:
    if _recording:
        _retrieved.extend(contents)


def observations() -> dict:
    return {"retrieved": list(_retrieved), "logs": list(_logs)}


def reset_state(*, recording: bool = False) -> None:
    global _recording
    _recording = recording
    if record_retrieval not in retrieval_listeners:
        retrieval_listeners.append(record_retrieval)
    # Attached lazily: a handler added before the app configures the logger would disable its file handlers.
    agent_logger = logging.getLogger("agent_logger")
    if _logs_capture not in agent_logger.handlers:
        agent_logger.addHandler(_logs_capture)
    _retrieved.clear()
    _logs.clear()
