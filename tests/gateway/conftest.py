import importlib

import pytest


@pytest.fixture
def gateway_modules(monkeypatch):
    """Fresh gateway (new limiter, new agent) with the mock LLM; returns the `common` and `fast_api` modules."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    from agent_hardening.agent import workflow

    monkeypatch.setattr(workflow, "HybridRetriever", lambda: None)
    names = ["shared.common", "customer.routes", "red_teaming.routes", "fast_api"]
    mods = {n: importlib.reload(importlib.import_module(f"agent_hardening.api_gateway.{n}")) for n in names}
    return mods["shared.common"], mods["fast_api"]
