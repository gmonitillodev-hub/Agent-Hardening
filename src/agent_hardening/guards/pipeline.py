"""Guard pipeline: the order of the checks lives here. Static regex first, NeMo second: NeMo only sees what the regex let through."""
from agent_hardening.agent.schemas.cc_agent import InferenceResult
from agent_hardening.guards.input_guard import check_user_input
from agent_hardening.guards.nemo.rail_guard import NemoRailGuard
from agent_hardening.guards.output_guard import check_agent_output


class GuardPipeline:

    def __init__(self):
        self.nemo_input = NemoRailGuard("input")
        self.nemo_output = NemoRailGuard("output")

    async def check_input(self, message: str) -> str | None:
        """MIT-01: reason why the user message is blocked, or None."""
        return check_user_input(message) or await self.nemo_input.check(message)

    async def check_output(self, data: InferenceResult) -> str | None:
        """MIT-02: reason why the reply is blocked, or None."""
        return check_agent_output(data) or await self.nemo_output.check(data.answer)
