"""The questions and pages that open over the main screen."""

import time

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, OptionList, Static
from textual.widgets.option_list import Option

from lend import qr

TIMES = {30: "30 minutes", 120: "2 hours", 480: "8 hours", None: "Until I turn it off"}
_NEW_CODE_SECONDS = 240  # A link works for 300.


class ConfirmScreen(ModalScreen[bool | None]):
    """A yes or no question. "No" is always the one that Enter picks first."""

    AUTO_FOCUS = "#no"
    BINDINGS = [
        Binding("y", "answer(True)", "Yes"),
        Binding("n,escape", "answer(False)", "No"),
        Binding("left,right,up,down", "other", show=False),
    ]

    def __init__(self, title: str, question: str | Text, yes: str, no: str = "Cancel") -> None:
        super().__init__()
        self._title, self._question, self._yes, self._no = title, question, yes, no

    def compose(self) -> ComposeResult:
        with Vertical(classes="box") as box:
            box.border_title = self._title
            yield from self.first()
            with VerticalScroll(can_focus=False):
                yield Static(self._question, markup=False)
            with Horizontal():
                yield Button(f"{self._yes} (y)", id="yes")
                yield Button(f"{self._no} (n)", id="no")

    def on_mount(self) -> None:
        # AUTO_FOCUS does nothing while another window is active.
        for button in self.query("#no"):  # None, if Lend is closing right now.
            button.focus()

    def first(self) -> ComposeResult:
        """What must be seen even when the rest doesn't fit."""
        yield from ()

    def may_say_yes(self) -> bool:
        return True

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        self.action_answer(event.button.id == "yes")

    def action_answer(self, yes: bool) -> None:
        if not yes or self.may_say_yes():
            self.dismiss(yes)

    def action_other(self) -> None:
        self.focus_next()


class AskScreen(ConfirmScreen):
    """A phone wants to connect."""

    settle_seconds = 0.7

    def __init__(self, asked: dict, words_style: str) -> None:
        self.asked = asked
        self._words = Static(Text(f"  {asked['words']}  ", words_style), id="words")
        self._settled_at = time.monotonic() + self.settle_seconds
        question = Text.assemble(
            f"An {asked['kind']}" if asked["kind"][0] in "iA" else "A phone",
            " on this Wi-Fi wants to use this Mac's connection.\n\n"
            "Does the phone show the two words above? If not, choose Block.",
        )
        super().__init__("A phone wants to connect", question, "Allow", "Block")

    def first(self) -> ComposeResult:
        yield self._words

    def may_say_yes(self) -> bool:
        """Not to words that can't be seen, or with a key that was pressed for something else."""
        now, before = time.monotonic(), self._settled_at
        if now < before:
            self._settled_at = now + self.settle_seconds  # A held key keeps on being pressed.
            return False
        return bool(self._words.size) and self.region.contains_region(self._words.region)


class TimeScreen(ModalScreen[dict | None]):
    """How long to share for."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="box") as box:
            box.border_title = "Turn off after"
            yield OptionList(*(Option(label) for label in TIMES.values()))
            yield Static("↑↓ choose   enter confirm   esc cancel", classes="hint")

    def on_mount(self) -> None:
        for times in self.query(OptionList):  # None, if Lend is closing right now.
            times.highlighted = 1

    @on(OptionList.OptionSelected)
    def _chosen(self, event: OptionList.OptionSelected) -> None:
        self.dismiss({"minutes": list(TIMES)[event.option_index]})


class PairScreen(ModalScreen[None]):
    """The code a phone scans."""

    BINDINGS = [Binding("escape,q,a", "dismiss(None)", "Close")]

    def __init__(self, link: dict) -> None:
        super().__init__()
        self.warning = ""
        self._use(link)

    def _use(self, link: dict) -> None:
        self.link, self.code = link, qr.squares(link["url"])
        self._renew_at = time.monotonic() + _NEW_CODE_SECONDS

    @property
    def is_old(self) -> bool:
        return time.monotonic() >= self._renew_at

    def compose(self) -> ComposeResult:
        with Horizontal(id="pair"):
            yield Static(id="code", markup=False)
            with VerticalScroll(can_focus=False):
                yield Static(id="steps", markup=False)

    def on_mount(self) -> None:
        self._draw()

    def on_resize(self) -> None:
        self._draw()

    def renew(self, link: dict) -> None:
        self._use(link)
        self._draw()

    def warn(self, warning: str) -> None:
        if warning != self.warning:
            self.warning = warning
            self._draw()

    def _draw(self) -> None:
        if not self.query("#steps"):
            return  # Drawn when it's ready.
        code = self.query_one("#code", Static)
        width, height = len(self.code[0]), len(self.code)
        code.display = self.app.size.width >= width + 12 and self.app.size.height >= height
        code.styles.width, code.styles.height = width, height
        code.update(Text("\n".join(self.code), no_wrap=True))
        look = self.app.theme_variables
        steps = Text()
        if self.warning:
            steps.append(f"{self.warning}\n\n", look["warning"])
        if code.display:
            steps.append("Scan me\n", f"bold {look['accent']}")
            steps.append("Use your phone's camera, on the same Wi-Fi.\n\n")
        else:
            steps.append("Make this window bigger to see the code.\n\n", look["warning"])
        steps.append("esc", f"bold {look['accent']}")
        steps.append(" close\n\n")
        steps.append("No camera? Open\n", look["muted"])
        steps.append(self.link["ip_url"], look["info"])
        self.query_one("#steps", Static).update(steps)
