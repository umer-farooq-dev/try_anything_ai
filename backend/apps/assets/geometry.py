"""Mesh work for the asset factory (P6-T05–T08), CPU only (trimesh + numpy + Pillow).

Axes convention (ADR-013): metres, +Y up, the wearable's front faces +Z and temples/straps run toward −Z;
the origin is the bounding-box centre (the live renderer applies `calibration.offset_m` from the anchor).
An asset is a list of parts (the generated mesh keeps its own texture; template parts carry vertex colours),
exported together as one GLB scene.
"""

import io
import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import trimesh
from PIL import Image, ImageDraw

AXES = {"X": 0, "Y": 1, "Z": 2}
Parts = list[trimesh.Trimesh]


class GeometryError(Exception):
    pass


def load(glb: bytes) -> Parts:
    try:
        scene: Any = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene", process=True)
    except Exception as error:  # noqa: BLE001 - any parser failure means "does not open"
        raise GeometryError(f"cannot open: {error}") from error
    parts = [geometry for geometry in scene.dump() if isinstance(geometry, trimesh.Trimesh) and len(geometry.faces)]
    if not parts:
        raise GeometryError("no triangles")
    _keep_glass(glb, parts)
    return parts


GLASS_ALPHA = 128  # marks a see-through (lens) material in our GLBs; the live engine turns it into the lens tint


def _keep_glass(glb: bytes, parts: Parts) -> None:
    """trimesh drops KHR_materials_transmission (glass). Lenses would export as solid black and nose pads as white
    plastic, so glass-like materials are kept as alpha-blended ones (half alpha) under the same name."""
    try:
        length = int.from_bytes(glb[12:16], "little")
        materials = json.loads(glb[20 : 20 + length]).get("materials", [])
    except (ValueError, UnicodeDecodeError):
        return
    glass = {m.get("name") for m in materials if m.get("extensions", {}).get("KHR_materials_transmission")}
    for part in parts:
        material = getattr(part.visual, "material", None)
        if material is not None and getattr(material, "name", None) in glass:
            base = getattr(material, "baseColorFactor", None)
            colour = np.array([255, 255, 255, 255] if base is None else base, dtype=np.uint8)
            colour[3] = GLASS_ALPHA
            material.baseColorFactor = colour
            material.alphaMode = "BLEND"


def merged(parts: Parts) -> trimesh.Trimesh:
    """Geometry only (no visuals): what measurements and checks look at."""
    vertices, faces, offset = [], [], 0
    for part in parts:
        vertices.append(part.vertices)
        faces.append(part.faces + offset)
        offset += len(part.vertices)
    return trimesh.Trimesh(vertices=np.vstack(vertices), faces=np.vstack(faces), process=False)


def export(parts: Parts) -> bytes:
    # Normals are kept: without them viewers shade every triangle flat (faceted frames, blocky lens glare).
    return trimesh.Scene(parts).export(file_type="glb", include_normals=True)


def triangles(parts: Parts) -> int:
    return sum(len(part.faces) for part in parts)


def extents_mm(parts: Parts) -> dict:
    x, y, z = (merged(parts).extents * 1000).round(1).tolist()
    return {"width": x, "height": y, "depth": z}


def centre(parts: Parts) -> Parts:
    shift = -merged(parts).bounds.mean(axis=0)
    for part in parts:
        part.apply_translation(shift)
    return parts


def face_front(parts: Parts) -> float:
    """Turns a glasses model about +Y so its front faces +Z (the axes convention). AI generators return models
    facing any horizontal direction; then the size is measured on the wrong axis and temples point sideways.
    The front is the end where the lens rims pile up: the horizontal axis whose two ends hold the most unequal
    share of vertices. Returns the angle applied (degrees). ponytail: assumes +Y up (glTF); an upside-down model
    still needs the per-asset rotation in the console."""
    whole = merged(parts)
    (low, high), vertices = whole.bounds, whole.vertices

    def ends(axis: int) -> tuple[float, float]:
        band = (high[axis] - low[axis]) * 0.15
        return float((vertices[:, axis] < low[axis] + band).mean()), float(
            (vertices[:, axis] > high[axis] - band).mean()
        )

    (x_lo, x_hi), (z_lo, z_hi) = ends(0), ends(2)
    if abs(x_hi - x_lo) > abs(z_hi - z_lo):
        angle = -90.0 if x_hi > x_lo else 90.0  # +X front → +Z needs −90° about Y
    else:
        angle = 0.0 if z_hi >= z_lo else 180.0
    if angle:
        turn = trimesh.transformations.rotation_matrix(np.radians(angle), [0, 1, 0])
        for part in parts:
            part.apply_transform(turn)
    return angle


