"""Makes the icons from SheetsData's mark, tools/sheetsdata-mark.svg, which is a copy of
the brand's own file: take a new copy, never draw or edit the mark here. Needs resvg-py and
Pillow; run it only to change them: python tools/icons.py"""

import io
from pathlib import Path

import resvg_py
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MARK = (Path(__file__).parent / "sheetsdata-mark.svg").read_text()
#: Each icon's size and the mark's in it. On the toolbar it leaves about a twelfth free on
#: every side, as KiCad's own icons do; in the Plugin and Content Manager a sixteenth.
SIZES = {24: 20, 48: 40, 64: 56}


def drawn(size: int) -> Image.Image:
    mark = SIZES[size]
    # Size the root rather than ask resvg to fit: it rounds a fractional viewBox before scaling.
    sized = MARK.replace("<svg ", f'<svg width="{mark}" height="{mark}" ', 1)
    picture = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=sized))))
    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    icon.alpha_composite(picture.convert("RGBA"), ((size - mark) // 2, (size - mark) // 2))
    return icon


if __name__ == "__main__":
    icons = ROOT / "plugins" / "icons"
    icons.mkdir(exist_ok=True)
    for size in (24, 48):
        # The mark brings its own background, so it is the same on a light toolbar and a dark.
        for theme in ("light", "dark"):
            drawn(size).save(icons / f"{theme}-{size}.png", optimize=True)
    drawn(64).save(ROOT / "resources" / "icon.png", optimize=True)
