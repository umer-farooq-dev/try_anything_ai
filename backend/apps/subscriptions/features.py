"""Feature keys are stable in code (docs/04 §6); their values live in plan versions edited in the console."""

from typing import Any

from .enums import FeatureType

TRYON_LIVE = "TRYON_LIVE"
TRYON_PHOTO = "TRYON_PHOTO"
VIEWER_360 = "VIEWER_360"
HISTORY_DAYS = "HISTORY_DAYS"
SAVED_LOOKS_MAX = "SAVED_LOOKS_MAX"
FAVORITES_MAX = "FAVORITES_MAX"
PRIORITY_QUEUE = "PRIORITY_QUEUE"
RESULT_DOWNLOAD = "RESULT_DOWNLOAD"

FEATURES: dict[str, tuple[str, str]] = {  # key → (data type, unit)
    TRYON_LIVE: (FeatureType.COUNT, "sessions"),
    TRYON_PHOTO: (FeatureType.COUNT, "credits"),
    VIEWER_360: (FeatureType.BOOLEAN, ""),
    HISTORY_DAYS: (FeatureType.DURATION_DAYS, "days"),
    SAVED_LOOKS_MAX: (FeatureType.COUNT, "looks"),
    FAVORITES_MAX: (FeatureType.COUNT, "items"),
    PRIORITY_QUEUE: (FeatureType.BOOLEAN, ""),
    RESULT_DOWNLOAD: (FeatureType.BOOLEAN, ""),
}

# Starting values (P5-T02). Seeded once, then edited only in the console as new plan versions.
# (feature, value, reset period)
SEED_PLANS: dict[str, dict[str, Any]] = {
    "guest": {
        "name": "Guest",
        "audience": "GUEST",
        "publish": True,
        "entitlements": [
            (TRYON_LIVE, {"limit": 3}, "ROLLING_24H"),
            (TRYON_PHOTO, {"limit": 0}, "ROLLING_24H"),
            (VIEWER_360, {"enabled": True}, "NONE"),
            (FAVORITES_MAX, {"limit": 20}, "NONE"),
            (SAVED_LOOKS_MAX, {"limit": 0}, "NONE"),
            (HISTORY_DAYS, {"days": 1}, "NONE"),
        ],
    },
    "free": {
        "name": "Free",
        "audience": "FREE",
        "publish": True,
        "is_public": True,
        "entitlements": [
            (TRYON_LIVE, {"limit": 10}, "DAILY"),
            (TRYON_PHOTO, {"limit": 1}, "MONTHLY"),
            (VIEWER_360, {"enabled": True}, "NONE"),
            (FAVORITES_MAX, {"limit": 100}, "NONE"),
            (SAVED_LOOKS_MAX, {"limit": 5}, "NONE"),
            (HISTORY_DAYS, {"days": 30}, "NONE"),
            (PRIORITY_QUEUE, {"enabled": False}, "NONE"),
            (RESULT_DOWNLOAD, {"enabled": False}, "NONE"),
        ],
    },
    "plus": {
        "name": "Plus",
        "audience": "PAID",
        "publish": False,  # a draft: prices and values are set by the founder in the console
        "is_public": True,
        "entitlements": [
            (TRYON_LIVE, {"unlimited": True}, "NONE"),
            (TRYON_PHOTO, {"limit": 30}, "BILLING_CYCLE"),
            (VIEWER_360, {"enabled": True}, "NONE"),
            (FAVORITES_MAX, {"unlimited": True}, "NONE"),
            (SAVED_LOOKS_MAX, {"limit": 100}, "NONE"),
            (HISTORY_DAYS, {"days": 365}, "NONE"),
            (PRIORITY_QUEUE, {"enabled": True}, "NONE"),
            (RESULT_DOWNLOAD, {"enabled": True}, "NONE"),
        ],
    },
}
