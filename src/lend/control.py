"""The local socket between the command and the engine, and starting the engine.

Each side sends one JSON object per line. Only this computer's user can open the socket.
"""

import asyncio
import contextlib
import fcntl
import json
import logging
import logging.handlers
import os
import resource
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

from lend import settings as stored
from lend.engine.proxy import Proxy
from lend.engine.service import PORT, Engine, Problem, VpnNotConfirmed
from lend.engine.setup import Setup
from lend.policy.approval import Approvals
from lend.settings import Settings
from lend.system.base import System

log = logging.getLogger(__name__)

_TICK_SECONDS = 2
_REPLY_SECONDS = 20


class NotRunning(Exception):
    pass


class NotAnswering(Exception):
    """There is an engine, but it gave no reply. It may still be sharing."""


class CouldNotStart(Exception):
    pass


def folder() -> Path:
    return Path(os.environ.get("LEND_FOLDER") or stored.FOLDER)


def _clock() -> float:
    # Counts time spent asleep, unlike time.monotonic() on a Mac.
    return time.clock_gettime(time.CLOCK_MONOTONIC)


# The command's side


def call(folder: Path, action: str, **values: Any) -> dict:
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(_REPLY_SECONDS)
        try:
            connection.connect(str(folder / "engine.sock"))
            connection.sendall(json.dumps({"do": action, **values}).encode() + b"\n")
            with connection.makefile() as replies:
                return json.loads(replies.readline())
        except (FileNotFoundError, ConnectionRefusedError) as error:
            raise NotRunning from error
        except (OSError, ValueError) as error:
            raise NotAnswering from error


def reachable(ip: str, port: int, seconds: float = 2) -> bool:
    """Whether Lend answers on its own address. The macOS firewall can keep phones waiting."""
    try:
        with socket.create_connection((ip, port), seconds) as connection:
            connection.settimeout(seconds)
            connection.sendall(b"GET / HTTP/1.1\r\n\r\n")
            connection.recv(1)  # Lend hangs up on this.
            return True
    except ConnectionResetError:
        return True
    except OSError:
        return False


