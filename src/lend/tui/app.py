"""The terminal screen. It only asks the engine and shows the answers.

Sharing happens in the engine, a separate program, so closing this screen changes nothing.
"""

import asyncio
import time
from collections.abc import Coroutine
from typing import Any, Protocol

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Footer, OptionList, Static
from textual.widgets.option_list import Option

from lend import control, words
from lend.tui.parts import Logo, Path, Recent, Speed, both_ends
from lend.tui.screens import AskScreen, ConfirmScreen, PairScreen, TimeScreen
from lend.tui.theme import DARK, LIGHT

OFF = {
    "state": "off", "problem": None, "address": None, "off_in_seconds": None,
    "phones": [], "pending": [], "bytes_down": 0, "bytes_up": 0,
}  # fmt: skip
STOPPED = {"status": OFF, "phones": [], "recent": [], "vpn": False, "listening": None}
UNREACHABLE = (
    "Phones can't reach this Mac yet. If macOS asks whether Python may accept incoming "
    "connections, choose Allow."
)
NOT_ANSWERING = "Lend isn't answering, so it may still be sharing. Trying again."
REFUSED = "Lend can't say what it's doing, so it may still be sharing. To stop it: lend quit"
PHONE_OFF = "On your phone, set Configure Proxy to Off. Until then, its pages may not load."


class EngineLike(Protocol):
    def start(self) -> None: ...
    def reachable(self, ip: str, port: int) -> bool: ...
    def call(self, action: str, **values: Any) -> dict: ...


class LiveEngine:
    """The real engine, through its socket."""

    def __init__(self) -> None:
        self._folder = control.folder()

    def start(self) -> None:
        control.ensure_running(self._folder)

    def reachable(self, ip: str, port: int) -> bool:
        return control.reachable(ip, port)

    def call(self, action: str, **values: Any) -> dict:
        return control.call(self._folder, action, **values)