def scale_to(parts: Parts, *, axis: str, size_mm: float) -> float:
    """Uniform scale so the extent along `axis` equals size_mm; returns the factor applied."""
    extent = float(merged(parts).extents[AXES[axis]])
    if extent <= 0:
        raise GeometryError("flat along the scale axis")
    factor = (size_mm / 1000.0) / extent
    for part in parts:
        part.apply_scale(factor)
    return factor


def remove_debris(parts: Parts, *, min_share_pct: float) -> Parts:
    """Drop disconnected pieces smaller than min_share_pct of the total surface (generator noise)."""
    pieces = [(part, piece) for part in parts for piece in part.split(only_watertight=False, repair=False)]
    total = sum(piece.area for _, piece in pieces) or 1.0
    small = {id(piece) for _, piece in pieces if piece.area / total * 100 < min_share_pct}
    if not small:
        return parts
    result = []
    for part in parts:
        kept = [piece for owner, piece in pieces if owner is part and id(piece) not in small]
        if kept:
            result.append(kept[0] if len(kept) == 1 else trimesh.util.concatenate(kept))
    return result or parts


def debris_share(parts: Parts) -> float:
    """Largest share (%) of the surface held by a piece that is not one of the main pieces (≥ 5%)."""
    pieces = [piece for part in parts for piece in part.split(only_watertight=False, repair=False)]
    total = sum(piece.area for piece in pieces) or 1.0
    shares = [piece.area / total * 100 for piece in pieces]
    return max([share for share in shares if share < 5.0], default=0.0)


def vertex_colours(part: trimesh.Trimesh) -> np.ndarray:
    """RGBA per vertex: from vertex colours, or the texture/material converted to colours; grey otherwise."""
    visual: Any = part.visual
    try:
        colours = np.asarray(visual.to_color().vertex_colors if hasattr(visual, "to_color") else visual.vertex_colors,
                             dtype=float)  # fmt: skip
        if colours.ndim != 2 or len(colours) != len(part.vertices):  # a texture that no longer maps 1:1 (decimated)
            return np.tile(colours.reshape(-1, colours.shape[-1]).mean(axis=0), (len(part.vertices), 1))
        return colours
    except Exception:  # noqa: BLE001 - odd visuals: neutral dark grey
        return np.tile([40.0, 40.0, 40.0, 255.0], (len(part.vertices), 1))


def _colour_of(part: trimesh.Trimesh) -> np.ndarray:
    return np.median(vertex_colours(part), axis=0).astype(np.uint8)


def glasses_with_template_temples(parts: Parts, *, temple_mm: float) -> Parts:
    """P6-T06: keep the generated front, replace generated temples with straight template temples of TEMPLE_MM,
    hinged at the outer top corners of the front."""
    whole = merged(parts)
    width, z_max = float(whole.extents[0]), float(whole.bounds[1][2])
    front_depth = max(width * 0.12, float(whole.extents[2]) * 0.15)
    fronts = []
    cut = z_max - front_depth
    for part in parts:
        keep = part.vertices[part.faces][:, :, 2].mean(axis=1) >= cut  # faces in front of the cut
        if keep.any():
            front = part.copy()
            front.update_faces(keep)
            front.remove_unreferenced_vertices()
            fronts.append(front)
    if not fronts:
        raise GeometryError("no front part")
    (x_min, y_min, _), (x_max, y_max, z_top) = merged(fronts).bounds
    thickness = max(width * 0.025, 0.002)
    length = temple_mm / 1000.0
    hinge_y = y_min + (y_max - y_min) * 0.75
    colour = _colour_of(fronts[0])
    temples = []
    for x in (x_min + thickness / 2, x_max - thickness / 2):
        temple = trimesh.creation.box(extents=[thickness, thickness, length])
        temple.apply_translation([x, hinge_y, z_top - front_depth - length / 2])
        temple.visual.vertex_colors = np.tile(colour, (len(temple.vertices), 1))
        temples.append(temple)
    return [*fronts, *temples]


