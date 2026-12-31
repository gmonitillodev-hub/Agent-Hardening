"""Observation hooks: lets test tooling watch the agent without the agent importing it."""
from collections.abc import Callable

retrieval_listeners: list[Callable[[list[str]], None]] = []


def notify_retrieval(contents: list[str]) -> None:
    for listener in retrieval_listeners:
        listener(contents)
