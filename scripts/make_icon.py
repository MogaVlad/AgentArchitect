"""Draw the AgentArchitect icon (assets/agentarchitect.ico) from the logo's geometry.

The logo is defined on a 32 x 32 grid, the same as web/public/favicon.svg:
a rounded sheet, a square plan outline, an inner wall, and a short heavier
stroke (the drafted accent). It's drawn large and scaled down so every size
stays crisp. Run from the project root:
    py -3.13 scripts/make_icon.py
"""
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "agentarchitect.ico")

SHEET = "#112538"   # --page in the blueprint theme
INK = "#E6EDF4"     # --ink
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def draw(px: int) -> Image.Image:
    s = px / 32  # logo units -> pixels
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, px - 1, px - 1], radius=round(6 * s), fill=SHEET)

    def box(x0, y0, x1, y1):  # a filled rectangle in logo units
        d.rectangle([x0 * s, y0 * s, x1 * s - 1, y1 * s - 1], fill=INK)

    # SVG strokes are centred on the path, so a 2-unit stroke on x = 7 covers 6..8.
    d.rectangle([6 * s, 6 * s, 26 * s - 1, 26 * s - 1], outline=INK, width=round(2 * s))  # plan outline
    box(15, 7, 17, 16)        # inner wall, down
    box(15, 14, 25, 16)       # inner wall, across
    box(7, 17.3, 12, 20.7)    # drafted accent (3.4 wide)
    return img


def main() -> None:
    big = draw(1024)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    frames = [big.resize((n, n), Image.LANCZOS) for n in SIZES]
    frames[-1].save(OUT, format="ICO", sizes=[(n, n) for n in SIZES], append_images=frames[:-1])
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "assets", "agentarchitect.png"))
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
