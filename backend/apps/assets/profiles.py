"""Starting rules per category kind (seeded once into KindProfile, then edited only in the console).

Clothing is not here: dresses use photo try-on (Phase 8), not 3D assets.
Wearables start as LIVE_2D (the cut-out product photo, no GPU — founder 2026-10-03); switch a kind to LIVE_3D in
3D settings once a GPU server makes 3D models. An uploaded or published 3D model is shown in 3D either way.
"""

# kind → (try-on mode, scale dimension key or "", scale axis, default size mm or None, anchor, occluder, temples)
DEFAULT_PROFILES: dict[str, tuple] = {
    "GLASSES": ("LIVE_2D", "FRAME_WIDTH_MM", "X", None, "NOSE_BRIDGE", "HEAD_V1", True),
    "SUNGLASSES": ("LIVE_2D", "FRAME_WIDTH_MM", "X", None, "NOSE_BRIDGE", "HEAD_V1", True),
    "WATCH": ("LIVE_2D", "CASE_DIAMETER_MM", "X", None, "WRIST_CENTER", "HAND_V1", False),
    "BRACELET": ("LIVE_2D", "", "X", "65", "WRIST_CENTER", "HAND_V1", False),
    "RING": ("LIVE_2D", "", "X", "20", "FINGER", "HAND_V1", False),
    "EARRINGS": ("LIVE_2D", "EARRING_DROP_MM", "Y", "30", "EARLOBE_LEFT", "HEAD_V1", False),
    "NECKLACE": ("LIVE_2D", "", "X", "120", "NECK_BASE", "HEAD_V1", False),
    "BAG": ("VIEWER_360", "", "X", "300", "NONE", "NONE", False),
    "SHOES": ("VIEWER_360", "", "Z", "270", "NONE", "NONE", False),
    # Clothing uses the pose/body plugin; its garment mask and mesh are prepared automatically from product media.
    "CLOTHING": ("LIVE_2D", "", "X", None, "BODY_CENTER", "NONE", False),
}
