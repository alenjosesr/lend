"""The `lend` command."""

import argparse
import contextlib
import json
import os
import re
import select
import subprocess
import sys
import termios
import time
import tty
from urllib.parse import SplitResult, urlsplit

from lend import __version__, control, qr, words

CHOICES = {"30m": 30, "2h": 120, "8h": 480, "always": None}

_NO_PHONE_YET_SECONDS = 60
_LINK_SECONDS = 300


def _is_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _yes(question: str) -> bool:
    with contextlib.suppress(OSError, ValueError, termios.error):
        # An answer typed before the question was about something else.
        termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def _green(text: str) -> str:
    return f"\x1b[32m{text}\x1b[0m" if _is_terminal() and "NO_COLOR" not in os.environ else text


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


class _Refused(Exception):
    pass


def _try(action: str, **values) -> dict:
    return control.call(control.folder(), action, **values)


def _ask(action: str, **values) -> dict:
    reply = _try(action, **values)
    if not reply["ok"]:
        raise _Refused(reply["error"])
    return reply


def _time_left(status: dict) -> str:
    left = words.time_left(status["off_in_seconds"])
    return f"{left[0].upper()}{left[1:]}."


def _describe(status: dict) -> str:
    if status["state"] == "off":
        return "Lend is off."
    if status["state"] == "problem":
        return f"Lend is waiting. {status['problem']}"
    return f"{_green('Lend is on.')} {_time_left(status)}"


def _code(text: str) -> list[str]:
    """Always black on white. The colours are numbered because themes change the named ones."""
    return [f"\x1b[38;5;16;48;5;231m{line}\x1b[0m" for line in qr.squares(text)]


def _light_terminal() -> bool:
    """Asks the terminal for its background colour. Dark if it doesn't say."""
    here = sys.stdin.fileno()
    before = termios.tcgetattr(here)
    answer = b""
    try:
        tty.setcbreak(here, termios.TCSANOW)
        # Every terminal answers the second question, so there's no waiting for the first.
        os.write(sys.stdout.fileno(), b"\x1b]11;?\x1b\\\x1b[c")
        while not re.search(rb"\x1b\[\?[\d;]*c", answer) and select.select([here], [], [], 0.5)[0]:
            answer += os.read(here, 256)
    finally:
        termios.tcsetattr(here, termios.TCSANOW, before)
    found = re.search(rb"rgba?:([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)", answer)
    if not found:
        return False
    red, green, blue = (int(part, 16) / (16 ** len(part) - 1) for part in found.groups())
    return 0.299 * red + 0.587 * green + 0.114 * blue > 0.5


def _reduce_motion() -> bool:
    """The setting in System Settings, Accessibility."""
    ask = ["/usr/bin/defaults", "read", "com.apple.Accessibility", "ReduceMotionEnabled"]
    try:
        return subprocess.run(ask, capture_output=True, timeout=2).stdout.strip() == b"1"
    except (OSError, subprocess.TimeoutExpired):
        return False


def _screen(values: dict, demo: bool = False) -> int:
    from lend.tui.app import LendApp, LiveEngine  # Slow to load, and only this needs it.
    from lend.tui.demo import DemoEngine

    app = LendApp(
        DemoEngine() if demo else LiveEngine(), values, light=_light_terminal(), demo=demo
    )
    if _reduce_motion():
        app.animation_level = "none"
    app.run()
    if app.return_code:
        return app.return_code
    if demo:
        print("That was a demo. Nothing was shared. For real: lend")
        return 0
    # Asked now, because the screen can close before it hears what became of its last request.
    try:
        status = _ask("status")["status"]
    except control.NotRunning:
        status = {"state": "off"}
    except (control.NotAnswering, _Refused):
        return _fail("Lend isn't answering, so it may still be sharing. To check: lend status")
    if status["state"] == "off":
        print("Lend is off. If pages don't load on your phone, set Configure Proxy to Off.")
    else:
        print(f"Still sharing. {_time_left(status)} To stop now: lend off")
    return 0


def _turn_on(choice: str | None, plain: bool) -> int:
    values = {} if choice is None else {"minutes": CHOICES[choice]}
    if _is_terminal() and not plain and os.environ.get("TERM") != "dumb":
        return _screen(values)
    control.ensure_running(control.folder())
    reply = _try("on", **values)
    if reply.get("needs") == "vpn":
        if not _is_terminal():
            return _fail(f"{reply['error']} Run lend in a terminal to continue.")
        if not _yes(f"{reply['error']} Continue?"):
            return 1
        reply = _try("on", confirm_vpn=True, **values)
    if not reply["ok"]:
        return _fail(reply["error"])

    status = _ask("status")["status"]
    print(_describe(status))
    print("Pause if the VPN drops is not available yet.")
    link = _ask("token")
    if not _is_terminal():
        print(f"To add a phone, run lend in a terminal, or open {link['url']}")
        return 0
    print("\nTo add a phone, scan this with its camera:\n")
    print("\n".join(_code(link["url"])))
    print(f"\n{link['url']}")
    print(f"If that doesn't open: {link['ip_url']}\n")
    try:
        return _follow(status, urlsplit(link["ip_url"]))
    except (KeyboardInterrupt, EOFError):
        # `status` is kept up to date by _follow, so this doesn't have to ask the engine.
        print(f"\nStill sharing. {_time_left(status)} To stop now: lend off")
        return 0


