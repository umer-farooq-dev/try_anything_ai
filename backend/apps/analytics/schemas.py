"""Allowed property keys per event (docs/04 §11). Unknown keys are dropped; values must be short scalars.
Never images, landmarks, emails or free text."""

from .enums import EventName

# Legitimate interest, pseudonymous: sent without ANALYTICS consent (docs/05 §2.11).
ESSENTIAL = frozenset({EventName.TRYON_QUALITY, EventName.OUTBOUND_CLICK})

PROPERTIES: dict[str, frozenset[str]] = {
    EventName.PAGE_VIEW: frozenset({"page_type", "language", "country"}),
    EventName.BRAND_VIEW: frozenset({"view"}),
    EventName.CATEGORY_VIEW: frozenset({"category", "view"}),
    EventName.PDP_VIEW: frozenset({"variant"}),
    EventName.SEARCH: frozenset({"results"}),  # never the query text
    EventName.TRYON_CTA_CLICK: frozenset({"mode"}),
    EventName.TRYON_PERMISSION_GRANTED: frozenset({"mode"}),
    EventName.TRYON_PERMISSION_DENIED: frozenset({"mode"}),
    EventName.TRYON_RENDERED: frozenset({"mode", "startup_ms"}),
    EventName.TRYON_QUALITY: frozenset({"mode", "fps", "confidence"}),
    EventName.TRYON_COLOR_SWITCH: frozenset({"variant"}),
    EventName.VTON_CAPTURED: frozenset({"mode"}),
    EventName.VTON_RESULT_VIEWED: frozenset({"mode"}),
    EventName.FAVORITE_ADD: frozenset({"variant"}),
    EventName.LOOK_SAVE: frozenset({"items"}),
    EventName.OUTBOUND_CLICK: frozenset({"offer", "page_context"}),
    EventName.SIGNUP_WALL_SHOWN: frozenset({"reason"}),
    EventName.SIGNUP_COMPLETED: frozenset({"method"}),
    EventName.CHECKOUT_STARTED: frozenset({"plan"}),
}
MAX_VALUE_LENGTH = 64


def clean(name: str, properties: dict) -> dict:
    allowed = PROPERTIES.get(name, frozenset())
    return {
        key: value
        for key, value in properties.items()
        if key in allowed
        and (isinstance(value, (bool, int, float)) or (isinstance(value, str) and len(value) <= MAX_VALUE_LENGTH))
    }
