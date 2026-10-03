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
    "control.assets.all_checks_passed": "All automatic checks passed",
    "control.assets.some_checks_failed": "Some automatic checks failed",
    "control.assets.technical": "Technical details (checks, colours, position)",
    "control.assets.sprite_min_px": "2D try-on: smallest photo side (px)",
    "control.assets.auto_publish_sprites": "2D try-on goes live by itself when its checks pass",
    "control.assets.live_on": "Live try-on on",
    "control.assets.default_offset": "Start position mm (x y z)",
    "control.assets.default_rotation": "Start rotation ° (x y z)",
    "control.assets.check.transparency": "Background removed (clear share %)",
    "control.assets.check.resolution": "Photo large enough (px)",
    "control.assets.sprite": "2D try-on picture",
}
