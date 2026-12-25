import asyncio
import time

import pytest
from textual import events
from textual.widgets import Button, OptionList

from lend import control
from lend.tui.app import LendApp
from lend.tui.demo import DemoEngine
from lend.tui.screens import AskScreen, ConfirmScreen, PairScreen, TimeScreen

ASKED = {"ip": "192.0.2.77", "kind": "iPhone", "words": "amber-river", "state": "waiting"}
ANSWER = {"ip": "192.0.2.77", "words": "amber-river"}
PHONE = {"name": "iPhone", "hardware_address": "6a:00:5e:00:53:01"}


class FakeEngine:
    """Answers like the engine and keeps its state, with nothing behind it."""

    def __init__(self, **status):
        self.status = {
            "state": "off", "problem": None, "address": None, "off_in_seconds": None,
            "phones": [], "pending": [], "bytes_down": 0, "bytes_up": 0, **status,
        }  # fmt: skip
        self.vpn, self.recent, self.slow = False, [], {}
        self.phones, self.asked = [PHONE], []
        self.needs_vpn, self.error, self.broken, self.answers = False, None, None, True

    def start(self):
        time.sleep(self.slow.get("start", 0))

    def reachable(self, ip, port):
        return self.answers

    def call(self, action, **values):
        time.sleep(self.slow.get(action, 0))
        self.asked.append((action, values))
        if self.broken:
            raise self.broken
        if action == "on":
            if self.error:
                return {"ok": False, "error": self.error}
            if self.needs_vpn and not values.get("confirm_vpn"):
                return {"ok": False, "needs": "vpn", "error": "Your VPN is shared."}
            minutes = values.get("minutes", 120)
            self.status |= {"state": "on", "off_in_seconds": minutes and minutes * 60}
        elif action == "off":
            self.status |= {"state": "off", "off_in_seconds": None, "phones": []}
        elif action == "decide":
            self.status["pending"] = []
            if values["allow"]:
                self.phones = [PHONE]
            return {"ok": True, "remembered": False}
        elif action == "remove":
            self.phones = []
        elif action == "token":
            url = "http://my-mac.local:8899/s/" + "a" * 22
            return {"ok": True, "url": url, "ip_url": url.replace("my-mac.local", "192.0.2.10")}
        return {
            "ok": True, "status": dict(self.status), "phones": list(self.phones),
            "vpn": self.vpn, "recent": self.recent, "listening": ["192.0.2.10", 8899],
        }  # fmt: skip

    def did(self, action):
        return [values for name, values in self.asked if name == action]


def screen_test(size=(80, 24), phones=(PHONE,), on=None, settling=0, **status):
    """Runs the test against the real screen, drawn off-screen."""

    def wrap(test):
        def run(monkeypatch):
            monkeypatch.setattr(AskScreen, "settle_seconds", settling)

            async def go():
                engine = FakeEngine(**status)
                engine.phones = list(phones)
                if on:
                    on(engine)
                app = LendApp(engine)
                app.refresh_seconds = 0.02
                async with asyncio.timeout(15), app.run_test(size=size) as pilot:
                    await settle(pilot)
                    await test(app, pilot, engine)

            asyncio.run(go())

        run.__name__ = test.__name__
        return run

    return wrap


async def press(pilot, *keys):
    """Not pilot.press: it waits for an idle moment, and this screen is never idle."""
    for key in keys:
        pilot.app.simulate_key(key)
        await pilot.pause(0.03)


async def settle(pilot):
    for _ in range(4):
        await pilot.pause(0.04)


def shown(app):
    """Everything on the screen, as plain text."""
    width, height = app.size
    lines = app.screen._compositor.render_strips()
    return "\n".join(strip.text for strip in lines[:height])


@screen_test()
async def test_opens_turned_on(app, pilot, engine):
    text = shown(app)
    assert "● On" in text and "turns off in 2h 0m" in text and "This Mac" in text
    assert engine.did("on") == [{}]


@screen_test(phones=())
async def test_first_time_shows_the_code_whole(app, pilot, engine):
    assert isinstance(app.screen, PairScreen)
    text = shown(app)
    code = app.screen.query_one("#code")
    assert code.region.height == code.size.height and app.screen.region.contains_region(code.region)
    assert code.size.width == len(app.screen.code[0]) and code.size.height == len(app.screen.code)
    assert "scan" in text.lower()


