"""Original textures for the TryAnything Originals test T-shirt (P14-T02, ADR-038).

Run with any Python that has Pillow (e.g. backend/.venv/bin/python):
    python infra/scripts/blender/textures.py <out_dir>

UV atlas (matches tshirt.py):
    front panel  u 0.00–0.50, v 0.25–1.00   (orthographic front view, garment's right on the left)
    back panel   u 0.50–1.00, v 0.25–1.00   (orthographic back view)
    sleeves      u 0.00–1.00, v 0.00–0.25   (left sleeve u 0–0.5, right sleeve u 0.5–1)
Everything here is drawn from shapes: no fonts, photos or third-party artwork, so the files are ours.
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 2048
# Garment geometry in tshirt.py, needed to put the print on the chest: hem z=0, shoulder ≈ 0.68 m, collar 0.72 m.
TOP_Z = 0.72
CHEST_Z = 0.47


def uv_to_px(u: float, v: float) -> tuple[int, int]:
    return round(u * SIZE), round((1 - v) * SIZE)


def knit(base: tuple[int, int, int], strength: int, seed: int) -> Image.Image:
    """Base colour with a faint knit grain, so flat colour does not look plastic."""
    random.seed(seed)
    noise = Image.effect_noise((SIZE // 4, SIZE // 4), strength).resize((SIZE, SIZE), Image.BICUBIC)
    colour = Image.new("RGB", (SIZE, SIZE), base)
    grain = Image.merge("RGB", [noise.point(lambda p: p - 128 + c) for c in base])
    return Image.blend(colour, grain, 0.35)


def print_graphic(image: Image.Image) -> None:
    """Our own chest print: a ring, three bars and a block 'TA' monogram, centred on the front panel's chest."""
    draw = ImageDraw.Draw(image)
    cu, cv = 0.25, 0.25 + 0.75 * (CHEST_Z / TOP_Z)  # chest centre in UV
    cx, cy = uv_to_px(cu, cv)
    r = int(SIZE * 0.085)
    navy, coral, teal, sun = (24, 40, 82), (238, 96, 85), (28, 150, 140), (247, 190, 60)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=navy, width=int(r * 0.16))
    for i, colour in enumerate((coral, sun, teal)):  # three diagonal bars crossing the ring
        off = (i - 1) * int(r * 0.42)
        draw.polygon([(cx - r * 1.35 + off, cy + r * 0.55), (cx - r * 1.05 + off, cy + r * 0.55),
                      (cx + r * 0.35 + off, cy - r * 0.85), (cx + r * 0.05 + off, cy - r * 0.85)], fill=colour)
    # Block monogram "TA" below the ring (rectangles only).
    s = int(r * 0.22)
    tx, ty = cx - int(s * 3.2), cy + int(r * 1.35)
    draw.rectangle([tx, ty, tx + s * 3, ty + s * 0.7], fill=navy)            # T bar
    draw.rectangle([tx + s * 1.15, ty, tx + s * 1.85, ty + s * 3.4], fill=navy)  # T stem
    ax = tx + s * 3.6
    draw.polygon([(ax, ty + s * 3.4), (ax + s * 1.5, ty), (ax + s * 3, ty + s * 3.4),
                  (ax + s * 2.25, ty + s * 3.4), (ax + s * 1.5, ty + s * 1.3), (ax + s * 0.75, ty + s * 3.4)], fill=navy)
    draw.rectangle([ax + s * 0.9, ty + s * 2.2, ax + s * 2.1, ty + s * 2.8], fill=navy)  # A crossbar
    # Small checker tag on the left sleeve: shows whether sleeve UVs slide.
    for i in range(4):
        for j in range(2):
            if (i + j) % 2 == 0:
                x0, y0 = uv_to_px(0.20 + i * 0.025, 0.16 - j * 0.04)
                draw.rectangle([x0, y0, x0 + SIZE * 0.025, y0 + SIZE * 0.04], fill=navy)


def normal_map(seed: int) -> Image.Image:
    """Tangent-space normal map of a fine rib knit (vertical ribs + noise); flat blue = (128,128,255)."""
    random.seed(seed)
    ribs = Image.new("L", (SIZE, SIZE))
    draw = ImageDraw.Draw(ribs)
    for x in range(0, SIZE, 6):
        draw.line([(x, 0), (x, SIZE)], fill=255, width=2)
    height = Image.blend(ribs.filter(ImageFilter.GaussianBlur(1.2)),
                         Image.effect_noise((SIZE, SIZE), 40).filter(ImageFilter.GaussianBlur(0.8)), 0.4)
    px = height.load()
    out = Image.new("RGB", (SIZE, SIZE))
    po = out.load()
    k = 0.6
    for y in range(SIZE):
        for x in range(SIZE):
            dx = (px[(x + 1) % SIZE, y] - px[x - 1, y]) * k
            dy = (px[x, (y + 1) % SIZE] - px[x, y - 1]) * k
            po[x, y] = (int(max(0, min(255, 128 - dx))), int(max(0, min(255, 128 + dy))), 255)
    return out


def roughness_map(seed: int) -> Image.Image:
    """glTF metallicRoughness: G = roughness (cotton ≈ 0.85), B = metallic (0)."""
    noise = Image.effect_noise((SIZE // 4, SIZE // 4), 25).resize((SIZE, SIZE), Image.BICUBIC)
    g = noise.point(lambda p: int(max(0, min(255, 0.85 * 255 + (p - 128) * 0.25))))
    zero = Image.new("L", (SIZE, SIZE), 0)
    return Image.merge("RGB", (zero, g, zero))


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    knit((244, 244, 241), 30, 1).save(out / "tshirt_white_basecolor.png")
    knit((27, 27, 30), 18, 2).save(out / "tshirt_black_basecolor.png")
    printed = knit((244, 244, 241), 30, 3)
    print_graphic(printed)
    printed.save(out / "tshirt_print_basecolor.png")
    normal_map(4).save(out / "tshirt_normal.png")
    roughness_map(5).save(out / "tshirt_metallic_roughness.png")
    print("textures written to", out)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out"))
