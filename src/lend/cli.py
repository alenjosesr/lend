"""The `lend` command."""

import argparse
import json
import os
import sys
import time
from urllib.parse import SplitResult, urlsplit

import segno

from lend import __version__, control

CHOICES = {"30m": 30, "2h": 120, "8h": 480, "always": None}

_NO_PHONE_YET_SECONDS = 60
_LINK_SECONDS = 300


def _is_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _yes(question: str) -> bool:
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
    seconds = status["off_in_seconds"]
    if seconds is None:
        return "Stays on until you turn it off."
    hours, minutes = divmod(seconds // 60, 60)
    if not hours and not minutes:
        return "Turns off in less than a minute."
    return "Turns off in " + (f"{hours}h {minutes}m." if hours else f"{minutes}m.")


def _size(count: int) -> str:
    return f"{count / 1e9:.1f} GB" if count >= 1e9 else f"{count / 1e6:.1f} MB"


def _describe(status: dict) -> str:
    if status["state"] == "off":
        return "Lend is off."
    if status["state"] == "problem":
        return f"Lend is waiting. {status['problem']}"
    return f"{_green('Lend is on.')} {_time_left(status)}"


def qr(text: str) -> list[str]:
    """Two rows of squares per line, always black on white so a camera can read it.

    The colours are numbered because terminal themes change the named ones.
    """
    rows = [list(row) for row in segno.make(text, error="l").matrix_iter(border=3)]
    if len(rows) % 2:
        rows.append([0] * len(rows[0]))
    lines = []
    for top, bottom in zip(rows[::2], rows[1::2], strict=True):
        squares = "".join(" ▄▀█"[2 * bool(a) + bool(b)] for a, b in zip(top, bottom, strict=True))
        lines.append(f"\x1b[38;5;16;48;5;231m{squares}\x1b[0m")
    return lines


def _turn_on(choice: str | None) -> int:
    values = {} if choice is None else {"minutes": CHOICES[choice]}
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
    print("\n".join(qr(link["url"])))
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
            reply = _try("decide", ip=phone["ip"], allow=allow)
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
            print(f"Down {_size(status['bytes_down'])}, up {_size(status['bytes_up'])}.")
    return 3 if status["state"] == "off" else 0


def _off() -> int:
    _ask("off")
    print("Lend is off. If pages are slow on your phone, set Configure Proxy to Off.")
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
    try:
        match given.command:
            case None:
                return _turn_on(given.choice)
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
