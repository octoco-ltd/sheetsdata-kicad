"""Draws the icons from SheetsData's mark (512 units wide). Needs Pillow; run it only to
change them: python tools/icons.py"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
GREEN = (16, 185, 129, 255)
WHITE = (255, 255, 255, 235)
PINS = [(152, 40, 32, 64), (240, 40, 32, 64), (328, 40, 32, 64), (152, 408, 32, 64),
        (240, 408, 32, 64), (328, 408, 32, 64), (40, 152, 64, 32), (40, 240, 64, 32),
        (40, 328, 64, 32), (408, 152, 64, 32), (408, 240, 64, 32), (408, 328, 64, 32)]
LINES = [(160, 216, 192, 28), (160, 272, 144, 28), (160, 328, 168, 28)]


def drawn(size: int, green=GREEN) -> Image.Image:
    scale = 8  # drawn large, then made small, for smooth edges
    image = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    unit = size * scale / 512

    def box(x, y, wide, high, radius, colour):
        draw.rounded_rectangle(
            [x * unit, y * unit, (x + wide) * unit, (y + high) * unit], radius * unit, colour
        )

    for pin in PINS:
        box(*pin, 6, green)
    box(88, 88, 336, 336, 40, green)
    draw.ellipse([v * unit for v in (128, 128, 168, 168)], (255, 255, 255, 150))
    for line in LINES:
        box(*line, 10, WHITE)
    return image.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    icons = ROOT / "plugins" / "icons"
    icons.mkdir(exist_ok=True)
    for size in (24, 48):
        drawn(size).save(icons / f"light-{size}.png")
        drawn(size, (52, 211, 153, 255)).save(icons / f"dark-{size}.png")
    drawn(64).save(ROOT / "resources" / "icon.png")
