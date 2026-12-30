KEYS = {
    # Live mirror (website; the app uses the same keys)
    "tryon.live.title": "Try on {product}",
    "tryon.live.intro": "See it on you in real time with your camera.",
    "tryon.live.privacy_device": "Your camera picture is processed only on this device.",
    "tryon.live.privacy_upload": "No photo or video is uploaded or stored.",
    "tryon.live.start": "Start camera",
    "tryon.live.see_plans": "See plans",
    "tryon.live.slow_device": "This device is not fully supported: the try-on may look less smooth.",
    "tryon.live.snapshot": "Save a picture",
    "tryon.live.flip": "Switch camera",
    "tryon.live.stop": "Stop",
    "tryon.live.report": "Doesn't look right?",
    "tryon.live.unsupported": "Live try-on is not available on this device or browser.",
    "tryon.live.back": "Back to the product",
    "tryon.live.view_product": "View product",
    "tryon.live.more": "Try more like this",
    "tryon.live.consent_needed": "Camera permission is needed for live try-on.",
    "tryon.live.limit_reached": "You have used all live try-ons for now.",
    "tryon.live.error": "Something went wrong. Please try again.",
    "tryon.live.permission_denied": "The camera was blocked. Allow it in your browser settings and try again.",
    "tryon.live.load_failed": "The try-on could not load on this device.",
    "tryon.live.report_thanks": "Thanks — we will check how it fits.",
    # Guidance (docs/08 §5)
    "guide.starting": "Starting the camera…",
    "guide.more_light": "Find more light",
    "guide.face_not_found": "Look at the camera",
    "guide.show_wrist": "Show your wrist or hand to the camera",
    "guide.come_closer": "Come a little closer",
    "guide.step_back": "Move back a little",
    "guide.center_face": "Center your face",
    # Enums
    **{
        f"tryon.status.{k}": v
        for k, v in {
            "STARTED": "Started",
            "RENDERED": "Showing",
            "COMPLETED": "Completed",
            "ABANDONED": "Left",
            "FAILED": "Failed",
        }.items()
    },  # fmt: skip
    **{
        f"tryon.failure.{k}": v
        for k, v in {
            "PERMISSION_DENIED": "Camera blocked",
            "NO_WEBGL": "No 3D support",
            "MODEL_LOAD_FAILED": "Could not load",
            "TRACKING_LOST": "Tracking lost",
            "UNSUPPORTED_DEVICE": "Unsupported device",
            "OTHER": "Other",
        }.items()
    },  # fmt: skip
    **{f"tryon.device.{k}": v for k, v in {"MOBILE": "Phone", "TABLET": "Tablet", "DESKTOP": "Computer"}.items()},
    **{
        f"tryon.alignment.{k}": v
        for k, v in {
            "TOO_BIG": "Too big",
            "TOO_SMALL": "Too small",
            "WRONG_PLACE": "In the wrong place",
            "SHAKY": "Shaky",
            "WRONG_COLOUR": "Wrong colour",
            "OTHER": "Something else",
        }.items()
    },  # fmt: skip
    **{
        f"tryon.check.{k}": v
        for k, v in {
            "yaw_60": "Stays on when the head turns ±60°",
            "hidden_behind_head": "Hidden behind the head or hand",
            "fps_24": "At least 24 frames per second",
            "startup_3s": "Shows within 3 seconds",
            "true_scale": "Real size looks right",
            "colour_switch": "Colour switch works",
        }.items()
    },  # fmt: skip
    **{
        f"tryon.anchor.{k}": v
        for k, v in {
            "NOSE_BRIDGE": "Nose bridge (glasses)",
            "EARLOBE_LEFT": "Left earlobe",
            "EARLOBE_RIGHT": "Right earlobe",
            "NECK_BASE": "Neck base (necklace)",
        }.items()
    },  # fmt: skip
    # Console
    "control.live.settings_intro": (
        "How live try-on tracks and fits products in the shopper's browser. Changes apply on the next try-on."
    ),
    "control.live.tracking": "Tracking",
    "control.live.stable_frames": "Frames before it counts as shown",
    "control.live.stable_frames_help": "A try-on uses the shopper's allowance only after this many steady frames.",
    "control.live.min_confidence": "Minimum tracking confidence",
    "control.live.fps_floor": "Lowest smooth FPS",
    "control.live.low_fps_seconds": "Seconds below it before lowering quality",
    "control.live.smoothing_min_cutoff": "Smoothing: steadiness",
    "control.live.smoothing_beta": "Smoothing: speed response",
    "control.live.smoothing_help": "Lower steadiness = less shake; higher speed response = less lag when moving.",
    "control.live.camera_fov_deg": "Camera field of view (degrees)",
    "control.live.abandon_minutes": "Close unfinished sessions after (minutes)",
    "control.live.guidance": "Guidance messages",
    "control.live.guidance_help": (
        'When the shopper sees "Come a little closer", "Move back", "Center your face" or "Find more light".'
    ),
    "control.live.guide_min_face_share": "Face narrower than (share of picture) → closer",
    "control.live.guide_max_face_share": "Face wider than (share of picture) → back",
    "control.live.guide_centre_tolerance": "Allowed off-centre (share of picture)",
    "control.live.guide_min_light": "Minimum light (0–1)",
    "control.live.fit": "Fit on the body",
    "control.live.fit_help": (
        "Positions in millimetres (x y z) on the standard face (the glasses value is the front of the frame); the"
        " face shape hides what is behind the face, the head and wrist sizes hide temples and straps behind them."
    ),
    "control.live.head_size_mm": "Head size mm (width height depth)",
    "control.live.head_centre_mm": "Head centre mm (x y z)",
    "control.live.wrist_size_mm": "Wrist size mm (width thickness)",
    "control.live.finger_width_mm": "Finger width mm",
    "control.live.face_inset_mm": "Face shape set back mm",
    "control.live.earring_hide_yaw_deg": "Hide the far earring beyond a head turn of (degrees)",
    "control.live.lens_opacity": "Lens tint (0 clear – 1 solid)",
    "control.live.lens_reflection": "Lens reflection strength",
    "control.live.models": "Tracking models",
    "control.live.models_help": "Leave empty to use the copies served by this site. Only https addresses.",
    "control.live.face_model_url": "Face model address",
    "control.live.hand_model_url": "Hand model address",
    "control.live.report_intro": "Start, show and finish rates of live try-on — no pictures are ever stored.",
    "control.live.days": "{days} days",
    "control.live.rates": "Rates by category",
    "control.live.started": "Started",
    "control.live.render_rate": "Shown",
    "control.live.complete_rate": "Completed",
    "control.live.failed": "Failed",
    "control.live.avg_fps": "Avg FPS",
    "control.live.avg_startup": "Avg start time",
    "control.live.no_sessions": "No live try-ons in this period.",
    "control.live.failures": "Why try-ons failed",
    "control.live.devices": "Devices",
    "control.live.alignment_reports": "Shopper fit reports",
    "control.live.alignment_help": (
        "Shoppers tapped \"Doesn't look right?\". Adjust the version's calibration, then mark it resolved."
    ),
    "control.live.when": "When",
    "control.live.product": "Product",
    "control.live.version": "Version",
    "control.live.device": "Device",
    "control.live.reason": "Reason",
    "control.live.resolve": "Resolved",
    "control.live.no_reports": "No open reports.",
    "control.live.device_qa": "Device QA",
    "control.live.device_qa_intro": "Test this live model on real phones and computers and sign each result.",
    "control.live.add_check": "Add a device result",
    "control.live.device_name": "Device and browser",
    "control.live.measured_fps": "Measured FPS",
    "control.live.notes": "Notes",
    "control.live.matrix": "Device matrix",
    "control.live.result": "Result",
    "control.live.checked_by": "Checked by",
    "control.live.passed": "Passed",
    "control.live.not_passed": "Not passed",
    "control.live.no_checks": "No device results yet.",
    # Photo try-on (Phase 8)
    "tryon.photo.title": "Try on {product} with a photo",
    "tryon.photo.intro": "Stand back so your whole body is in view. We take the photo for you when you are ready.",
    "tryon.photo.privacy_private": "Your photo is private: only you can see it and the result.",
    "tryon.photo.privacy_delete": "Your photo is deleted after {hours} hours and results after {days} days. "
    "You can delete them any time.",
    "tryon.photo.age": "I am 18 or older",
    "tryon.photo.external": "To make your preview, your photo and the product picture are sent to {company}, an "
    "outside AI service, only for this picture.",
    "tryon.photo.external_agree": "I agree that my photo is sent to {company} to make my preview",
    "tryon.photo.external_needed": "Please agree that your photo may be sent to {company}.",
    "tryon.photo.view.FRONT": "Front",
    "tryon.photo.view.BACK": "Back",
    "tryon.photo.test_mode": "Test mode (staff only): no AI service is called and nothing is charged. You get test "
    "pictures.",
    "tryon.photo.voice": "Voice guide",
    "tryon.photo.place_phone": "Stand your phone upright at waist height, then step back about two metres.",
    "tryon.photo.captured": "Got it!",
    "tryon.photo.reuse": "Keep my photo for {days} days so I can try more clothes without a new photo",
    "tryon.photo.start": "Start camera",
    "tryon.photo.age_needed": "Please confirm you are 18 or older.",
    "tryon.photo.consent_needed": "Photo permission is needed for this try-on.",
    "tryon.photo.your_photo": "Your photo",
    "tryon.photo.retake": "Retake",
    "tryon.photo.use": "Use this photo",
    "tryon.photo.uploading": "Uploading your photo…",
    "tryon.photo.checking": "Checking your photo…",
    "tryon.photo.working": "Making your preview…",
    "tryon.photo.style_preview": "Style preview",
    "tryon.photo.result_alt": "You wearing {product} (style preview)",
    "tryon.photo.disclaimer": "A style preview made by AI. Fit and colour may differ from the real product.",
    "tryon.photo.delete": "Delete my photo and results",
    "tryon.photo.deleted": "Your photo and results are deleted.",
    "tryon.photo.limit_reached": "You have used all photo try-ons for now.",
    "tryon.photo.busy": "Photo try-on is busy right now. Please try again in a minute.",
    "tryon.photo.unsupported": "Photo try-on is not available for this item yet.",
    "tryon.photo.pose": "We could not use this photo. Stand straight, facing the camera, arms a little away "
    "from your body.",
    "tryon.photo.error": "Something went wrong. Please try again.",
    "tryon.photo.reject.BAD_TYPE": "That file is not a photo we can use.",
    "tryon.photo.reject.TOO_LARGE": "The photo is too large.",
    "tryon.photo.reject.TOO_SMALL": "The photo is too small. Please retake it.",
    "tryon.photo.reject.MALWARE": "This file cannot be used.",
    "tryon.photo.reject.NO_PERSON": "We could not see a person. Step back so your whole body is in view.",
    "tryon.photo.reject.MULTIPLE_PEOPLE": "Only one person should be in the photo.",
    "tryon.photo.reject.POLICY": "This photo cannot be used.",
    "guide.full_body": "Step back so your whole body is in view",
    "guide.upper_body": "Show yourself from your head down to your hips",
    "tryon.photo.intro_upper": (
        "Stand so you are seen from your head down to your hips. We take the photo for you when you are ready."
    ),
    "guide.arms_apart": "Move your arms a little away from your body",
    "guide.stand_straight": "Stand straight",
    "guide.hold_still": "Hold still…",
    "guide.one_person": "Only one person in front of the camera, please",
    # P13-T01 live dress try-on prototype (ADR-032)
    "tryon.dress.intro": "Step back so your upper body is in view: the item follows you live in the camera.",
    "tryon.dress.prototype": "Prototype: visible to staff only",
    "tryon.dress.show_body": "Show your shoulders and hips to the camera",
    "tryon.dress.no_layer": "This picture could not be prepared for live try-on.",
    "tryon.dress.fit": "Fit",
    "tryon.dress.fit.width": "Width",
    "tryon.dress.fit.length": "Length",
    "tryon.dress.fit.neck": "Neckline height",
    "tryon.dress.fit.opacity": "Opacity",
    "tryon.dress.fit.tolerance": "Background removal",
}
