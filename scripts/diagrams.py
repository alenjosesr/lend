"""Draws the diagrams in Lend's own colours.

    uv run scripts/diagrams.py

Writes docs/images/diagram-<name>-dark.svg and -light.svg for the README, and
site/src/diagrams/<name>.svg, whose colours follow the reader's theme on the site.
"""

from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = "bg surface rule ink text muted accent on-accent info warn bad".split()
DARK = "#0a0c0b #0d110f #26302a #f2f5ec #d7dccf #8f9b90 #b6ff4a #0a0c0b #5fe0d2 #ffb547 #ff7a6b"
LIGHT = "#f4f5f0 #ffffff #c8cec4 #0f1210 #1d231f #4c564e #2f6b00 #ffffff #00676b #8a5a00 #b3261e"
THEMES = {
    "dark": dict(zip(NAMES, DARK.split(), strict=True)),
    "light": dict(zip(NAMES, LIGHT.split(), strict=True)),
    "site": {name: f"var(--mg-{name})" for name in NAMES},
}
SANS = "Inter,system-ui,-apple-system,'Segoe UI',sans-serif"
MONO = "'JetBrains Mono',ui-monospace,Menlo,monospace"


class Drawing:
    def __init__(self, theme: str, height: int, title: str) -> None:
        self.colours, self.height, self.title = THEMES[theme], height, title
        self.parts: list[str] = []

    def text(self, x, y, words, colour="text", size=15, weight=400, at="start", mono=False):
        self.parts.append(
            f'<text x="{x}" y="{y}" fill="{self.colours[colour]}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{at}" font-family="{MONO if mono else SANS}">'
            f"{escape(words)}</text>"
        )

    def box(self, x, y, width, height, edge="rule", fill="surface"):
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="14" '
            f'fill="{self.colours[fill]}" stroke="{self.colours[edge]}" stroke-width="1.5"/>'
        )

    def arrow(self, points, colour="accent", dashed=False):
        """A line through the points, ending in an arrowhead that points right or left."""
        (x, y), before = points[-1], points[-2]
        back = -9 if x > before[0] else 9
        line = " ".join(f"{a},{b}" for a, b in [*points[:-1], (x + back, y)])
        paint = self.colours[colour]
        dash = ' stroke-dasharray="5 6"' if dashed else ""
        self.parts.append(
            f'<polyline points="{line}" fill="none" stroke="{paint}" stroke-width="3" '
            f'stroke-linejoin="round"{dash}/>'
            f'<path d="M{x} {y} l{back * 1.4} -6 v12 z" fill="{paint}"/>'
        )

    def phone(self, x, y):
        c = self.colours
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="34" height="62" rx="8" fill="{c["accent"]}"/>'
            f'<path d="M{x + 12} {y + 9} h10" stroke="{c["on-accent"]}" stroke-width="3" '
            f'stroke-linecap="round"/>'
        )

    def laptop(self, x, y):
        c = self.colours["info"]
        self.parts.append(
            f'<rect x="{x + 8}" y="{y}" width="64" height="42" rx="6" fill="none" stroke="{c}" '
            f'stroke-width="5"/><path d="M{x} {y + 54} h80" stroke="{c}" stroke-width="7" '
            f'stroke-linecap="round"/>'
        )

    def number(self, x, y, value):
        c = self.colours
        self.parts.append(f'<circle cx="{x}" cy="{y}" r="14" fill="{c["accent"]}"/>')
        self.text(x, y + 5, str(value), "on-accent", 14, 700, "middle")

    def svg(self) -> str:
        c = self.colours
        return (
            f'<svg class="mg-diagram" xmlns="http://www.w3.org/2000/svg" role="img" '
            f'viewBox="0 0 880 {self.height}"><title>{escape(self.title)}</title>'
            f'<rect x="1" y="1" width="878" height="{self.height - 2}" rx="18" fill="{c["bg"]}" '
            f'stroke="{c["rule"]}"/>{"".join(self.parts)}</svg>\n'
        )


def path(theme: str) -> Drawing:
    d = Drawing(
        theme, 330,
        "Your phone sends its web traffic over your own Wi-Fi to Lend on your Mac. From there, "
        "work sites go through the VPN and every other site goes over the Mac's normal "
        "connection. By itself, the phone can't reach the work sites.",
    )  # fmt: skip
    d.box(30, 92, 170, 150)
    d.phone(98, 112)
    d.text(115, 204, "Your phone", "ink", 16, 700, "middle")
    d.text(115, 225, "no VPN app needed", "muted", 13, at="middle")
    d.box(330, 92, 200, 150, "accent")
    d.laptop(390, 116)
    d.text(430, 204, "Your Mac", "ink", 16, 700, "middle")
    d.text(430, 225, "running Lend", "muted", 13, at="middle")
    d.arrow([(200, 167), (330, 167)])
    d.text(265, 152, "your Wi-Fi", "muted", 13, at="middle")
    d.box(690, 40, 160, 90, "info")
    d.text(770, 80, "Work sites", "ink", 16, 700, "middle")
    d.text(770, 103, "wiki, git, builds", "muted", 13, at="middle")
    d.box(690, 204, 160, 90)
    d.text(770, 244, "Other sites", "ink", 16, 700, "middle")
    d.text(770, 267, "everything else", "muted", 13, at="middle")
    d.arrow([(530, 140), (570, 140), (570, 85), (690, 85)], "info")
    d.text(630, 72, "VPN", "info", 14, 700, "middle", True)
    d.arrow([(530, 194), (570, 194), (570, 249), (690, 249)])
    d.text(630, 236, "internet", "accent", 14, 700, "middle", True)
    return d


def approval(theme: str) -> Drawing:
    d = Drawing(
        theme, 250,
        "Connecting a phone in four steps. 1, scan: the camera opens a link that works once. "
        "2, compare: the Mac and the phone show the same two words. 3, allow: you press y on the "
        "Mac. 4, set: you paste one address into the phone's Wi-Fi settings.",
    )  # fmt: skip
    steps = [
        ("Scan", ["The code opens a", "link that works once."], None),
        ("Compare", ["Both screens show", "the same two words."], "amber-river"),
        ("Allow", ["You press y on the", "Mac. Enter blocks."], "y"),
        ("Set", ["Paste one address in", "the Wi-Fi settings."], "Automatic"),
    ]
    for at, (name, lines, extra) in enumerate(steps):
        x = 30 + at * 211
        d.box(x, 40, 187, 170, "accent" if name == "Allow" else "rule")
        d.number(x + 28, 70, at + 1)
        d.text(x + 52, 76, name, "ink", 17, 700)
        for row, line in enumerate(lines):
            d.text(x + 18, 114 + row * 21, line, "text", 14)
        if extra:
            d.text(x + 18, 180, extra, "warn" if at == 1 else "accent", 15, 700, mono=True)
        else:
            d.text(x + 18, 180, "5 minutes", "muted", 14, mono=True)
        if at:
            d.arrow([(x - 24, 125), (x - 1, 125)], "info")
    return d


if __name__ == "__main__":
    for name, draw in {"path": path, "approval": approval}.items():
        for theme in ("dark", "light"):
            place = ROOT / "docs/images" / f"diagram-{name}-{theme}.svg"
            place.write_text(draw(theme).svg())
        place = ROOT / "site/src/diagrams" / f"{name}.svg"
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(draw("site").svg())
