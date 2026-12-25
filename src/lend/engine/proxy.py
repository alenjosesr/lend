"""The proxy: one port that serves approved phones' traffic, the setup page and the PAC file.

Turning something away means hanging up without an answer. A phone reads that as "this proxy
isn't working" and uses its own connection, where an error page could leave it with nothing.
"""

import asyncio
import logging
import socket
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import zip_longest

from lend.engine.body import PlainBody
from lend.engine.pac import CHECK_HOST, build_pac
from lend.engine.request import BadRequest, Request, parse_head
from lend.engine.setup import Setup, page
from lend.policy.addresses import Interface, is_blocked
from lend.policy.approval import Approvals
from lend.system.base import System

log = logging.getLogger(__name__)

_CHUNK = 256 * 1024
_NEXT_ADDRESS_SECONDS = 0.25
_RECENT = 50
_IN_USE_SECONDS = 5  # Most connections are too short to catch.

Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


@dataclass(frozen=True)
class Limits:
    total: int = 512
    per_device: int = 256
    strangers: int = 32  # Connections from devices that aren't approved, all together.
    head_bytes: int = 32768
    head_seconds: float = 10
    connect_seconds: float = 10
    idle_seconds: float = 600


@dataclass(frozen=True)
class Stats:
    connections: int
    bytes_down: int
    bytes_up: int
    in_use: list[str]


@dataclass(eq=False)
class _Link:
    """One connection from a phone, and the site it leads to."""

    ip: str
    writers: list[asyncio.StreamWriter]
    active: float
    busy: bool = False

    def drop(self) -> None:
        for writer in self.writers:
            writer.transport.abort()


