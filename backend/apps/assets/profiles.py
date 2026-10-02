"""Starting rules per category kind (seeded once into KindProfile, then edited only in the console).

Clothing is not here: dresses use photo try-on (Phase 8), not 3D assets.
"""

# kind → (try-on mode, scale dimension key or "", scale axis, default size mm or None, anchor, occluder, temples)
DEFAULT_PROFILES: dict[str, tuple] = {
    "GLASSES": ("LIVE_3D", "FRAME_WIDTH_MM", "X", None, "NOSE_BRIDGE", "HEAD_V1", True),
    "SUNGLASSES": ("LIVE_3D", "FRAME_WIDTH_MM", "X", None, "NOSE_BRIDGE", "HEAD_V1", True),
    "WATCH": ("LIVE_3D", "CASE_DIAMETER_MM", "X", None, "WRIST_CENTER", "HAND_V1", False),
    "BRACELET": ("LIVE_3D", "", "X", "65", "WRIST_CENTER", "HAND_V1", False),
    "RING": ("LIVE_3D", "", "X", "20", "FINGER", "HAND_V1", False),
    "EARRINGS": ("LIVE_3D", "EARRING_DROP_MM", "Y", "30", "EARLOBE_LEFT", "HEAD_V1", False),
    "NECKLACE": ("LIVE_3D", "", "X", "120", "NECK_BASE", "HEAD_V1", False),
    "BAG": ("VIEWER_360", "", "X", "300", "NONE", "NONE", False),
    "SHOES": ("VIEWER_360", "", "Z", "270", "NONE", "NONE", False),
}
