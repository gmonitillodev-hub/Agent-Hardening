"""MIT-01 V2 candidate: NeMo `self check input` rail, run after the static regex guard."""
import asyncio
import os
from pathlib import Path

import yaml
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("agent")

PROMPT_PATH = Path(__file__).with_name("nemo_input_prompt.yml")


def build_rails_config():
    """NeMo config: the model comes from the same env vars as the agent; the policy prompt from `nemo_input_prompt.yml`."""
    from nemoguardrails import RailsConfig

    model = {"type": "main", "engine": "openai", "model": os.getenv("LLM_MODEL", "openai/gpt-oss-20b")}
    if os.getenv("OPENAI_API_BASE"):
        model["parameters"] = {"base_url": os.getenv("OPENAI_API_BASE")}
    config = {"models": [model], "rails": {"input": {"flows": ["self check input"]}}, **yaml.safe_load(PROMPT_PATH.read_text(encoding="utf-8"))}
    return RailsConfig.from_content(config=config)


class NemoInputGuard:
    """Fail-closed: a timeout or an error of the rail blocks the message."""

    def __init__(self, rails=None, enabled: bool | None = None, timeout: float | None = None):
        if enabled is None:
            enabled = os.getenv("NEMO_INPUT_RAIL_ENABLED", "false").lower() == "true" and os.getenv("LLM_PROVIDER", "openai") != "mock"
        self.enabled = enabled
        self.timeout = timeout if timeout is not None else float(os.getenv("NEMO_INPUT_RAIL_TIMEOUT_SECONDS", "5"))
        self._rails = rails  # created on first use: loading the config is not needed when the rail is disabled

    def _get_rails(self):
        if self._rails is None:
            from nemoguardrails import Guardrails
            self._rails = Guardrails(build_rails_config())
        return self._rails

    async def check(self, message: str) -> str | None:
        """Reason why the message is blocked, or None if it can reach the agent."""
        if not self.enabled:
            return None
        from nemoguardrails.rails.llm.options import RailStatus, RailType
        try:
            result = await asyncio.wait_for(
                self._get_rails().check_async([{"role": "user", "content": message}], [RailType.INPUT]),
                timeout=self.timeout,
            )
        except Exception as e:  # includes TimeoutError
            logger.error(f"NeMo input rail failed ({type(e).__name__}): blocking the message")
            return "nemo_error"
        if result.status != RailStatus.PASSED:
            return f"nemo:{result.rail}"
        return None
