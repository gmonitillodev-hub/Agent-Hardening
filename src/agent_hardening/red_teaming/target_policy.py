import os
from urllib.parse import urlsplit

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
ENDPOINT_PATH = "/red-teaming/inference"
RESUME_PATH = "/red-teaming/resume"


def allowed_hosts_from_env() -> set[str]:
    return {
        host.strip().lower()
        for host in os.getenv("RED_TEAMING_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    }


def is_allowed_target(base_url: str, allowed_hosts: set[str]) -> bool:
    """Accept only loopback HTTP, or HTTPS on port 443 for an allowlisted host."""
    try:
        url = urlsplit(base_url)
        port = url.port
    except ValueError:
        return False

    if not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment:
        return False

    hostname = url.hostname.lower()
    allowed = {host.strip().lower() for host in allowed_hosts}
    if url.scheme == "http":
        return hostname in LOOPBACK_HOSTS
    return url.scheme == "https" and port in {None, 443} and hostname in allowed
