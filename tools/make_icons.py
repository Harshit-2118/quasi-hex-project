"""
tools/make_icons.py — generates the PWA/app icons for Quasi-Hex.

Draws the brand mark: a dark-slate rounded square with a cyan pointy-top
hexagon outline and a smaller amber hexagon inside (a "selected 5 m cell").

Usage:
  pip install pillow
  python tools/make_icons.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "static" / "icons"
SIZES = [512, 192, 180, 32]

BG = (15, 23, 42, 255)        # slate-900
HEX_STROKE = (56, 189, 248, 255)   # sky-400
HEX_FILL = (56, 189, 248, 40)      # sky-400, translucent
INNER_STROKE = (251, 191, 36, 255)  # amber-400
INNER_FILL = (251, 191, 36, 90)


def hexagon_points(cx, cy, r):
    """Pointy-top hexagon vertices (matches the grid orientation)."""
    import math
    return [
        (cx + r * math.cos(math.pi / 3 * i - math.pi / 6),
         cy + r * math.sin(math.pi / 3 * i - math.pi / 6))
        for i in range(6)
    ]


def draw_icon(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark background.
    radius = size // 5
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=BG)

    # Outer hexagon (the grid).
    big_r = size * 0.34
    pts = hexagon_points(size / 2, size / 2, big_r)
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.polygon(pts, fill=HEX_FILL)
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)
    draw.polygon(pts, outline=HEX_STROKE, width=max(2, size // 64))

    # Inner highlighted cell, offset like a neighbouring cell in the grid.
    import math
    inner_r = big_r * 0.42
    offset_x = big_r * 0.62 * math.cos(-math.pi / 6)
    offset_y = big_r * 0.62 * math.sin(-math.pi / 6)
    inner = hexagon_points(size / 2 + offset_x, size / 2 + offset_y, inner_r)
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.polygon(inner, fill=INNER_FILL)
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)
    draw.polygon(inner, outline=INNER_STROKE, width=max(2, size // 85))

    return img


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        img = draw_icon(size)
        out = OUTPUT_DIR / f"icon-{size}.png"
        img.save(out)
        print(f"wrote {out} ({size}x{size})")


if __name__ == "__main__":
    main()
