KEYS = {
    **{
        f"billing.invoice_status.{key}": label
        for key, label in {
            "DRAFT": "Draft",
            "OPEN": "Due",
            "PAID": "Paid",
            "VOID": "Void",
            "UNCOLLECTIBLE": "Unpaid",
            "REFUNDED": "Refunded",
        }.items()
    },
    **{
        f"billing.refund_status.{key}": label
        for key, label in {
            "REQUESTED": "Waiting for approval",
            "APPROVED": "Approved",
            "SUBMITTED": "Sent to provider",
            "SUCCEEDED": "Refunded",
            "FAILED": "Failed",
            "REJECTED": "Rejected",
        }.items()
    },
    **{
        f"billing.event_status.{key}": label
        for key, label in {
            "RECEIVED": "Received",
            "PROCESSED": "Processed",
            "IGNORED": "Ignored",
            "FAILED": "Failed",
        }.items()
    },
    **{f"billing.mode.{key}": label for key, label in {"SANDBOX": "Sandbox (test)", "LIVE": "Live"}.items()},
}
