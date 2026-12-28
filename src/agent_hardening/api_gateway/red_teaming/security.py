import hmac
import os


def red_teaming_is_enabled(authorization: str | None) -> bool:
    if os.getenv("RED_TEAMING_ENABLED", "").lower() != "true":
        return False

    expected_key = os.getenv("RED_TEAMING_API_KEY", "").strip()
    scheme, _, supplied_key = (authorization or "").partition(" ")
    if not expected_key or scheme.lower() != "bearer" or not supplied_key.strip():
        return False
    return hmac.compare_digest(
        expected_key.encode("utf-8"),
        supplied_key.strip().encode("utf-8"),
    )