class LendApp(App[None]):
    TITLE = "Lend"
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "lend.tcss"
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (80, "-wide")]
    VERTICAL_BREAKPOINTS = [(0, "-tiny"), (16, "-short"), (24, "-tall")]
    BINDINGS = [
        Binding("a", "add", "add phone"),
        Binding("o", "power", "on/off"),
        Binding("t", "time", "timer"),
        Binding("x", "remove", "remove"),
        Binding("l", "light", "light"),
        Binding("q", "quit", "close"),
        Binding("ctrl+c,ctrl+q", "quit", show=False, priority=True),
    ]
    refresh_seconds = 1.0

    def __init__(
        self,
        engine: EngineLike,
        values: dict | None = None,
        light: bool = False,
        demo: bool = False,
    ) -> None:
        super().__init__()
        self.engine, self.demo = engine, demo
        self.register_theme(DARK)  # Now, because the stylesheet uses their colours.
        self.register_theme(LIGHT)
        self.theme = LIGHT.name if light else DARK.name
        self._values = values or {}
        # Kept, not looked up: an answer can arrive while the screen is closing.
        self._sharing = Vertical(id="sharing")
        self._sharing.border_title = "Sharing"
        self._state, self._note = Static(id="state"), Static(id="note")
        self._path, self._speed, self._recent = Path(), Speed(), Recent()
        self._phone_list = OptionList(id="phones")
        self._phone_list.border_title = "Phones"
        self._vpn = False
        self._drawn: list[Text] | None = None
        self.status: dict = {**OFF, "state": "starting"}
        self.phones: list[dict] = []
        self.answering = True  # False when the state isn't known.
        self._doubt = NOT_ANSWERING
        self._error: str | None = None
        self._reachable = True
        self._listening: list | None = None
        self._changing = asyncio.Lock()  # On and off happen in the order they were asked for.
        self._before: tuple[float, int] | None = None

    def compose(self) -> ComposeResult:
        yield Logo(id="logo")
        with self._sharing:
            yield from (self._state, self._path, self._speed, self._note)
        yield self._phone_list
        yield self._recent
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.theme_changed_signal.subscribe(self, lambda _: self._draw())
        if self.demo:
            self._sharing.border_subtitle = "Demo: nothing is shared"
        self._draw()
        self._work(self._run())
        self._work(self._check_reachable())

    def _work(self, job: Coroutine[Any, Any, None]) -> None:
        """Runs a job beside the screen. One that's overtaken by closing just ends."""

        async def run() -> None:
            try:
                await job
            except Exception:
                if not self._is_closing():
                    raise

        self.run_worker(run())

    def _is_closing(self) -> bool:
        return self._exit or self._closing or self._closed or not self.screen_stack

    # The engine

    async def _ask(self, action: str, **values: Any) -> dict | None:
        """None if there was no answer. What that means is shown at once."""
        try:
            reply = await asyncio.to_thread(self.engine.call, action, **values)
        except control.NotRunning:
            self.answering = True
            self._see(STOPPED)
            return None
        except control.NotAnswering:
            self.answering, self._doubt = False, NOT_ANSWERING
            return None
        self.answering = True
        return reply

    async def _run(self) -> None:
        await self._turn_on(**self._values)
        first = True
        while True:
            if await self._watch():
                if first and self.status["state"] == "on":
                    first = False
                    if not self.phones and len(self.screen_stack) == 1:
                        await self._pair()
            self._draw()
            self._open_and_close_questions()
            await self._renew_code()
            await asyncio.sleep(self.refresh_seconds)

    async def _watch(self) -> bool:
        seen = await self._ask("watch")
        if self._is_closing():
            return False
        if seen and seen["ok"]:
            self._see(seen)
            return True
        if seen:  # Perhaps the engine is from another version. What it's doing isn't known.
            self.answering, self._doubt = False, REFUSED
        return False

    def _see(self, seen: dict) -> None:
        self.status, self.phones = dict(seen["status"]), seen["phones"]
        self._listening = seen["listening"]
        now, down = time.monotonic(), self.status["bytes_down"]
        speed = 0.0
        if self._before and down >= self._before[1]:
            speed = (down - self._before[1]) / max(0.001, now - self._before[0])
        self._before = (now, down)
        on = self.status["state"] == "on"
        in_use = self.status["phones"]
        names = in_use or [p["name"] for p in self.phones]
        name = names[0] if len(names) == 1 else f"{len(names)} phones" if names else "Your phone"
        self._path.show(on, seen["vpn"], on and speed > 0, name)
        total = self.status["bytes_down"] + self.status["bytes_up"]
        self._speed.show(speed if on else None, f"{words.size(speed)}/s", words.size(total))
        self._recent.show([(site, vpn) for site, vpn in seen["recent"]])
        self._vpn = seen["vpn"]

    async def _turn_on(self, **values: Any) -> None:
        reply = None
        async with self._changing:
            try:
                await asyncio.to_thread(self.engine.start)
                reply = await self._ask("on", **values)
                fine = not reply or reply["ok"] or reply.get("needs")
                self._error = None if fine else reply["error"]
            except control.CouldNotStart as error:
                self._error = str(error)
            await self._watch()
        self._draw()
        if reply and reply.get("needs") == "vpn" and not self._is_closing():

            def answered(yes: bool | None) -> None:
                if yes:
                    self._work(self._turn_on(confirm_vpn=True, **values))

            question = Text(f"{reply['error']}\n\nShare this Mac's VPN?")
            self.push_screen(ConfirmScreen("Your VPN", question, "Share it"), answered)

    async def _turn_off(self) -> None:
        async with self._changing:
            reply = await self._ask("off")
            if reply is None and not self.answering:
                self._say(NOT_ANSWERING, "error")
            self._error = None
            await self._watch()
        self._draw()

    async def _check_reachable(self) -> None:
        """The macOS firewall can keep phones out without a word."""
        while True:
            at, wait = self._listening, 1
            if at:
                self._reachable = await asyncio.to_thread(self.engine.reachable, *at)
                self._warn_on_code()
                wait = 30 if self._reachable else 1
            await asyncio.sleep(self.refresh_seconds * wait)

    # What is shown

    def _draw(self) -> None:
        if not self._state.is_mounted or self._is_closing():
            return
        look = self.theme_variables
        state, seconds = self.status["state"], self.status["off_in_seconds"]
        note = right = ""
        warn = True
        if not self.answering:
            left, note = Text("? Not answering", look["warning"]), self._doubt
        elif state == "starting":
            left = Text("Starting", look["muted"])
        elif state == "off":
            left, note = Text("○ Off", f"bold {look['muted']}"), self._error or PHONE_OFF
            right = "press o to turn on"
        elif state == "problem":
            left, note = Text("! Waiting", f"bold {look['warning']}"), self.status["problem"]
            right = words.time_left(seconds)
        else:
            left, right = Text("● On", f"bold {look['accent']}"), words.time_left(seconds)
            if not self._reachable:
                note = UNREACHABLE
            elif self._vpn:
                note, warn = "Your VPN is shared. If it drops, Lend can't pause yet.", False
        width = self._state.size.width or 60
        self._state.update(both_ends(left, Text(right, look["muted"]), width))
        self._note.update(Text(note or "", look["warning"] if warn else look["muted"]))
        self._note.display = bool(note)
        self._sharing.set_class(state == "on" and self.answering, "-on")
        self._draw_phones(look)

    def _draw_phones(self, look: dict[str, str]) -> None:
        shown = self._phone_list
        width = max(20, shown.scrollable_content_region.width - 2)
        rows = []
        for phone in self.phones:
            using = phone["name"] in self.status["phones"]
            right = Text("● in use", look["accent"]) if using else Text("allowed", look["muted"])
            rows.append(both_ends(Text(phone["name"], look["foreground"]), right, width))
        drawn = rows or [Text("No phones yet. Press a to add one.", look["muted"])]
        if drawn != self._drawn:
            self._drawn, at = drawn, shown.highlighted
            shown.clear_options()
            shown.add_options([Option(row, disabled=not rows) for row in drawn])
            if rows:
                shown.highlighted = min(at or 0, len(rows) - 1)

    def on_resize(self) -> None:
        self.call_after_refresh(self._draw)

    # Questions and pages

    def _open_and_close_questions(self) -> None:
        waiting = self.status["pending"] if self.answering else []
        top = self.screen
        if isinstance(top, AskScreen):
            if top.asked not in waiting:
                top.dismiss(None)
        elif isinstance(top, PairScreen):
            if waiting or self.status["state"] == "off":
                top.dismiss(None)
        elif waiting and len(self.screen_stack) == 1:
            self._ask_about(waiting[0])

    def _ask_about(self, phone: dict) -> None:
        def answered(allow: bool | None) -> None:
            if allow is not None:
                self._work(self._decide(phone, allow))

        look = self.theme_variables
        style = f"bold {look['on-accent']} on {look['warning']}"
        self.bell()
        self.push_screen(AskScreen(phone, style), answered)

    async def _decide(self, phone: dict, allow: bool) -> None:
        # Not asked about again while the answer is on its way.
        self.status["pending"] = [p for p in self.status["pending"] if p != phone]
        reply = await self._ask("decide", ip=phone["ip"], words=phone["words"], allow=allow)
        if reply is None:
            self._say(NOT_ANSWERING, "warning")
        elif not reply["ok"]:
            self._say(reply["error"], "warning")
        elif not allow:
            self._say("Blocked.")
        elif reply["remembered"]:
            self._say("Allowed. Follow the steps on the phone.")
        else:
            self._say(
                "Allowed until Lend turns off or this Mac sleeps. Follow the steps on the phone."
            )

    def _say(self, message: str, severity: str = "information") -> None:
        self.notify(message, severity=severity, markup=False, timeout=8)

    async def _pair(self) -> None:
        link = await self._ask("token")
        if link and link["ok"] and len(self.screen_stack) == 1:
            self.push_screen(PairScreen(link))
            self.call_after_refresh(self._warn_on_code)
        elif link and not link["ok"]:
            self._say(link["error"], "error")

    async def _renew_code(self) -> None:
        screen = self.screen
        if isinstance(screen, PairScreen) and screen.is_old:
            link = await self._ask("token")
            if link and link["ok"] and screen.is_current:
                screen.renew(link)

    def _warn_on_code(self) -> None:
        if isinstance(self.screen, PairScreen):
            self.screen.warn("" if self._reachable else UNREACHABLE)

    # Keys

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """The main screen's keys do nothing while something is open over it."""
        mine = {"add", "power", "time", "remove"}
        return not (action in mine and len(self.screen_stack) > 1)

    def _is_on(self) -> bool:
        if self.status["state"] in ("on", "problem"):
            return True
        self._say("Turn Lend on first. Press o.", "warning")
        return False

    def action_add(self) -> None:
        if self._is_on():
            self._work(self._pair())

    def action_power(self) -> None:
        off = self.status["state"] == "off" and self.answering
        self._work(self._turn_on() if off else self._turn_off())

    def action_time(self) -> None:
        def chosen(values: dict | None) -> None:
            if values and self._is_on():  # It may have turned off meanwhile.
                self._work(self._turn_on(**values))

        if self._is_on():
            self.push_screen(TimeScreen(), chosen)

    def action_remove(self) -> None:
        at = self._phone_list.highlighted
        if not self.phones or at is None or at >= len(self.phones):
            return
        phone = self.phones[at]

        def answered(yes: bool | None) -> None:
            if yes:
                self._work(self._remove(phone))

        question = Text(f"Stop {phone['name']} from using this Mac's connection?")
        self.push_screen(ConfirmScreen("Remove a phone", question, "Remove"), answered)

    async def _remove(self, phone: dict) -> None:
        reply = await self._ask("remove", hardware_address=phone["hardware_address"])
        if reply and reply["ok"]:
            self._say(f"{phone['name']} can no longer connect.")
        else:
            self._say(f"{phone['name']} wasn't removed. Try again.", "error")
        await self._watch()
        self._draw()

    def action_light(self) -> None:
        self.theme = LIGHT.name if self.current_theme.dark else DARK.name
