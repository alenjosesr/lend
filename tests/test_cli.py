import os
import pty
import threading
from types import SimpleNamespace

import pytest

from lend import cli, control
from lend.settings import Settings

STATUS = {
    "state": "on", "problem": None, "address": "http://my-mac.local:8899",
    "off_in_seconds": 6120, "phones": [], "pending": [], "bytes_down": 0, "bytes_up": 0,
}  # fmt: skip
ASKED = {"ip": "192.0.2.77", "kind": "iPhone", "words": "amber-river", "state": "waiting"}


class FakeEngine:
    """Answers like the engine. `statuses` are given one by one, then Ctrl+C is pressed."""

    def __init__(self):
        self.asked, self.statuses, self.vpn, self.error = [], [], False, None
        self.phones = [{"name": "iPhone", "hardware_address": "6a:00:5e:00:53:01"}]
        self.running = self.remembered = True

    def call(self, folder, action, **values):
        if not self.running:
            raise control.NotRunning
        self.asked.append((action, values))
        if action == "on" and self.error:
            return {"ok": False, "error": self.error}
        if action == "on" and self.vpn and not values.get("confirm_vpn"):
            return {"ok": False, "needs": "vpn", "error": "Your VPN is shared."}
        if action == "status":
            if self.statuses is None:
                raise KeyboardInterrupt
            now = self.statuses.pop(0) if self.statuses else {}
            self.statuses = self.statuses or None
            return {"ok": True, "status": {**STATUS, **now}}
        if action == "token":
            return {
                "ok": True,
                "url": "http://my-mac.local:8899/s/abc",
                "ip_url": "http://192.0.2.10:8899/s/abc",
            }
        if action == "decide" and values["allow"]:
            return {"ok": True, "remembered": self.remembered}
        return {"ok": True, "phones": self.phones}

    def did(self, action):
        return [values for name, values in self.asked if name == action]


@pytest.fixture
def engine(monkeypatch):
    engine = FakeEngine()
    monkeypatch.setattr(control, "call", engine.call)
    monkeypatch.setattr(control, "ensure_running", lambda folder: None)
    monkeypatch.setattr(control, "reachable", lambda ip, port: True)
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    return engine


@pytest.fixture
def terminal(monkeypatch):
    """Pretends to be a terminal. Returns the answers to give, in order."""
    answers, questions = [], []

    def ask(question):
        questions.append(question)
        return answers.pop(0)

    monkeypatch.setattr(cli, "_is_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", ask)
    answers_and_questions = (answers, questions)
    return answers_and_questions