@screen_test(size=(60, 24), phones=())
async def test_the_code_and_the_link_fit_a_narrow_window(app, pilot, engine):
    code = app.screen.query_one("#code")
    assert app.screen.region.contains_region(code.region)
    beside = "".join(line[code.region.right :].strip() for line in shown(app).splitlines())
    assert app.screen.link["ip_url"] in beside


@screen_test()
async def test_allow_a_phone(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    assert isinstance(app.screen, AskScreen)
    assert "amber-river" in shown(app) and "iPhone" in shown(app)
    await press(pilot, "y")
    await settle(pilot)
    assert engine.did("decide") == [{**ANSWER, "allow": True}]
    assert not isinstance(app.screen, AskScreen)


@screen_test()
async def test_enter_alone_never_allows_a_phone(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    await press(pilot, "enter")
    await settle(pilot)
    assert engine.did("decide") == [{**ANSWER, "allow": False}]


@screen_test(phones=())
async def test_a_scan_replaces_the_code_with_the_question(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    assert isinstance(app.screen, AskScreen)
    await press(pilot, "n")
    await settle(pilot)
    assert not isinstance(app.screen, AskScreen | PairScreen)


@screen_test()
async def test_the_question_closes_if_answered_elsewhere(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    engine.status["pending"] = []
    await settle(pilot)
    assert not isinstance(app.screen, AskScreen) and not engine.did("decide")


@screen_test(on=lambda engine: setattr(engine, "needs_vpn", True))
async def test_vpn_question_defaults_to_no(app, pilot, engine):
    assert isinstance(app.screen, ConfirmScreen) and "Your VPN is shared." in shown(app)
    await press(pilot, "enter")
    await settle(pilot)
    assert "○ Off" in shown(app) and engine.did("on") == [{}]
    await press(pilot, "o")
    await settle(pilot)
    await press(pilot, "y")
    await settle(pilot)
    assert engine.did("on")[-1] == {"confirm_vpn": True} and "● On" in shown(app)


@screen_test()
async def test_off_says_what_to_do_on_the_phone(app, pilot, engine):
    await press(pilot, "o")
    await settle(pilot)
    text = shown(app)
    assert engine.did("off") and "○ Off" in text
    assert "Configure Proxy" in text and "Off" in text


@screen_test()
async def test_choose_how_long(app, pilot, engine):
    await press(pilot, "t")
    await settle(pilot)
    assert isinstance(app.screen, TimeScreen)
    app.screen.query_one(OptionList).highlighted = 0
    await press(pilot, "enter")
    await settle(pilot)
    assert engine.did("on")[-1] == {"minutes": 30} and "turns off in 30m" in shown(app)


@screen_test()
async def test_remove_a_phone_asks_first(app, pilot, engine):
    await press(pilot, "x")
    await settle(pilot)
    assert isinstance(app.screen, ConfirmScreen)
    await press(pilot, "escape")
    await settle(pilot)
    assert not engine.did("remove")
    await press(pilot, "x")
    await settle(pilot)
    await press(pilot, "y")
    await settle(pilot)
    assert engine.did("remove") == [{"hardware_address": PHONE["hardware_address"]}]
    assert "No phones yet" in shown(app)


@screen_test(phones=[], on=lambda engine: setattr(engine, "vpn", True), bytes_down=5_300_000)
async def test_live_numbers(app, pilot, engine):
    await press(pilot, "escape")
    engine.phones = [PHONE]
    engine.recent = [["git.example.com", True], ["example.org", False]]
    engine.status |= {"phones": ["iPhone"], "bytes_down": 7_300_000}
    await settle(pilot)
    text = shown(app)
    assert "VPN" in text and "iPhone" in text and "7.3 MB" in text and "in use" in text
    lines = text.splitlines()
    assert any("git.example.com" in line and "VPN" in line for line in lines)
    assert any("example.org" in line and "Wi-Fi" in line for line in lines)


@screen_test()
async def test_never_says_vpn_without_one(app, pilot, engine):
    assert "VPN ━" not in shown(app) and "Your VPN" not in shown(app)


@screen_test(on=lambda engine: setattr(engine, "error", "This Mac isn't on Wi-Fi or Ethernet."))
async def test_problem_when_turning_on(app, pilot, engine):
    assert "This Mac isn't on Wi-Fi or Ethernet." in shown(app) and "○ Off" in shown(app)


@screen_test()
async def test_an_engine_that_does_not_answer_is_never_shown_as_off(app, pilot, engine):
    engine.broken = control.NotAnswering()
    await settle(pilot)
    assert "may still be sharing" in shown(app) and "○ Off" not in shown(app)
    engine.broken = None
    await settle(pilot)
    assert "● On" in shown(app)


@screen_test()
async def test_engine_stopped_elsewhere(app, pilot, engine):
    engine.broken = control.NotRunning()
    await settle(pilot)
    assert "○ Off" in shown(app)


@screen_test(phones=(), on=lambda engine: setattr(engine, "answers", False))
async def test_says_when_macos_keeps_phones_out(app, pilot, engine):
    assert "can't reach this Mac" in " ".join(shown(app).split())


@screen_test()
async def test_close_leaves_sharing_on(app, pilot, engine):
    await press(pilot, "q")
    assert not engine.did("off") and app.status["state"] == "on"


@screen_test()
async def test_light_and_dark(app, pilot, engine):
    before = app.current_theme.dark
    await press(pilot, "l")
    await settle(pilot)
    assert app.current_theme.dark is not before


@pytest.mark.parametrize("size", [(60, 20), (80, 24), (160, 50)])
def test_every_key_works_at_every_size(size):
    async def go():
        engine = FakeEngine()
        app = LendApp(engine)
        app.refresh_seconds = 0.02
        async with asyncio.timeout(15), app.run_test(size=size) as pilot:
            await settle(pilot)
            text = shown(app)
            for word in ("● On", "This Mac", "iPhone", "on/off", "close"):
                assert word in text, word
            for key in ("a", "escape", "t", "escape", "x", "escape", "l", "o", "o"):
                await press(pilot, key)
                await pilot.pause(0.05)
            assert app.is_running

    asyncio.run(go())


def test_demo_runs_the_whole_story(monkeypatch):
    monkeypatch.setattr(AskScreen, "settle_seconds", 0)

    async def go():
        demo = DemoEngine(speed=200)
        app = LendApp(demo, demo=True)
        app.refresh_seconds = 0.02
        async with asyncio.timeout(15), app.run_test(size=(80, 24)) as pilot:
            while not isinstance(app.screen, AskScreen):
                await pilot.pause(0.05)
            while app.screen.focused is None:  # The question is still being drawn.
                await pilot.pause(0.02)
            assert app.screen.focused == app.screen.query_one("#no", Button)
            await press(pilot, "y")
            while "in use" not in shown(app):
                await pilot.pause(0.05)
            assert "Demo" in shown(app)

    asyncio.run(go())


@screen_test()
async def test_a_new_request_from_the_same_phone_is_asked_about_again(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    engine.status["pending"] = [{**ASKED, "words": "calm-otter"}]
    await settle(pilot)
    assert "calm-otter" in shown(app) and "amber-river" not in shown(app)


@screen_test()
async def test_a_phone_waits_until_another_question_is_answered(app, pilot, engine):
    await press(pilot, "x")
    await settle(pilot)
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    assert not isinstance(app.screen, AskScreen)  # Or a "y" meant for this could allow a phone.
    await press(pilot, "escape")
    await settle(pilot)
    assert isinstance(app.screen, AskScreen)


@screen_test(size=(40, 10))
async def test_a_tiny_window_still_shows_the_state_and_keys(app, pilot, engine):
    assert "● On" in shown(app) and "on/off" in shown(app)


@screen_test(size=(40, 10), phones=())
async def test_a_window_too_small_for_the_code_says_so(app, pilot, engine):
    assert not app.screen.query_one("#code").display
    assert "bigger" in shown(app)


@screen_test(settling=0.3)
async def test_a_yes_meant_for_something_else_never_allows_a_phone(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    while not isinstance(app.screen, AskScreen):  # noqa: ASYNC110
        await asyncio.sleep(0.005)
    for _ in range(12):  # A key held down for longer than the wait.
        app.simulate_key("y")
        await asyncio.sleep(0.05)
    assert isinstance(app.screen, AskScreen) and not engine.did("decide")
    await asyncio.sleep(0.4)
    app.simulate_key("y")
    await settle(pilot)
    assert engine.did("decide")[0]["allow"] is True


@screen_test(size=(30, 8))
async def test_a_phone_cannot_be_allowed_when_its_words_are_hidden(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    if "amber-river" not in shown(app):
        await press(pilot, "y")
        await settle(pilot)
        assert not engine.did("decide")


@screen_test(size=(40, 10))
async def test_a_small_window_shows_the_words_and_the_buttons(app, pilot, engine):
    engine.status["pending"] = [ASKED]
    await settle(pilot)
    assert all(word in shown(app) for word in ("amber-river", "Allow", "Block"))


@screen_test(on=lambda engine: engine.slow.update(on=0.5))
async def test_never_says_off_before_it_knows(app, pilot, engine):
    assert "○ Off" not in shown(app) and app.status["state"] != "off"


@screen_test()
async def test_an_engine_that_does_not_know_watch_is_not_shown_as_off(app, pilot, engine):
    answer = engine.call
    engine.call = lambda action, **values: (
        {"ok": False, "error": "?"} if action == "watch" else answer(action, **values)
    )
    await settle(pilot)
    assert "may still be sharing" in " ".join(shown(app).split()) and "● On" not in shown(app)
    await press(pilot, "o")
    await settle(pilot)
    assert engine.did("off")


@screen_test()
async def test_off_wins_over_an_earlier_on(app, pilot, engine):
    engine.slow["start"] = 0.3
    app.run_worker(app._turn_on(minutes=30))
    await asyncio.sleep(0.1)
    await app.run_action("power")
    await pilot.pause(0.6)
    assert engine.status["state"] == "off" and "○ Off" in shown(app)


@screen_test(on=lambda engine: setattr(engine, "vpn", True))
async def test_nothing_is_left_on_screen_when_the_engine_stops(app, pilot, engine):
    engine.recent = [["git.example.com", True]]
    await settle(pilot)
    assert "git.example.com" in shown(app)
    engine.broken = control.NotRunning()
    await settle(pilot)
    assert "git.example.com" not in shown(app) and "VPN" not in shown(app)


@screen_test()
async def test_the_timer_never_turns_sharing_on(app, pilot, engine):
    await press(pilot, "t")
    await settle(pilot)
    engine.status |= {"state": "off", "off_in_seconds": None}
    await settle(pilot)
    await press(pilot, "enter")
    await settle(pilot)
    assert engine.did("on") == [{}]
    await press(pilot, "t")
    await settle(pilot)
    assert not isinstance(app.screen, TimeScreen)


def test_closing_at_any_moment_is_quiet(monkeypatch):
    monkeypatch.setattr(AskScreen, "settle_seconds", 0)

    async def go(wait):
        engine = FakeEngine(pending=[ASKED] if wait % 2 else [])
        engine.phones, engine.slow = [], {"watch": 0.01, "token": 0.01}
        app = LendApp(engine)
        app.refresh_seconds = 0.001
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(wait * 0.007)

    for wait in range(20):
        asyncio.run(go(wait))


def test_a_warning_before_the_code_is_drawn_waits_for_it():
    screen = PairScreen({"url": "http://my-mac.local/s/a", "ip_url": "http://192.0.2.10/s/a"})
    screen.warn("Phones can't reach this Mac yet.")
    assert screen.warning


@screen_test()
async def test_enter_blocks_a_phone_that_asked_while_another_window_was_active(app, pilot, engine):
    app.post_message(events.AppBlur())
    engine.status["pending"] = [ASKED]
    while not isinstance(app.screen, AskScreen):
        await pilot.pause(0.02)
    app.post_message(events.AppFocus())
    await settle(pilot)
    assert app.screen.focused == app.screen.query_one("#no", Button)
    await press(pilot, "enter")
    await settle(pilot)
    assert engine.did("decide") == [{**ANSWER, "allow": False}]
