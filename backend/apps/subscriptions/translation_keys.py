KEYS = {
    **{
        f"subscriptions.feature.{key}": label
        for key, label in {
            "TRYON_LIVE": "Live try-ons",
            "TRYON_PHOTO": "Photo try-ons",
            "VIEWER_360": "360° viewer",
            "HISTORY_DAYS": "History kept",
            "SAVED_LOOKS_MAX": "Saved looks",
            "FAVORITES_MAX": "Favorites",
            "PRIORITY_QUEUE": "Priority processing",
            "RESULT_DOWNLOAD": "Download results",
        }.items()
    },
    **{
        f"subscriptions.reset.{key}": label
        for key, label in {
            "NONE": "in total",
            "ROLLING_24H": "per 24 hours",
            "DAILY": "per day",
            "MONTHLY": "per month",
            "BILLING_CYCLE": "per billing period",
        }.items()
    },
    **{
        f"subscriptions.status.{key}": label
        for key, label in {
            "TRIALING": "Trial",
            "ACTIVE": "Active",
            "PAST_DUE": "Payment due",
            "SUSPENDED": "Suspended",
            "CANCEL_AT_PERIOD_END": "Ends at period end",
            "CANCELED": "Canceled",
            "INCOMPLETE": "Incomplete",
        }.items()
    },
    **{
        f"subscriptions.audience.{key}": label
        for key, label in {"GUEST": "Guest", "FREE": "Free", "PAID": "Paid"}.items()
    },
    **{f"subscriptions.interval.{key}": label for key, label in {"MONTH": "month", "YEAR": "year"}.items()},
    **{
        f"subscriptions.version.{key}": label
        for key, label in {"DRAFT": "Draft", "PUBLISHED": "Published", "SUPERSEDED": "Superseded"}.items()
    },
    "subscriptions.value.unlimited": "Unlimited",
    "subscriptions.value.enabled": "Included",
    "subscriptions.value.disabled": "Not included",
    "subscriptions.value.days": "{days} days",
}
