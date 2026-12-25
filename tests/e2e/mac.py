"""Runs in the container that plays the Mac: the real engine, or the real screen."""

import asyncio
import fcntl
import ipaddress
import os
import pty
import re
import select
import signal
import struct
import sys
import termios
import time
from contextlib import nullcontext
from pathlib import Path

from lend import control
from lend.policy.addresses import Interface

HOME, WORK, WEB = sys.argv[2:5] if sys.argv[1] == "engine" else ("", "", "")


class ContainerMac:
    """Real networks and real neighbours, with the work network playing the VPN."""

    def interfaces(self):
        found = [("lo0", "127.0.0.1/8"), ("en0", f"{HOME}/24"), ("utun9", f"{WORK}/24")]
        # The web is far away for a real Mac, so this doesn't count as its own network.
        found.append(("en9", f"{WEB}/32"))
        return [Interface(name, ipaddress.ip_interface(address)) for name, address in found]

    def sharing(self):
        return self.interfaces()[1]

    def hardware_address(self, ip):
        for line in Path("/proc/net/arp").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[0] == ip and fields[3] != "00:00:00:00:00:00":
                return fields[3]
        return None

    def network_id(self):
        return "home-router"

    def host_name(self):
        return "mac"

    def keep_awake(self):
        return nullcontext()


def screen() -> None:
    """Uses the real terminal screen as a person would, and prints what happened."""
    pid, terminal = pty.fork()
    if pid == 0:
        os.environ.update(TERM="xterm-256color", COLORTERM="truecolor", LINES="26", COLUMNS="100")
        os.execvp(sys.executable, [sys.executable, "-m", "lend"])
    fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 26, 100, 0, 0))
    os.kill(pid, signal.SIGWINCH)
    seen = b""

    def text() -> str:
        return re.sub(r"\x1b\[[\d;?]*[A-Za-z]", "", seen.decode(errors="ignore"))

    def wait(ready, what: str, seconds: float = 25) -> None:
        nonlocal seen
        until = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > until:
                print(f"FAILED waiting for {what}\n{text()[-1500:]}", flush=True)
                os.kill(pid, signal.SIGKILL)
                sys.exit(1)
            if select.select([terminal], [], [], 0.05)[0]:
                got = os.read(terminal, 65536)
                if b"\x1b[c" in got:
                    os.write(terminal, b"\x1b[?62;c")
                seen += got
        print(f"screen: {what}", flush=True)

    wait(lambda: "Share it" in text(), "asked about the VPN")
    os.write(terminal, b"y")
    wait(lambda: "Scan me" in text(), "showed the code")
    wait(lambda: "wants to connect" in text(), "a phone asked")
    words = Path("/tmp/words")
    wait(lambda: words.exists() and words.read_text() in text(), "showed the phone's own words")
    time.sleep(1)  # A yes counts only once the question has been there for a moment.
    os.write(terminal, b"y")
    wait(lambda: "in use" in text(), "showed the phone in use")
    wait(lambda: "work.test" in text(), "listed the work site")
    wait(lambda: Path("/tmp/finish").exists(), "was told to finish", 60)
    os.write(terminal, b"o")
    wait(lambda: "press o to turn on" in text(), "turned off")
    os.write(terminal, b"q")
    _, status = os.waitpid(pid, 0)
    print(f"screen: closed with {os.waitstatus_to_exitcode(status)}", flush=True)


if sys.argv[1] == "engine":
    asyncio.run(control.serve(control.folder(), ContainerMac()))
else:
    screen()
