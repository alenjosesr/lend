"""Answers from macOS, by asking its own tools."""

import os
import re
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ipaddress import ip_interface
from typing import Any

from lend.policy.addresses import Interface


def _run(*command: str) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout


def parse_ifconfig(text: str) -> list[Interface]:
    found, name = [], ""
    for line in text.splitlines():
        if start := re.match(r"([\w.-]+): ", line):
            name = start[1]
        elif v4 := re.match(r"\s+inet (\S+)(?: --> \S+)? netmask 0x([0-9a-f]{8})", line):
            prefix = int(v4[2], 16).bit_count()
            found.append(Interface(name, ip_interface(f"{v4[1]}/{prefix}")))
        elif v6 := re.match(r"\s+inet6 ([0-9a-f:.]+)(?:%\S+)?(?: --> \S+)? prefixlen (\d+)", line):
            found.append(Interface(name, ip_interface(f"{v6[1]}/{v6[2]}")))
    return found


def parse_arp(text: str) -> str | None:
    match = re.search(r" at ([0-9a-f]{1,2}(?::[0-9a-f]{1,2}){5}) ", text)
    return ":".join(part.zfill(2) for part in match[1].split(":")) if match else None


def parse_route(text: str) -> tuple[str | None, str | None]:
    """The interface and gateway of a route."""
    interface = re.search(r"^\s*interface: (\S+)", text, re.M)
    gateway = re.search(r"^\s*gateway: ([0-9.]+)$", text, re.M)
    return (interface[1] if interface else None, gateway[1] if gateway else None)


class MacSystem:
    """Answers are remembered briefly, because they're wanted on every connection."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[float, Any]] = {}
        self._last: list[Interface] = []
        self._router: tuple[str, str] | None = None

    def _remember(self, name: str, seconds: float, ask: Callable[[], Any]) -> Any:
        now = time.monotonic()
        when, answer = self._known.get(name, (float("-inf"), None))
        if now - when >= seconds:
            answer = ask()
            self._known[name] = (now, answer)
        return answer

    def interfaces(self) -> list[Interface]:
        return self._remember("interfaces", 1.5, self._ask_interfaces)

    def _ask_interfaces(self) -> list[Interface]:
        # There is always at least loopback, so nothing means macOS didn't answer.
        self._last = parse_ifconfig(_run("/sbin/ifconfig")) or self._last
        return self._last

    def sharing(self) -> Interface | None:
        return self._remember("sharing", 1.5, self._sharing)

    def _sharing(self) -> Interface | None:
        usable = [
            i
            for i in self.interfaces()
            if i.name.startswith("en") and i.address.version == 4 and not i.address.ip.is_link_local
        ]
        default, _ = parse_route(_run("/sbin/route", "-n", "get", "default"))
        chosen = [i for i in usable if i.name == default]
        private = [i for i in usable if i.address.ip.is_private]
        return next(iter(chosen or private), None)

    def hardware_address(self, ip: str) -> str | None:
        return parse_arp(_run("/usr/sbin/arp", "-n", ip))

    def network_id(self) -> str | None:
        """The router's hardware address."""
        return self._remember("network", 1.5, self._network_id)

    def _network_id(self) -> str | None:
        shared = self.sharing()
        if not shared:
            return None
        text = _run("/sbin/route", "-n", "get", "-ifscope", shared.name, "default")
        _, gateway = parse_route(text)
        if not gateway:
            return None
        address = self.hardware_address(gateway)
        if address:
            self._router = (gateway, address)
        elif self._router and self._router[0] == gateway:
            # macOS forgets a quiet router now and then. That isn't a change of network.
            address = self._router[1]
        return address

    def host_name(self) -> str:
        name = self._remember(
            "name", 30, lambda: _run("/usr/sbin/scutil", "--get", "LocalHostName").strip()
        )
        return f"{name or 'localhost'}.local"

    @contextmanager
    def keep_awake(self) -> Iterator[None]:
        """Stops the Mac sleeping while idle. Closing the lid still puts it to sleep."""
        try:
            process = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
        except OSError:
            yield
            return
        try:
            yield
        finally:
            process.terminate()
            process.wait()
