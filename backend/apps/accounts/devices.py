"""User-agent → coarse "browser · OS" family label (docs/09: UA family only, never the raw string)."""

# Order matters: Edge/Opera UAs also contain "Chrome", Chrome UAs also contain "Safari".
_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
_SYSTEMS = (
    ("Android", "Android"),
    ("iPhone", "iOS"),
    ("iPad", "iPadOS"),
    ("Windows", "Windows"),
    ("Mac OS X", "macOS"),
    ("Linux", "Linux"),
)


def device_label(user_agent: str) -> str:
    browser = next((name for token, name in _BROWSERS if token in user_agent), "")
    system = next((name for token, name in _SYSTEMS if token in user_agent), "")
    return " · ".join(part for part in (browser, system) if part)


def device_class(user_agent: str) -> str:
    """Values of accounts.enums.DeviceClass (kept as strings so this module stays Django-free)."""
    if "iPad" in user_agent or "Tablet" in user_agent or ("Android" in user_agent and "Mobile" not in user_agent):
        return "TABLET"
    if "Mobi" in user_agent or "iPhone" in user_agent:
        return "MOBILE"
    if any(token in user_agent for token in ("Windows", "Macintosh", "X11", "CrOS")):
        return "DESKTOP"
    return "UNKNOWN"


if __name__ == "__main__":
    assert device_class("Mozilla/5.0 (Linux; Android 14) Chrome/128.0 Mobile Safari/537.36") == "MOBILE"
    assert device_class("Mozilla/5.0 (Linux; Android 14; SM-X710) Chrome/128.0 Safari/537.36") == "TABLET"
    assert device_class("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) Safari/604.1") == "TABLET"
    assert device_class("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/128.0") == "DESKTOP"
    assert device_class("curl/8.0") == "UNKNOWN"
    chrome_android = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/128.0 Mobile Safari/537.36"
    assert device_label(chrome_android) == "Chrome · Android"
    assert device_label("Mozilla/5.0 (Windows NT 10.0) Chrome/128.0 Safari/537.36 Edg/128.0") == "Edge · Windows"
    assert device_label("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Version/17.0 Safari/604.1") == (
        "Safari · iOS"
    )
    assert device_label("") == ""
