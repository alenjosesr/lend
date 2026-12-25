"""Runs in the containers that play the phone and the stranger. Prints one line per check."""

import hashlib
import re
import socket
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

MAC = ("mac", 8899)


def through(site: str, path: str = "/", seconds: float = 8) -> bytes:
    """Loads a page through Lend, as a phone does for a secure site. Empty if hung up on."""
    try:
        with socket.create_connection(MAC, seconds) as link:
            link.settimeout(seconds)
            link.sendall(f"CONNECT {site}:80 HTTP/1.1\r\nHost: {site}:80\r\n\r\n".encode())
            answer = link.recv(1024)
            if not answer.startswith(b"HTTP/1.1 200"):
                return b""
            link.sendall(f"GET {path} HTTP/1.0\r\nHost: {site}\r\n\r\n".encode())
            got = b"".join(iter(lambda: link.recv(1 << 18), b""))
            return got.partition(b"\r\n\r\n")[2]
    except OSError:
        return b""


def direct(site: str) -> bool:
    try:
        socket.create_connection((site, 80), 2).close()
        return True
    except OSError:
        return False


def check(what: str, passed: bool) -> None:
    print(("ok    " if passed else "FAILED ") + what, flush=True)


def page(path: str) -> str:
    ask = urllib.request.Request(f"http://mac:8899{path}", headers={"User-Agent": "iPhone"})
    try:
        with urllib.request.urlopen(ask, timeout=5) as answer:
            return answer.read().decode()
    except OSError:
        return ""


match sys.argv[1]:
    case "scan":
        words = re.search(r"\b[a-z]+-[a-z]+\b(?=<)", page(sys.argv[2]))
        print(words[0] if words else "")
    case "before":
        check("the phone can't reach the work site by itself", not direct(sys.argv[2]))
        check("nothing works before the phone is allowed", not through("work.test"))
        check("the phone's settings file isn't given out yet", not page("/lend.pac"))
    case "allowed":
        until = time.monotonic() + 20
        while not (work := through("work.test")) and time.monotonic() < until:
            time.sleep(0.2)
        check("the work site opens through the Mac", work == b"work site\n")
        check("a normal site opens through the Mac", through("web.test") == b"normal site\n")
        check("the phone gets its settings file", "FindProxyForURL" in page("/lend.pac"))
        with ThreadPoolExecutor(100) as many:
            pages = list(many.map(lambda _: through("web.test", seconds=30), range(600)))
        check("600 pages, 100 at a time, all open", pages.count(b"normal site\n") == 600)
        with ThreadPoolExecutor(3) as many:
            files = list(many.map(lambda _: through("web.test", "/big", 40), range(3)))
        right = hashlib.sha256(b"lend" * (16 << 20)).digest()
        good = all(hashlib.sha256(f).digest() == right for f in files)
        check("three 64 MB downloads at once arrive undamaged", good)
        check("the Mac itself can't be reached", not through("mac"))
        check("the Mac by its loopback address can't be reached", not through("127.0.0.1"))
        check("another device at home can't be reached", not through("stranger"))
    case "stranger":
        check("a device that wasn't allowed gets nothing", not through("work.test"))
        check("nor the settings file", not page("/lend.pac"))
    case "off":
        started = time.monotonic()
        none = not through("web.test") and not through("work.test")
        check("after turning off, nothing goes through", none)
        check("and the phone is told at once", time.monotonic() - started < 1)
