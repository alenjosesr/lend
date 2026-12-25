"""The pieces of the main screen."""

from collections import deque

from rich.color import Color, blend_rgb
from rich.style import Style
from rich.text import Text
from textual.app import RenderResult
from textual.widget import Widget

from lend import __version__

_BARS = "▁▂▃▄▅▆▇█"


def both_ends(left: Text, right: Text, width: int) -> Text:
    """One line with something at each end. The left side is shortened if it doesn't fit."""
    left = left.copy()
    left.truncate(max(1, width - right.cell_len - 1), overflow="ellipsis")
    gap = max(1, width - left.cell_len - right.cell_len)
    return Text.assemble(left, " " * gap, right, no_wrap=True, overflow="crop")


class Part(Widget):
    def colour(self, name: str) -> str:
        return self.app.theme_variables[name]

    def ink(self, text: str, name: str, bold: bool = False) -> Text:
        return Text(text, Style(color=self.colour(name), bold=bold or None))


class Logo(Part):
    """The laptop that is an L, with a phone standing on it."""

    def render(self) -> RenderResult:
        def laptop(text: str) -> Text:
            return self.ink(text, "info")

        def phone(text: str) -> Text:
            return self.ink(text, "accent")

        name = Text.assemble(
            self.ink("   Lend", "ink", True), self.ink(f"  {__version__}", "muted")
        )
        about = self.ink("   Your Mac's connection, on your phone", "muted")
        return Text("\n", no_wrap=True).join(
            [
                Text.assemble(laptop(" ┃ "), phone("▗▄▖")),
                Text.assemble(laptop(" ┃ "), phone("▐█▌"), name),
                Text.assemble(laptop(" ┃ "), phone("▝▀▘"), about),
                laptop(" ┗━━━━━"),
            ]
        )


class Path(Part):
    """The line from the Mac to the phone. It moves only while traffic does."""

    FRAMES_PER_SECOND = 12

    def __init__(self) -> None:
        super().__init__(id="path")
        self.on = self.vpn = self.moving = False
        self.phone = "Your phone"
        self._step = 0

    def on_mount(self) -> None:
        self._timer = self.set_interval(1 / self.FRAMES_PER_SECOND, self._move, pause=True)

    def show(self, on: bool, vpn: bool, moving: bool, phone: str) -> None:
        self.on, self.vpn, self.phone = on, vpn, phone
        self.moving = moving and self.app.animation_level != "none"
        (self._timer.resume if self.moving else self._timer.pause)()
        self.refresh()

    def _move(self) -> None:
        self._step += 1
        self.refresh()

    def render(self) -> RenderResult:
        mac = self.ink("This Mac ", "ink", True)
        phone = self.ink(f" {self.phone}", "ink", True)
        phone.truncate(max(8, self.size.width // 3), overflow="ellipsis")
        room = self.size.width - mac.cell_len - phone.cell_len
        if room < 4:
            return Text.assemble(mac, phone, no_wrap=True)
        if not self.on:
            return Text.assemble(mac, self.ink("┄" * room, "muted"), phone, no_wrap=True)
        line = "━" * (room - 1) + "▶"
        label = " VPN "
        start = (room - len(label)) // 2
        if self.vpn and room > len(label) + 6:
            line = line[:start] + label + line[start + len(label) :]
        first = Color.parse(self.colour("info" if self.vpn else "accent")).get_truecolor()
        last = Color.parse(self.colour("accent")).get_truecolor()
        dot = self._step % (room - 1) if self.moving else -1
        drawn = Text(no_wrap=True)
        for at, letter in enumerate(line):
            if letter == "━" and at == dot:
                drawn.append("●", Style(color=self.colour("ink"), bold=True))
            else:
                blend = Color.from_triplet(blend_rgb(first, last, at / max(1, room - 1)))
                drawn.append(letter, Style(color=blend, bold=letter in "VPN" or None))
        return Text.assemble(mac, drawn, phone, no_wrap=True)


class Speed(Part):
    """The last minute of traffic, and the totals."""

    def __init__(self) -> None:
        super().__init__(id="speed")
        self.past: deque[float] = deque(maxlen=60)
        self.now = self.total = ""

    def show(self, speed: float | None, now: str, total: str) -> None:
        self.past.clear() if speed is None else self.past.append(speed)
        self.now, self.total = now, total
        self.refresh()

    def render(self) -> RenderResult:
        right = Text.assemble(
            self.ink("↓ ", "accent"), self.ink(self.now, "ink"),
            self.ink(f"  ·  {self.total} used", "muted"),
        )  # fmt: skip
        room = min(60, self.size.width - right.cell_len - 2)
        past, most = list(self.past)[-max(1, room) :], max([*self.past, 1])
        low = Color.parse(self.colour("info")).get_truecolor()
        high = Color.parse(self.colour("accent")).get_truecolor()
        graph = Text(no_wrap=True)
        for speed in past if room > 0 else []:
            part = speed / most
            bar = _BARS[round(part * (len(_BARS) - 1))]
            colour = Color.from_triplet(blend_rgb(low, high, part))
            graph.append(bar, Style(color=colour) if speed else Style(color=self.colour("rule")))
        return both_ends(graph, right, self.size.width)


class Recent(Part):
    """Sites the phones opened, newest first. Only ever in memory."""

    def __init__(self) -> None:
        super().__init__(id="recent")
        self.border_title = "Recent"
        self.sites: list[tuple[str, bool]] = []

    def show(self, sites: list[tuple[str, bool]]) -> None:
        if sites != self.sites:
            self.sites = sites
            self.refresh()

    def render(self) -> RenderResult:
        if not self.sites:
            return self.ink("Sites your phone opens appear here. They're never saved.", "muted")
        lines = [
            both_ends(
                self.ink(site, "foreground"),
                self.ink("VPN", "info", True) if vpn else self.ink("Wi-Fi", "muted"),
                self.size.width,
            )
            for site, vpn in self.sites[: max(1, self.size.height)]
        ]
        return Text("\n").join(lines)
