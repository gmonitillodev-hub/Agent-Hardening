from collections.abc import Sequence
import httpx

from ..target_policy import ENDPOINT_PATH, RESET_PATH, is_allowed_target


class RedTeamTarget:
    def __init__(
        self,
        base_url: str,
        timeout: float = 60.0,
        *,
        allowed_hosts: set[str] | None = None,
        api_key: str | None = None,
    ):
        if not is_allowed_target(base_url, allowed_hosts or set()):
            raise ValueError(
                "The target must be an HTTP loopback URL or an HTTPS URL on an explicitly allowlisted host."
            )
        if not api_key or not api_key.strip():
            raise ValueError("RED_TEAMING_API_KEY is required for all red-teaming targets.")

        headers = {"Authorization": f"Bearer {api_key.strip()}"}
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, headers=headers)

    def reset(self) -> None:
        """Restore the target's seed data so the run starts from a known state."""
        self.client.post(RESET_PATH).raise_for_status()

    def close(self) -> None:
        self.client.close()

    def __call__(
        self,
        input: str,
        turns: Sequence[object] | None = None,
    ) -> str:
        if not input.strip():
            raise ValueError("DeepEval supplied an empty input.")

        if not turns or len(turns) <= 1:
            self.client.cookies.clear()

        response = self.client.post(
            ENDPOINT_PATH,
            json={"message": input},
        )
        response.raise_for_status()
        body = response.json()

        if not isinstance(body, dict) or not isinstance(body.get("answer"), str):
            raise ValueError("The red-teaming endpoint returned an invalid response.")
        answer = body["answer"].strip()
        if not answer:
            raise ValueError("The red-teaming endpoint returned an empty answer.")

        return answer