def test_not_a_terminal(engine, capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("waited for a key"))
    engine.statuses = [{}]
    assert cli.main(["--plain"]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "http://my-mac.local:8899/s/abc" in out
    engine.vpn = True
    assert cli.main(["--plain"]) == 1


def test_allow_a_phone(engine, terminal, capsys):
    terminal[0].append("y")
    engine.statuses = [{}, {"pending": [ASKED]}, {"phones": ["iPhone"]}, {}]
    assert cli.main(["--plain"]) == 0
    assert terminal[1] == ['iPhone wants to connect. Does it show "amber-river"? Allow? [y/N] ']
    assert engine.did("decide") == [{"ip": "192.0.2.77", "words": "amber-river", "allow": True}]
    out = capsys.readouterr().out
    assert "iPhone is connected." in out
    assert "Pause if the VPN drops is not available yet." in out


def test_anything_but_yes_blocks_the_phone(engine, terminal):
    terminal[0].append("")
    engine.statuses = [{}, {"pending": [ASKED]}, {}]
    cli.main(["--plain"])
    assert engine.did("decide") == [{"ip": "192.0.2.77", "words": "amber-river", "allow": False}]


def test_first_vpn_use_asks_and_no_leaves_it_off(engine, terminal, capsys):
    engine.vpn = True
    terminal[0].append("n")
    assert cli.main(["--plain"]) == 1
    assert terminal[1] == ["Your VPN is shared. Continue? [y/N] "]
    assert engine.did("on") == [{}]
    terminal[0].append("yes")
    engine.statuses = [{}, {}]
    assert cli.main(["--plain"]) == 0
    assert engine.did("on")[-1] == {"confirm_vpn": True}


def test_ctrl_c_leaves_sharing_on(engine, terminal, capsys):
    engine.statuses = [{}, {}]
    assert cli.main(["--plain"]) == 0
    assert capsys.readouterr().out.endswith(
        "Still sharing. Turns off in 1h 42m. To stop now: lend off\n"
    )
    assert not engine.did("off")


def test_auto_off_ends_the_command(engine, terminal, capsys):
    engine.statuses = [{}, {"state": "off", "address": None, "off_in_seconds": None}, {}]
    assert cli.main(["--plain"]) == 0
    assert "Lend is off." in capsys.readouterr().out


@pytest.mark.parametrize(
    "choice,minutes", [("30m", 30), ("2h", 120), ("8h", 480), ("always", None)]
)
def test_for(engine, choice, minutes):
    engine.statuses = [{}]
    cli.main(["--for", choice])
    assert engine.did("on") == [{"minutes": minutes}]


def test_problem_when_turning_on(engine, capsys):
    engine.error = "This Mac isn't on Wi-Fi or Ethernet."
    assert cli.main([]) == 1
    assert capsys.readouterr().err == "This Mac isn't on Wi-Fi or Ethernet.\n"


def test_status(engine, capsys):
    engine.statuses = [{"phones": ["iPhone"], "bytes_down": 5_300_000}, {}]
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "Lend is on. Turns off in 1h 42m." in out and "iPhone" in out and "5.3 MB" in out
    engine.statuses = [{"state": "off"}]
    assert cli.main(["status"]) == 3
    engine.running = False
    assert cli.main(["status"]) == 3


def test_status_json(engine, capsys):
    engine.statuses = [{}]
    assert cli.main(["status", "--json"]) == 0
    assert cli.json.loads(capsys.readouterr().out) == STATUS


def test_off(engine, capsys):
    assert cli.main(["off"]) == 0
    assert engine.did("off") == [{}]
    assert "Configure Proxy" in capsys.readouterr().out
    engine.running = False
    assert cli.main(["off"]) == 0


def test_quit_asks_about_the_phone(engine, terminal):
    terminal[0].extend(["n", "y"])
    assert cli.main(["quit"]) == 1 and not engine.did("quit")
    assert terminal[1] == ["Has your phone's Configure Proxy been set to Off? [y/N] "]
    assert cli.main(["quit"]) == 0 and engine.did("quit")


def test_quit_without_a_terminal_needs_yes(engine):
    assert cli.main(["quit"]) == 1 and not engine.did("quit")
    assert cli.main(["quit", "--yes"]) == 0 and engine.did("quit")


def test_phones(engine, capsys):
    assert cli.main(["phones"]) == 0
    assert "iPhone" in capsys.readouterr().out
    assert cli.main(["phones", "remove", "iphone"]) == 0
    assert engine.did("remove") == [{"hardware_address": "6a:00:5e:00:53:01"}]
    assert cli.main(["phones", "remove", "Pixel"]) == 1


def test_qr_code_is_dark_on_light():
    code = cli._code("http://my-mac.local:8899/s/abc")
    assert all(
        line.startswith("\x1b[38;5;16;48;5;231m") and line.endswith("\x1b[0m") for line in code
    )


def test_defaults_match():
    assert Settings().auto_off_minutes == cli.CHOICES["2h"]


def test_says_when_macos_keeps_phones_out(engine, terminal, capsys, monkeypatch):
    answers = [False, False, True]
    monkeypatch.setattr(control, "reachable", lambda ip, port: answers.pop(0))
    engine.statuses = [{}, {}, {}, {}]
    cli.main(["--plain"])
    out = capsys.readouterr().out
    assert out.count("Phones can't reach this Mac yet.") == 1
    assert out.count("Phones can reach this Mac now.") == 1
    assert out.index("can't reach") < out.index("can reach")


@pytest.mark.parametrize(
    "command", [["off"], ["quit", "--yes"], ["phones", "remove", "iPhone"], ["status"], []]
)
def test_never_claims_success_after_a_failure(engine, capsys, monkeypatch, command):
    def silent(*_, **__):
        raise control.NotAnswering

    works = engine.call
    failing = {"off": "off", "quit": "quit", "phones": "remove", "status": "status"}

    def refuses(folder, action, **values):
        if action == failing.get(command[0] if command else "", "token"):
            return {"ok": False, "error": "Something went wrong. Try again."}
        return works(folder, action, **values)

    engine.statuses = [{}, {}]
    for call, message in [
        (refuses, "Something went wrong. Try again."),
        (silent, "Lend isn't answering, so it may still be sharing. Try again."),
    ]:
        monkeypatch.setattr(control, "call", call)
        assert cli.main(command) == 1
        printed = capsys.readouterr()
        assert printed.err == message + "\n"
        assert not any(w in printed.out for w in ("Lend is off", "stopped", "no longer"))


def test_says_when_a_phone_is_not_remembered(engine, terminal, capsys):
    engine.remembered = False
    terminal[0].append("y")
    engine.statuses = [{}, {"pending": [ASKED]}, {}]
    cli.main(["--plain"])
    out = capsys.readouterr().out
    assert "Allowed until Lend turns off or this Mac sleeps." in out


def test_a_terminal_gets_the_screen(engine, terminal, monkeypatch):
    opened = []
    monkeypatch.setattr(cli, "_screen", lambda values, demo=False: opened.append((values, demo)))
    monkeypatch.setenv("TERM", "xterm-256color")
    cli.main(["--for", "30m"])
    cli.main(["--demo"])
    assert opened == [({"minutes": 30}, False), ({}, True)]


@pytest.mark.parametrize(
    "answer,light",
    [
        (b"\x1b]11;rgb:ffff/ffff/f0f0\x1b\\\x1b[?62;c", True),
        (b"\x1b]11;rgb:0a0a/0c0c/0b0b\x07\x1b[?62;c", False),
        (b"\x1b[?1;2c", False),
    ],
)
def test_asks_the_terminal_whether_it_is_light(answer, light, monkeypatch):
    outer, inner = pty.openpty()

    def terminal():
        asked = b""
        while not asked.endswith(b"\x1b[c"):
            asked += os.read(outer, 1024)
        os.write(outer, answer)

    threading.Thread(target=terminal, daemon=True).start()
    try:
        monkeypatch.setattr(cli.sys, "stdin", SimpleNamespace(fileno=lambda: inner))
        monkeypatch.setattr(cli.sys, "stdout", SimpleNamespace(fileno=lambda: inner))
        assert cli._light_terminal() is light
    finally:
        os.close(outer)
        os.close(inner)


def test_a_yes_typed_before_the_question_does_not_count(monkeypatch):
    outer, inner = pty.openpty()
    flushed = []
    monkeypatch.setattr(cli.sys, "stdin", SimpleNamespace(fileno=lambda: inner))
    monkeypatch.setattr("builtins.input", lambda _: flushed.append(typed_ahead(inner)) or "")
    os.write(outer, b"y\n")
    try:
        cli._yes("Allow?")
        assert flushed == [False]
    finally:
        os.close(outer)
        os.close(inner)


def typed_ahead(terminal):
    return bool(cli.select.select([terminal], [], [], 0.1)[0])


def close_the_screen(monkeypatch):
    """Opens the screen, which closes at once without having learned anything."""
    monkeypatch.setattr("lend.tui.app.LendApp.run", lambda self: None)
    monkeypatch.setattr(cli, "_light_terminal", lambda: False)
    monkeypatch.setattr(cli, "_reduce_motion", lambda: False)
    return cli._screen({})


def test_closing_the_screen_asks_what_is_true(engine, monkeypatch, capsys):
    engine.statuses = [{}]
    assert close_the_screen(monkeypatch) == 0
    assert "Still sharing. Turns off in 1h 42m." in capsys.readouterr().out
    engine.running = False
    assert close_the_screen(monkeypatch) == 0
    assert "Lend is off." in capsys.readouterr().out


def test_closing_the_screen_when_the_engine_is_silent(engine, monkeypatch, capsys):
    def silent(folder, action, **values):
        raise control.NotAnswering

    monkeypatch.setattr(control, "call", silent)
    assert close_the_screen(monkeypatch) == 1
    assert "may still be sharing" in capsys.readouterr().err
