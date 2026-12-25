"""Draws the README's icons: Lucide's line icons on the same dark tile as Lend's logo.

    npm pack lucide-static && tar xzf lucide-static-*.tgz
    uv run scripts/icons.py package/icons

The tile makes one file work on light and dark pages. Lucide's licence is in docs/images/icons.
"""

import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs/images/icons"
LIME, TEAL = "#b6ff4a", "#5fe0d2"
ICONS = {
    # Headings
    "rocket": LIME, "sparkles": LIME, "route": LIME, "keyboard": LIME, "lock": LIME,
    "construction": LIME, "undo-2": LIME, "hammer": LIME, "scale": LIME,
    # What you get
    "shield-check": TEAL, "activity": TEAL, "smartphone": TEAL, "eye-off": TEAL,
    "timer": TEAL, "eraser": TEAL,
}  # fmt: skip


def tile(drawing: str, colour: str) -> str:
    inside = re.search(r"<svg.*?>(.*)</svg>", drawing, re.S)[1]
    lines = " ".join(inside.split())
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="40" height="40">'
        '<rect x=".75" y=".75" width="38.5" height="38.5" rx="10" fill="#0d110f" '
        'stroke="#3a473f" stroke-width="1.5"/>'
        f'<g transform="translate(9 9) scale(.9167)" fill="none" stroke="{colour}" '
        f'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">{lines}</g></svg>\n'
    )


if __name__ == "__main__":
    source = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    for name, colour in ICONS.items():
        drawing = (source / f"{name}.svg").read_text()
        (OUT / f"{name}.svg").write_text(tile(drawing, colour))
    (OUT / "LICENSE-lucide.txt").write_text((source.parent / "LICENSE").read_text())