async def _connect(addresses: Sequence[str], port: int) -> Streams:
    """Tries each address a moment after the last, and keeps the first that answers."""
    left, trying = list(addresses), set()
    try:
        while left or trying:
            if left:
                trying.add(asyncio.create_task(asyncio.open_connection(left.pop(0), port)))
            done, _ = await asyncio.wait(
                trying,
                timeout=_NEXT_ADDRESS_SECONDS if left else None,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for attempt in done:
                trying.discard(attempt)
                if not attempt.exception():
                    return attempt.result()
        raise ConnectionError("no address answered")
    finally:
        for attempt in trying:
            if not attempt.done():
                attempt.cancel()
            elif not attempt.cancelled() and not attempt.exception():
                attempt.result()[1].transport.abort()


class Proxy:
    def __init__(
        self,
        system: System,
        approvals: Approvals,
        setup: Setup,
        limits: Limits | None = None,
        blocked: Callable[[str, Sequence[Interface]], bool] = is_blocked,
    ) -> None:
        self._system = system
        self._approvals = approvals
        self._setup = setup
        self._limits = limits or Limits()
        self._blocked = blocked
        self._server: asyncio.Server | None = None
        self._sharing = False
        self._links: set[_Link] = set()
        self._tasks: set[asyncio.Task] = set()
        self._strangers = 0
        self._total = asyncio.Semaphore(self._limits.total)
        self._per_device: dict[str, asyncio.Semaphore] = defaultdict(
            lambda: asyncio.Semaphore(self._limits.per_device)
        )
        self._bytes: Counter[str] = Counter()
        self._active: dict[str, float] = {}  # When each phone last used a site.
        self._recent: dict[str, bool] = {}  # Site to whether it used the VPN. Oldest first.
        self.ip = ""
        self.port = 0

    # Listening

    async def start(self, ip: str, port: int) -> None:
        # The reader's limit is what bounds the size of a request head.
        self._server = await asyncio.start_server(
            self._accept, ip, port, limit=self._limits.head_bytes, backlog=512
        )
        self.ip, self.port = self._server.sockets[0].getsockname()
        self._sweeper = asyncio.create_task(self._sweep())

    async def stop(self) -> None:
        if not self._server:
            return
        self._server.close()
        self._server = None
        self._sweeper.cancel()
        self._drop(lambda _: True)
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, self._sweeper, return_exceptions=True)

    @property
    def sharing(self) -> bool:
        return self._sharing

    @sharing.setter
    def sharing(self, on: bool) -> None:
        self._sharing = on
        if not on:
            self._recent.clear()
            self._active.clear()
            self._drop(lambda _: True)

    def drop_unapproved(self) -> None:
        self._drop(lambda link: not self._approvals.allowed(link.ip))

    def _drop(self, which: Callable[[_Link], bool]) -> None:
        for link in list(self._links):
            if which(link):
                link.drop()

    async def _sweep(self) -> None:
        idle = self._limits.idle_seconds
        while True:
            await asyncio.sleep(min(30, idle / 4))
            now = time.monotonic()
            self._drop(lambda link: link.busy and now - link.active > idle)  # noqa: B023

    def stats(self) -> Stats:
        busy = [link.ip for link in self._links if link.busy]
        since = time.monotonic() - _IN_USE_SECONDS
        in_use = {*busy, *(ip for ip, when in self._active.items() if when > since)}
        return Stats(len(busy), self._bytes["down"], self._bytes["up"], sorted(in_use))

    def recent(self) -> list[tuple[str, bool]]:
        """The last sites, newest first. Only ever in memory, and forgotten when turned off."""
        return list(reversed(self._recent.items()))

    def _note(self, host: str, site: asyncio.StreamWriter) -> None:
        mine = site.get_extra_info("sockname")
        ours = mine[0].split("%")[0] if mine else ""
        vpn = any(i.is_tunnel and str(i.address.ip) == ours for i in self._system.interfaces())
        self._recent.pop(host, None)
        self._recent[host] = vpn
        if len(self._recent) > _RECENT:
            del self._recent[next(iter(self._recent))]

    # One connection

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        peer = writer.get_extra_info("peername")
        link = _Link(peer[0] if peer else "", [writer], time.monotonic())
        self._links.add(link)
        try:
            if self._sharing and link.ip:
                await self._admit(reader, writer, link)
        except asyncio.CancelledError:
            pass  # Only stop() cancels, and it is waiting for this to end.
        except (OSError, TimeoutError):
            log.debug("a connection ended early")
        except Exception as error:
            # The type only: a message could name the site.
            log.error("a connection failed: %s", type(error).__name__)
        finally:
            link.drop()
            self._links.discard(link)
            if link.busy and self._sharing:
                self._active[link.ip] = time.monotonic()
            self._tasks.discard(task)

    async def _admit(self, reader, writer, link: _Link) -> None:
        """Waits for a free place. Waiting is safe; being refused sends the phone direct."""
        if self._approvals.allowed(link.ip):
            async with self._per_device[link.ip], self._total:
                await self._serve(reader, writer, link)
        elif self._strangers < self._limits.strangers:
            self._strangers += 1
            try:
                await self._serve(reader, writer, link)
            finally:
                self._strangers -= 1

    async def _serve(self, reader, writer, link: _Link) -> None:
        try:
            async with asyncio.timeout(self._limits.head_seconds):
                request = parse_head(await reader.readuntil(b"\r\n\r\n"))
        except asyncio.IncompleteReadError:
            return
        except (asyncio.LimitOverrunError, BadRequest):
            return await self._answer(writer, "400 Bad Request")
        if request.kind == "page":
            return await self._page(request, writer, link.ip)
        # Asked again here: the place may have been free only after the phone was removed.
        if not self._approvals.allowed(link.ip) or not self._sharing:
            return
        if request.host == CHECK_HOST:
            origin = request.header("origin")
            allow = {"Access-Control-Allow-Origin": origin} if self._is_mine(origin[7:]) else {}
            return await self._answer(writer, "204 No Content", headers=allow)
        async with asyncio.timeout(self._limits.connect_seconds):
            site = await _connect(await self._look_up(request), request.port)
        link.writers.append(site[1])
        if not self._sharing or not self._approvals.allowed(link.ip):
            return  # Turned off or removed while connecting.
        link.active, link.busy = time.monotonic(), True
        self._note(request.host, site[1])
        if request.kind == "connect":
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await self._relay((reader, writer), site, link, None)
        else:
            head = request.forward_head()
            site[1].write(head)
            body = PlainBody(request)
            if b"\r\nConnection: Upgrade\r\n" in head and await self._upgraded(site[0], writer):
                body = None
            await self._relay((reader, writer), site, link, body)

    async def _upgraded(self, site: asyncio.StreamReader, phone: asyncio.StreamWriter) -> bool:
        """Passes on the site's answer. True if it agreed to become a two-way connection."""
        while True:
            head = await site.readuntil(b"\r\n\r\n")
            phone.write(head)
            status = head[9:12]
            if status == b"101" or not status.startswith(b"1"):
                return status == b"101"

    async def _look_up(self, request: Request) -> list[str]:
        """Safe addresses only, looked up once so the answer can't change before it's used."""
        found = await asyncio.get_running_loop().getaddrinfo(
            request.host, request.port, type=socket.SOCK_STREAM
        )
        interfaces = self._system.interfaces()
        addresses = dict.fromkeys(f[4][0] for f in found)
        safe = [a for a in addresses if not self._blocked(a, interfaces)]
        first = [a for a in safe if (":" in a) == (":" in safe[0])]
        second = [a for a in safe if a not in first]
        return [a for pair in zip_longest(first, second) for a in pair if a]

    # Copying

    async def _relay(
        self, phone: Streams, site: Streams, link: _Link, body: PlainBody | None
    ) -> None:
        up = asyncio.create_task(self._copy(phone[0], site[1], link, "up", body))
        down = asyncio.create_task(self._copy(site[0], phone[1], link, "down", None))
        try:
            # A plain request is over when the site has answered. A tunnel needs both sides.
            await (down if body is not None else asyncio.gather(up, down))
        finally:
            for task in (up, down):
                task.cancel()
            await asyncio.gather(up, down, return_exceptions=True)
        phone[1].close()
        await phone[1].wait_closed()

    async def _copy(self, reader, writer, link: _Link, way: str, body: PlainBody | None) -> None:
        while data := await reader.read(_CHUNK):
            if body and not body.accepts(data):
                # Another request, perhaps for another site. The phone will try again.
                return link.drop()
            link.active = time.monotonic()
            self._bytes[way] += len(data)
            writer.write(data)
            await writer.drain()
        if not body:  # A plain request already said how long it is.
            writer.write_eof()

    # Pages

    def _is_mine(self, host: str) -> bool:
        names = {f"{self.ip}:{self.port}", f"{self._system.host_name().lower()}:{self.port}"}
        return host.lower() in names

    async def _page(self, request: Request, writer, ip: str) -> None:
        host = request.header("host").lower()
        # A page elsewhere can point its own name at this computer. Answer only to our names.
        if request.method != "GET" or not self._is_mine(host):
            return
        if request.path == "/lend.pac":
            shared = self._system.sharing()
            if shared and self._approvals.allowed(ip):
                name = self._system.host_name()
                pac = build_pac(self.ip, name, self.port, shared.address.network, None)
                await self._answer(writer, "200 OK", pac, "application/x-ns-proxy-autoconfig")
        elif request.path.startswith("/s/"):
            token, _, rest = request.path.removeprefix("/s/").partition("/")
            asked = self._setup.open(token, ip, request.header("user-agent"))
            if asked and rest == "state":
                await self._answer(writer, "200 OK", asked.state)
            elif asked and not rest:
                html = page(asked, f"http://{host}")
                await self._answer(writer, "200 OK", html, "text/html; charset=utf-8")

    async def _answer(
        self, writer, status: str, body: str = "", kind: str = "text/plain", headers=None
    ) -> None:
        content = body.encode()
        lines = [f"HTTP/1.1 {status}", "Connection: close", "Cache-Control: no-store"]
        if status[:3] != "204":
            lines += [f"Content-Type: {kind}", f"Content-Length: {len(content)}"]
        lines += [f"{name}: {value}" for name, value in (headers or {}).items()]
        writer.write("\r\n".join([*lines, "", ""]).encode() + content)
        writer.close()
        async with asyncio.timeout(self._limits.head_seconds):
            await writer.wait_closed()
