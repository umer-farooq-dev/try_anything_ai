"""Cloudflare Turnstile server-side verification (OQ-5)."""

import requests

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class CaptchaUnavailable(Exception):
    """Turnstile could not be reached; callers fail closed for risky guests."""


def verify(*, secret: str, token: str, remote_ip: str | None) -> bool:
    data = {"secret": secret, "response": token}
    if remote_ip:
        data["remoteip"] = remote_ip
    try:
        response = requests.post(SITEVERIFY_URL, data=data, timeout=5)
        response.raise_for_status()
        return bool(response.json().get("success"))
    except (requests.RequestException, ValueError) as exc:
        raise CaptchaUnavailable from exc