def _follow(status: dict, mac: SplitResult) -> int:
    """Shows what happens and asks about new phones, until sharing ends."""
    started, scanned, state = time.monotonic(), False, status["state"]
    hinted = expired = False
    connected: set[str] = set()
    reachable = control.reachable(mac.hostname, mac.port)
    if not reachable:
        print(
            "Phones can't reach this Mac yet. If macOS is asking whether Python may accept "
            "incoming connections, phones can connect only if you allow it.\n"
        )
    while True:
        if not reachable and control.reachable(mac.hostname, mac.port):
            reachable = True
            print("Phones can reach this Mac now.")
        status.update(_ask("status")["status"])
        if status["state"] != state:
            state = status["state"]
            print(_describe(status))
            if state == "off":
                return 0
        for phone in status["pending"]:
            scanned = True
            question = f'{phone["kind"]} wants to connect. Does it show "{phone["words"]}"? Allow?'
            allow = _yes(question)
            reply = _try("decide", ip=phone["ip"], words=phone["words"], allow=allow)
            if not reply["ok"]:
                print(reply["error"])
            else:
                print("Allowed. Finish on the phone." if allow else "Blocked.")
                if allow and not reply["remembered"]:
                    print(
                        "Allowed until Lend turns off or this Mac sleeps. macOS doesn't let this "
                        "Python recognise devices, so Lend can't remember the phone."
                    )
        for name in status["phones"]:
            if name not in connected:
                connected.add(name)
                print(_green(f"{name} is connected."))
        waited = time.monotonic() - started
        if not (scanned or connected or hinted) and waited > _NO_PHONE_YET_SECONDS:
            hinted = True
            print("Nothing yet? Check the phone is on the same Wi-Fi as this Mac.")
        if not (scanned or expired) and waited > _LINK_SECONDS:
            expired = True
            print("That code has expired. Run lend again for a new one.")
        time.sleep(1)


def _status(as_json: bool) -> int:
    status = _ask("status")["status"]
    if as_json:
        print(json.dumps(status))
    else:
        print(_describe(status))
        for name in status["phones"]:
            print(f"{name} is connected.")
        if status["state"] != "off":
            print(f"Down {words.size(status['bytes_down'])}, up {words.size(status['bytes_up'])}.")
    return 3 if status["state"] == "off" else 0


def _off() -> int:
    _ask("off")
    print("Lend is off. If pages don't load on your phone, set Configure Proxy to Off.")
    return 0


def _quit(sure: bool) -> int:
    if not sure:
        if not _is_terminal():
            return _fail("Set your phone's Configure Proxy to Off, then run: lend quit --yes")
        if not _yes("Has your phone's Configure Proxy been set to Off?"):
            return 1
    _ask("quit")
    print("Lend has stopped.")
    return 0


def _phones(remove: str | None) -> int:
    phones = _ask("phones")["phones"]
    if remove is None:
        print("\n".join(p["name"] for p in phones) or "No phones are allowed on this network.")
        return 0
    found = next((p for p in phones if p["name"].lower() == remove.lower()), None)
    if not found:
        return _fail(f"There is no phone called {remove} on this network.")
    _ask("remove", hardware_address=found["hardware_address"])
    print(f"{found['name']} can no longer connect.")
    return 0


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="lend", description="Use this Mac's connection, VPN included, on your phone."
    )
    parser.add_argument("--version", action="version", version=f"lend {__version__}")
    parser.add_argument(
        "--for", dest="choice", choices=CHOICES, help="how long to share for (remembered)"
    )
    parser.add_argument("--plain", action="store_true", help="plain lines instead of the screen")
    parser.add_argument("--demo", action="store_true", help="try the screen without sharing")
    commands = parser.add_subparsers(dest="command", metavar="command")
    status = commands.add_parser("status", help="show whether sharing is on")
    status.add_argument("--json", action="store_true", help="for scripts")
    commands.add_parser("off", help="stop sharing")
    quit_ = commands.add_parser("quit", help="stop sharing and the background program")
    quit_.add_argument("--yes", action="store_true", help="don't ask about the phone")
    phones = commands.add_parser("phones", help="list the phones you allowed")
    change = phones.add_subparsers(dest="change", metavar="remove NAME")
    change.add_parser("remove", help="stop a phone connecting").add_argument("name")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["engine"]:
        control.run_engine()
        return 0
    given = _arguments(argv)
    if given.demo:
        return _screen({}, demo=True) if _is_terminal() else _fail("Run this in a terminal.")
    try:
        match given.command:
            case None:
                return _turn_on(given.choice, given.plain)
            case "phones":
                control.ensure_running(control.folder())
                return _phones(given.name if given.change else None)
            case "status":
                return _status(given.json)
            case "off":
                return _off()
            case _:
                return _quit(given.yes)
    except control.NotRunning:
        if given.command is None:
            return _fail("Lend stopped. Run lend to start again.")
        if getattr(given, "json", False):
            print(json.dumps({"state": "off"}))
        else:
            print("Lend is off.")
        return 3 if given.command == "status" else 0
    except control.NotAnswering:
        return _fail("Lend isn't answering, so it may still be sharing. Try again.")
    except (control.CouldNotStart, _Refused) as error:
        return _fail(str(error))
    except KeyboardInterrupt:
        print()
        return 130
