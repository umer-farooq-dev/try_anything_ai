"""Product photos → T-shirt template texture atlas (STANDARD readiness level, ADR-038; prototype of P14 processing).

    python infra/scripts/blender/photo_texture.py <front.jpg> <back.jpg> <out.png> \
        --front cx,top,px_per_m [--back cx,top,px_per_m] [--fill-front x0,y0,x1,y1 ...] [--fill-back ...]

The front and back panels of the template are orthographic projections of the garment (tshirt.py). A straight-on
product photo is close to that projection, so each panel is a crop of the photo:
  * cx, top  = pixel of the collar's centre (front: front neckline; back: back neckline)
  * px_per_m = photo pixels per metre, measured from the shirt's width (chest width / 0.52 m)
The crop keeps one scale in x and y, so prints are not stretched. --fill boxes paint over things that are not the
shirt (arms, hands, background at the sides) with the shirt's own colour. Back designs are only ever taken from a
real back photo; with no back photo the back panel is plain shirt colour (we never invent a design).
Sleeves are not visible flat in worn photos, so they get the plain shirt colour.
"""

import argparse
import statistics

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 2048
HALF_WIDTH_M = 0.52 / 2 * 1.05   # torso_x in tshirt.py
LENGTH_M = 0.72 - 0.012          # collar to hem in tshirt.py


def shirt_colour(photo: Image.Image, box) -> tuple[int, int, int]:
    pixels = np.asarray(photo.crop(box)).reshape(-1, 3)
    return tuple(int(statistics.median(pixels[:, i])) for i in range(3))


def not_shirt(rgb: np.ndarray) -> np.ndarray:
    """Studio background (bright, grey) and skin (warm: red clearly above green). Prints keep their colour:
    a cream or white print is bright but not grey-neutral *and* bright at once, and not red-dominant like skin."""
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    bright, spread = (r + g + b) / 3, rgb.max(axis=-1).astype(int) - rgb.min(axis=-1)
    background = (bright > 185) & (spread < 18)
    skin = (r - g > 28) & (r > 110) & (r - b > 45)
    mask = Image.fromarray(((background | skin) * 255).astype("uint8")).filter(ImageFilter.MaxFilter(5))
    return np.asarray(mask) > 0


def panel(photo: Image.Image, cx: float, top: float, ppm: float, fills, colour) -> Image.Image:
    photo = photo.copy()
    draw = ImageDraw.Draw(photo)
    for box in fills:
        draw.rectangle(box, fill=colour)
    rgb = np.asarray(photo).copy()
    rgb[not_shirt(rgb)] = colour
    photo = Image.fromarray(rgb)
    left, right = cx - HALF_WIDTH_M * ppm, cx + HALF_WIDTH_M * ppm
    crop = photo.crop((round(left), round(top), round(right), round(top + LENGTH_M * ppm)))
    return crop.resize((SIZE // 2, SIZE * 3 // 4), Image.LANCZOS)


def boxes(values):
    return [tuple(int(v) for v in value.split(",")) for value in values or []]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("front")
    ap.add_argument("back")
    ap.add_argument("out")
    ap.add_argument("--front-geo", required=True)
    ap.add_argument("--back-geo")
    ap.add_argument("--sample", required=True, help="x0,y0,x1,y1 of plain shirt fabric in the front photo")
    ap.add_argument("--fill-front", nargs="*")
    ap.add_argument("--fill-back", nargs="*")
    a = ap.parse_args()
    front = Image.open(a.front).convert("RGB")
    colour = shirt_colour(front, boxes([a.sample])[0])
    atlas = Image.new("RGB", (SIZE, SIZE), colour)
    cx, top, ppm = (float(v) for v in a.front_geo.split(","))
    atlas.paste(panel(front, cx, top, ppm, boxes(a.fill_front), colour), (0, 0))
    if a.back_geo:
        back = Image.open(a.back).convert("RGB")
        cx, top, ppm = (float(v) for v in a.back_geo.split(","))
        atlas.paste(panel(back, cx, top, ppm, boxes(a.fill_back), colour), (SIZE // 2, 0))
    # soften the seam between panels a little; sleeves and margins stay the plain shirt colour
    atlas = atlas.filter(ImageFilter.SMOOTH_MORE)
    atlas.save(a.out)
    print("atlas", a.out, "shirt colour", colour)


if __name__ == "__main__":
    main()