def ensure_running(folder: Path) -> None:
    """Starts the engine in the background if there isn't one."""
    process, deadline = None, time.monotonic() + 10
    while time.monotonic() < deadline:
        with contextlib.suppress(NotRunning, NotAnswering):
            call(folder, "ping")
            return
        # One that has exited lost a race with another command, or with an engine shutting down.
        if process is None or process.poll() is not None:
            try:
                process = subprocess.Popen(
                    [sys.executable, "-m", "lend", "engine"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    cwd="/",
                    start_new_session=True,
                )
            except OSError as error:
                raise CouldNotStart(f"Lend couldn't start: {error.strerror or error}") from error
        time.sleep(0.1)
    raise CouldNotStart(f"Lend couldn't start. Details are in {folder / 'engine.log'}")


# The engine's side


class _Control:
    def __init__(self, folder: Path, system: System, port: int) -> None:
        path = folder / "settings.json"
        self.system = system
        self.settings: Settings = stored.load(path)
        self.save = lambda _=None: stored.save(self.settings, path)
        self.approvals = Approvals(system, self.settings, _clock, self.save)
        self.setup = Setup(_clock)
        self.proxy = Proxy(system, self.approvals, self.setup)
        self.engine = Engine(
            system, self.settings, _clock, self.proxy, self.approvals, self.setup, port
        )
        self.finished = asyncio.Event()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError):
            try:
                request = json.loads(await reader.readline())
                action = getattr(self, f"do_{request.pop('do')}")
                reply = {"ok": True, **(await action(**request) or {})}
            except VpnNotConfirmed as problem:
                reply = {"ok": False, "needs": "vpn", "error": str(problem)}
            except Problem as problem:
                reply = {"ok": False, "error": str(problem)}
            except (ValueError, TypeError, KeyError, AttributeError):
                reply = {"ok": False, "error": "Lend didn't understand that request."}
            except Exception as error:
                log.error("a request failed: %s", type(error).__name__)
                reply = {"ok": False, "error": "Something went wrong. Try again."}
            writer.write(json.dumps(reply).encode() + b"\n")
            await writer.drain()
        writer.close()

    async def do_ping(self) -> dict:
        return {"pid": os.getpid()}

    async def do_status(self) -> dict:
        return {"status": asdict(self.engine.status())}

    async def do_watch(self) -> dict:
        """Everything a screen shows. Kept apart from status, which scripts may write down."""
        await self.engine.look()
        status = self.engine.status()
        on = status.state == "on"
        return {
            "status": asdict(status),
            "phones": [asdict(p) for p in self.approvals.phones()],
            "recent": self.proxy.recent(),
            "vpn": self.engine.vpn_is_up(),
            "listening": [self.proxy.ip, self.proxy.port] if on else None,
        }

    async def do_on(self, confirm_vpn: bool = False, **choice: int | None) -> None:
        if choice:
            minutes = choice.pop("minutes")
            if choice or not (minutes is None or (type(minutes) is int and minutes > 0)):
                raise ValueError("minutes")
            self.settings.auto_off_minutes = minutes
            self.save()
        if confirm_vpn is True:
            self.settings.vpn_confirmed = True
            self.save()
        await self.engine.turn_on()
        log.info("on")

    async def do_off(self) -> None:
        await self.engine.turn_off()
        log.info("off")

    async def do_quit(self) -> None:
        self.finished.set()

    async def do_token(self) -> dict:
        path = f"/s/{self.setup.new_token()}"
        return {
            "url": self.engine.address() + path,
            "ip_url": f"http://{self.proxy.ip}:{self.proxy.port}{path}",
        }

    async def do_decide(self, ip: str, words: str, allow: bool) -> dict | None:
        # The words are part of the answer: a newer request from the same address needs its own.
        asked = next((p for p in self.setup.pending() if (p.ip, p.words) == (ip, words)), None)
        if not asked:
            raise Problem("That phone is no longer waiting. Scan the code again.")
        if allow is True:
            remembered = self.approvals.approve(ip, asked.kind)
            self.setup.decide(ip, True)
            return {"remembered": remembered}
        self.setup.decide(ip, False)
        for known_as in (ip, self.system.hardware_address(ip)):
            if known_as:
                await self.do_remove(known_as)  # A "no" also takes back an earlier "yes".

    async def do_phones(self) -> dict:
        return {"phones": [asdict(p) for p in self.approvals.phones()]}

    async def do_remove(self, hardware_address: str) -> None:
        self.approvals.remove(hardware_address)
        self.proxy.drop_unapproved()

    async def keep_up(self) -> None:
        while True:
            await asyncio.sleep(_TICK_SECONDS)
            try:
                await self.engine.tick()
            except Exception as error:
                log.error("keeping up failed: %s", type(error).__name__)


async def serve(folder: Path, system: System, port: int = PORT) -> None:
    """Runs the engine until it's told to quit. Does nothing if another one is running."""
    stored.private_folder(folder)
    with open(folder / "engine.lock", "w") as lock:  # noqa: ASYNC230
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        path = folder / "engine.sock"
        path.unlink(missing_ok=True)  # Left by an engine that crashed: we hold the lock.
        control = _Control(folder, system, port)
        # Private from the moment it exists.
        before = os.umask(0o177)
        try:
            server = await asyncio.start_unix_server(control.handle, path)
        finally:
            os.umask(before)
        loop = asyncio.get_running_loop()
        with contextlib.suppress(ValueError, RuntimeError):  # Only the main thread may do this.
            loop.add_signal_handler(signal.SIGTERM, control.finished.set)
        keeping_up = asyncio.create_task(control.keep_up())
        try:
            await control.finished.wait()
        finally:
            keeping_up.cancel()
            await control.engine.quit()
            server.close()
            path.unlink(missing_ok=True)


def run_engine() -> None:
    """The background process."""
    from lend.system.macos import MacSystem

    os.umask(0o077)
    place = folder()
    stored.private_folder(place)
    handler = logging.handlers.RotatingFileHandler(
        place / "engine.log", maxBytes=500_000, backupCount=1
    )
    logging.basicConfig(
        handlers=[handler], level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    # Every connection needs two files, and a Mac allows only 256 unless asked.
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    wanted = 4096 if most == resource.RLIM_INFINITY else min(4096, most)
    resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, most))

    async def main() -> None:
        # Looking up a name holds a thread, and pages ask for many at once.
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(64))
        await serve(place, MacSystem())

    try:
        asyncio.run(main())
    except Exception as error:
        log.error("the engine stopped: %s", type(error).__name__)
        raise