def decimate(parts: Parts, max_faces: int) -> Parts:
    total = triangles(parts)
    if total <= max_faces:
        return [part.copy() for part in parts]
    ratio = max_faces / total
    result = []
    for part in parts:
        target = max(int(len(part.faces) * ratio), 4)
        simplified = part.simplify_quadric_decimation(face_count=target) if len(part.faces) > target else part
        result.append(simplified if len(simplified.faces) else part.copy())
    return result


def limit_textures(parts: Parts, max_px: int) -> Parts:
    for part in parts:
        material = getattr(part.visual, "material", None)
        for attr in ("image", "baseColorTexture"):
            image = getattr(material, attr, None) if material is not None else None
            if isinstance(image, Image.Image) and max(image.size) > max_px:
                image = image.copy()
                image.thumbnail((max_px, max_px))
                setattr(material, attr, image)
    return parts


def has_appearance(parts: Parts) -> bool:
    """Textures, a material colour or vertex/face colours on every part."""

    def coloured(part) -> bool:
        material = getattr(part.visual, "material", None)
        if material is not None:
            return True
        return getattr(part.visual, "kind", None) in ("face", "vertex")

    return all(coloured(part) for part in parts)


def open_edge_ratio(parts: Parts) -> float:
    """Share of edges used by only one face (0 = closed): the "watertight-ish" check."""
    mesh = merged(parts)
    mesh.merge_vertices()
    boundary = trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1)
    return len(boundary) / max(len(mesh.edges_unique), 1)


def normals_ok(parts: Parts) -> bool:
    return all(np.isfinite(part.face_normals).all() for part in parts)


@dataclass
class Report:
    checks: list[dict] = field(default_factory=list)

    def add(self, name: str, passed: bool, value=None, limit=None) -> None:
        self.checks.append({"name": name, "passed": bool(passed), "value": value, "limit": limit})

    @property
    def passed(self) -> bool:
        return all(check["passed"] for check in self.checks)

    def as_dict(self) -> dict:
        return {"passed": self.passed, "checks": self.checks}


def thumbnail(parts: Parts, view: str, size: int = 512) -> bytes:
    """Headless flat-shaded orthographic render (painter's algorithm), PNG with a transparent background."""
    u, v, depth, flip = {"front": (0, 1, 2, 1), "side": (2, 1, 0, 1), "top": (0, 2, 1, -1)}[view]
    vertices = np.vstack([part.vertices for part in parts])
    span = max(float(np.ptp(vertices[:, u])), float(np.ptp(vertices[:, v])), 1e-9)
    scale, mid = (size * 0.85) / span, vertices[:, [u, v]].mean(axis=0)
    light = np.zeros(3)
    light[depth] = 1.0
    polygons = []
    for part in parts:
        points = np.stack([(part.vertices[:, u] - mid[0]) * scale + size / 2,
                           size / 2 - flip * (part.vertices[:, v] - mid[1]) * scale], axis=1)  # fmt: skip
        colours = vertex_colours(part)[part.faces].mean(axis=1)[:, :3]
        shade = 0.35 + 0.65 * np.abs(part.face_normals @ light)
        depths = part.vertices[part.faces][:, :, depth].mean(axis=1)
        for index, face in enumerate(part.faces):
            rgb = tuple(int(c) for c in np.clip(colours[index] * shade[index], 0, 255))
            polygons.append((depths[index], [tuple(p) for p in points[face]], rgb))
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for _, polygon, rgb in sorted(polygons, key=lambda item: item[0]):
        draw.polygon(polygon, fill=(*rgb, 255))
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


# --- 2D try-on sprites (P9): the product photo with its background removed


@dataclass
class Cutout:
    png: bytes
    width: int
    height: int
    clear_share: float  # % of the trimmed picture that is see-through


def cutout(png: bytes, *, max_px: int) -> Cutout:
    """Trim a background-removed photo to the product itself and cap its size; keeps the alpha channel."""
    try:
        image = Image.open(io.BytesIO(png)).convert("RGBA")
    except Exception as error:  # noqa: BLE001 - any decoder failure means "does not open"
        raise GeometryError(f"cannot open: {error}") from error
    solid = image.getchannel("A").point(lambda a: 255 if a > 8 else 0)
    box = solid.getbbox()
    if box is None:
        raise GeometryError("nothing left after background removal")
    image = image.crop(box)
    image.thumbnail((max_px, max_px))
    alpha = np.asarray(image.getchannel("A"))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return Cutout(out.getvalue(), image.width, image.height, round(float((alpha <= 8).mean() * 100), 1))
