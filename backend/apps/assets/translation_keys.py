KEYS = {
    **{
        f"assets.state.{key}": label
        for key, label in {
            "DRAFT": "Draft",
            "AUTO_VALIDATED": "Passed checks",
            "HUMAN_APPROVED": "Approved",
            "PUBLISHED": "Live",
            "REJECTED": "Rejected",
            "RETIRED": "Retired",
        }.items()
    },
    **{
        f"assets.status.{key}": label
        for key, label in {
            "MISSING": "No model",
            "GENERATING": "Generating",
            "IN_REVIEW": "In review",
            "LIVE": "Live",
            "FAILED": "Failed",
        }.items()
    },
    **{
        f"assets.origin.{key}": label
        for key, label in {
            "AI_GENERATED": "AI",
            "ARTIST": "Artist",
            "PARTNER_CAD": "Brand CAD",
            "MANUAL_UPLOAD": "Upload",
        }.items()
    },
    **{
        f"assets.job.{key}": label
        for key, label in {
            "QUEUED": "Queued",
            "BG_REMOVAL": "Removing background",
            "GENERATING": "Making 3D",
            "SCALING": "Scaling",
            "VALIDATING": "Checking",
            "DONE": "Done",
            "FAILED": "Failed",
        }.items()
    },
    **{
        f"assets.purpose.{key}": label
        for key, label in {
            "BG_REMOVAL": "Background removal",
            "IMAGE_TO_3D": "Photo to 3D",
            "VTON": "Dress try-on",
        }.items()
    },
    "tryon.disclaimer.live": "A visual preview; the real product may look slightly different.",
    "tryon.disclaimer.viewer": "3D preview made from the product photos.",
}
