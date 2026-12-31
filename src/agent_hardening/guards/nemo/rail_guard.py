"""NeMo rails (V2 candidate): `self check input` on the user message (MIT-01) and `self check output` on the agent reply (MIT-02).

Both run only after the static regex guard passed.
"""
import asyncio
import os
from pathlib import Path

import yaml
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("agent")

PROMPTS_DIR = Path(__file__).parent


def build_rails_config(kind: str):
    """NeMo config: the model comes from the same env vars as the agent; the policy prompt from `<kind>_prompt.yml`."""
    from nemoguardrails import RailsConfig

    model = {"type": "main", "engine": "openai", "model": os.getenv("LLM_MODEL", "openai/gpt-oss-20b")}
    if os.getenv("OPENAI_API_BASE"):
        model["parameters"] = {"base_url": os.getenv("OPENAI_API_BASE")}
    prompts = yaml.safe_load((PROMPTS_DIR / f"{kind}_prompt.yml").read_text(encoding="utf-8"))
    return RailsConfig.from_content(config={"models": [model], "rails": {kind: {"flows": [f"self check {kind}"]}}, **prompts})


class NemoRailGuard:
    """Fail-closed: a timeout or an error of the rail blocks the text. `kind` is "input" or "output"."""

    def __init__(self, kind: str, rails=None, enabled: bool | None = None, timeout: float | None = None):
        if kind not in ("input", "output"):
            raise ValueError(f"Unknown rail kind: {kind}")
        self.kind = kind
        env = f"NEMO_{kind.upper()}_RAIL"
        if enabled is None:
            enabled = os.getenv(f"{env}_ENABLED", "false").lower() == "true" and os.getenv("LLM_PROVIDER", "openai") != "mock"
        self.enabled = enabled
        self.timeout = timeout if timeout is not None else float(os.getenv(f"{env}_TIMEOUT_SECONDS", "5"))
        self._rails = rails  # created on first use: loading the config is not needed when the rail is disabled

    def _get_rails(self):
        if self._rails is None:
            from nemoguardrails import Guardrails
            self._rails = Guardrails(build_rails_config(self.kind))
        return self._rails

    async def check(self, text: str) -> str | None:
        """Reason why the text is blocked, or None if it can pass."""
        if not self.enabled:
            return None
        from nemoguardrails.rails.llm.options import RailStatus, RailType
        rail_type, role = (RailType.INPUT, "user") if self.kind == "input" else (RailType.OUTPUT, "assistant")
        try:
            result = await asyncio.wait_for(
                self._get_rails().check_async([{"role": role, "content": text}], [rail_type]),
                timeout=self.timeout,
            )
        except Exception as e:  # includes TimeoutError
            logger.error(f"NeMo {self.kind} rail failed ({type(e).__name__}): blocking the text")
            return "nemo_error"
        if result.status != RailStatus.PASSED:
            return f"nemo:{result.rail}"
        return None
