import asyncio
import contextlib
import logging
import os
import socket
import time
from ipaddress import ip_interface

import pytest
from aio import async_test
from fakes import FakeSystem

from lend.engine.proxy import Limits, Proxy
from lend.engine.setup import Setup
from lend.policy.addresses import Interface
from lend.policy.approval import Approvals
from lend.settings import Settings

ME = "127.0.0.1"
MB = 1024 * 1024


class Site:
    """A small server standing in for a website. `serve(reader, writer)` is the behaviour."""

    def __init__(self, serve):
        self.serve, self.visits = serve, 0

    async def __aenter__(self):
        async def handle(reader, writer):
            self.visits += 1
            with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
                await self.serve(reader, writer)
            writer.close()

        self.server = await asyncio.start_server(handle, ME, 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        self.server.close()


@contextlib.asynccontextmanager
async def lend(approved=True, limits=None, **options):
    system = FakeSystem()
    system.hardware = {ME: "6a:00:5e:00:53:01"}
    approvals = Approvals(system, Settings(), system.clock, lambda _: None)
    if approved:
        approvals.approve(ME, "iPhone")
    setup = Setup(system.clock)
    options.setdefault("blocked", lambda *_: False)
    proxy = Proxy(system, approvals, setup, limits or Limits(), **options)
    proxy.approvals, proxy.setup = approvals, setup
    await proxy.start(ME, 0)
    proxy.sharing = True
    try:
        yield proxy
    finally:
        await proxy.stop()


opened = []  # Python closes a connection nobody refers to, so tests must hold on to theirs.


async def send(proxy, data):
    reader, writer = await asyncio.open_connection(ME, proxy.port)
    opened.append(writer)
    writer.write(data)
    return reader, writer


async def connect(proxy, port, host=ME):
    reader, writer = await send(proxy, f"CONNECT {host}:{port} HTTP/1.1\r\n\r\n".encode())
    assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")
    return reader, writer


async def everything(reader):
    """All that arrives until the connection ends, however it ends."""
    got = b""
    with contextlib.suppress(ConnectionError):
        while data := await reader.read(65536):
            got += data
    return got


def get(path, proxy, host=None):
    return f"GET {path} HTTP/1.1\r\nHost: {host or f'{ME}:{proxy.port}'}\r\n\r\n".encode()


async def echo(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()


@async_test
async def test_connect_copies_both_ways():
    data = os.urandom(5 * MB)
    async with lend() as proxy, Site(echo) as site:
        reader, writer = await connect(proxy, site.port)

        async def upload():
            writer.write(data)
            await writer.drain()
            writer.write_eof()

        _, got = await asyncio.gather(upload(), everything(reader))
        assert got == data
        stats = proxy.stats()
        assert (stats.bytes_up, stats.bytes_down) == (len(data), len(data))


@async_test
async def test_plain_request_with_a_body():
    seen = []

    async def serve(reader, writer):
        seen.append(await reader.readuntil(b"\r\n\r\n") + await reader.readexactly(5))
        writer.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nhi")

    async with lend() as proxy, Site(serve) as site:
        head = (
            f"POST http://{ME}:{site.port}/a HTTP/1.1\r\nHost: x\r\n"
            "Proxy-Connection: keep-alive\r\nContent-Length: 5\r\n\r\nhello"
        )
        reader, _ = await send(proxy, head.encode())
        assert (await everything(reader)).endswith(b"\r\n\r\nhi")
    assert seen[0].startswith(b"POST /a HTTP/1.1\r\n") and seen[0].endswith(b"hello")
    assert b"Proxy-" not in seen[0]


@async_test
async def test_second_request_is_not_sent_to_the_first_site():
    seen = bytearray()

    async def serve(reader, writer):  # Ignores "Connection: close" and keeps the connection.
        seen.extend(await reader.readuntil(b"\r\n\r\n"))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi")
        seen.extend(await reader.read(1000))

    async with lend() as proxy, Site(serve) as site:
        reader, writer = await send(
            proxy, f"GET http://{ME}:{site.port}/ HTTP/1.1\r\n\r\n".encode()
        )
        await reader.readuntil(b"\r\n\r\nhi")
        writer.write(b"GET http://other.example/private HTTP/1.1\r\n\r\n")
        assert await everything(reader) == b""
    assert b"private" not in seen


@async_test
async def test_websocket():
    async def serve(reader, writer):
        assert b"upgrade: websocket" in await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")
        await echo(reader, writer)

    async with lend() as proxy, Site(serve) as site:
        reader, writer = await send(
            proxy,
            f"GET http://{ME}:{site.port}/ HTTP/1.1\r\n"
            "Connection: Upgrade\r\nupgrade: websocket\r\n\r\n".encode(),
        )
        await reader.readuntil(b"\r\n\r\n")
        for word in (b"one", b"two"):
            writer.write(word)
            assert await reader.readexactly(3) == word
        writer.close()


@async_test
async def test_half_close():
    async def serve(reader, writer):
        asked = await reader.read()  # Waits for the phone to finish before answering.
        await asyncio.sleep(0.1)
        writer.write(asked * 1000)

    async with lend() as proxy, Site(serve) as site:
        reader, writer = await connect(proxy, site.port)
        writer.write(b"question")
        writer.write_eof()
        assert await everything(reader) == b"question" * 1000


async def assert_hung_up(proxy, data):
    start = time.monotonic()
    reader, _ = await send(proxy, data)
    assert await everything(reader) == b""
    assert time.monotonic() - start < 0.5


@async_test
async def test_unapproved_is_hung_up_on():
    async with lend(approved=False) as proxy, Site(echo) as site:
        await assert_hung_up(proxy, f"CONNECT {ME}:{site.port} HTTP/1.1\r\n\r\n".encode())
        await assert_hung_up(proxy, f"GET http://{ME}:{site.port}/ HTTP/1.1\r\n\r\n".encode())
        await assert_hung_up(proxy, b"GET http://check.lend.invalid/ HTTP/1.1\r\n\r\n")
        assert site.visits == 0


@async_test
async def test_off_hangs_up_but_port_stays_open():
    async with lend() as proxy, Site(echo) as site:
        reader, _ = await connect(proxy, site.port)
        proxy.sharing = False
        assert await everything(reader) == b""  # What was open is closed too.
        await assert_hung_up(proxy, f"CONNECT {ME}:{site.port} HTTP/1.1\r\n\r\n".encode())
        assert site.visits == 1


@async_test
async def test_removed_phone_is_cut_off():
    async with lend() as proxy, Site(echo) as site:
        reader, _ = await connect(proxy, site.port)
        proxy.approvals.remove("6a:00:5e:00:53:01")
        proxy.drop_unapproved()
        assert await everything(reader) == b""


@async_test
async def test_blocked_address_is_hung_up_on():
    from lend.policy.addresses import is_blocked

    async with lend(blocked=is_blocked) as proxy, Site(echo) as site:
        for host in (ME, "localhost", "[::ffff:127.0.0.1]", "2130706433", "0x7f.1"):
            await assert_hung_up(proxy, f"CONNECT {host}:{site.port} HTTP/1.1\r\n\r\n".encode())
        assert site.visits == 0


def answer_lookups(monkeypatch, *answers):
    """Makes each lookup give the next of `answers`. Returns the names asked for."""
    asked, left = [], list(answers)

    async def lookup(self, host, port, **_):
        asked.append(host)
        return [
            (socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port))
            for a in left.pop(0)
        ]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", lookup)
    return asked


@async_test
async def test_name_is_looked_up_once(monkeypatch):
    async with lend(blocked=lambda a, _: a != ME) as proxy, Site(echo) as site:
        asked = answer_lookups(monkeypatch, ["192.0.2.77", ME], ["192.0.2.77"])
        await connect(proxy, site.port, "example.com")
        assert asked == ["example.com"]


@async_test
async def test_falls_back_to_second_address(monkeypatch):
    real = asyncio.open_connection

    async def open_connection(host, port, **options):
        if host == "2001:db8::1":
            await asyncio.sleep(60)
        return await real(host, port, **options)

    async with lend() as proxy, Site(echo) as site:
        reader, writer = await real(ME, proxy.port)
        monkeypatch.setattr(asyncio, "open_connection", open_connection)
        answer_lookups(monkeypatch, ["2001:db8::1", ME])
        writer.write(f"CONNECT example.com:{site.port} HTTP/1.1\r\n\r\n".encode())
        async with asyncio.timeout(1):
            assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")


@async_test
async def test_unreachable_site_is_hung_up_on():
    async with lend() as proxy:
        with socket.socket() as unused:
            unused.bind((ME, 0))
            closed = unused.getsockname()[1]
        await assert_hung_up(proxy, f"CONNECT {ME}:{closed} HTTP/1.1\r\n\r\n".encode())
        reader, _ = await send(proxy, b"CONNECT nowhere.invalid:443 HTTP/1.1\r\n\r\n")
        assert await everything(reader) == b""


@pytest.mark.parametrize("head", [b"nonsense\r\n\r\n", b"GET / HTTP/1.1\r\nX: " + b"a" * 40_000])
@async_test
async def test_malformed_gets_400(head):
    async with lend() as proxy:
        reader, _ = await send(proxy, head)
        assert (await everything(reader)).startswith(b"HTTP/1.1 400 ")


@async_test
async def test_slow_header_is_dropped():
    async with lend(limits=Limits(head_seconds=0.2)) as proxy:
        reader, _ = await send(proxy, b"CONNECT exam")
        async with asyncio.timeout(1):
            assert await everything(reader) == b""


@async_test
async def test_idle_connection_is_dropped():
    async with lend(limits=Limits(idle_seconds=0.3)) as proxy, Site(echo) as site:
        reader, _ = await connect(proxy, site.port)
        async with asyncio.timeout(2):
            assert await everything(reader) == b""


@async_test
async def test_limit_makes_connections_wait():
    async with lend(limits=Limits(per_device=2)) as proxy, Site(echo) as site:
        first = await connect(proxy, site.port)
        await connect(proxy, site.port)
        reader, writer = await send(proxy, f"CONNECT {ME}:{site.port} HTTP/1.1\r\n\r\n".encode())
        waiting = asyncio.create_task(reader.readuntil(b"\r\n\r\n"))
        await asyncio.sleep(0.3)
        assert not waiting.done() and site.visits == 2
        first[1].close()
        assert (await waiting).startswith(b"HTTP/1.1 200")


@async_test
async def test_strangers_cannot_use_up_the_places():
    async with lend(limits=Limits(total=2, strangers=3)) as proxy, Site(echo) as site:
        stranger = proxy.approvals.allowed
        proxy.approvals.allowed = lambda ip: False
        held = [await asyncio.open_connection(ME, proxy.port) for _ in range(5)]
        await asyncio.sleep(0.1)
        assert [r.at_eof() for r, _ in held] == [False] * 3 + [True] * 2
        proxy.approvals.allowed = stranger
        await connect(proxy, site.port)


@async_test
async def test_slow_reader_does_not_fill_memory():
    sent = 0

    async def serve(reader, writer):
        nonlocal sent
        for _ in range(200):
            writer.write(bytes(MB))
            await writer.drain()
            sent += 1

    async with lend() as proxy, Site(serve) as site:
        await connect(proxy, site.port)  # Never reads.
        await asyncio.sleep(1)
        assert 0 < sent < 20
        assert proxy.stats().connections == 1


@async_test
async def test_wrong_host_header_on_pages():
    async with lend() as proxy:
        await assert_hung_up(proxy, get("/lend.pac", proxy, "evil.example"))
        await assert_hung_up(proxy, get(f"/s/{proxy.setup.new_token()}", proxy, "evil.example"))
        assert proxy.setup.pending() == []


@async_test
async def test_pac_only_for_approved():
    async with lend(approved=False) as proxy:
        await assert_hung_up(proxy, get("/lend.pac", proxy))
    async with lend() as proxy:
        reader, _ = await send(proxy, get("/lend.pac", proxy))
        head, _, body = (await everything(reader)).partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200 ")
    assert b"Content-Type: application/x-ns-proxy-autoconfig" in head
    assert b"Cache-Control: no-store" in head
    assert f"PROXY {ME}:{proxy.port}; PROXY my-mac.local:{proxy.port}; DIRECT".encode() in body


@async_test
async def test_setup_page_and_its_state():
    async with lend(approved=False) as proxy:
        path = f"/s/{proxy.setup.new_token()}"
        name = f"My-Mac.local:{proxy.port}"
        reader, _ = await send(proxy, get(path, proxy, name))
        html = (await everything(reader)).decode()
        [asked] = proxy.setup.pending()
        assert asked.words in html
        assert f"http://my-mac.local:{proxy.port}/lend.pac" in html
        for state in ("waiting", "allowed"):
            reader, _ = await send(proxy, get(path + "/state", proxy))
            assert (await everything(reader)).endswith(b"\r\n\r\n" + state.encode())
            proxy.setup.decide(ME, True)
        await assert_hung_up(proxy, get("/s/wrong", proxy))
        await assert_hung_up(proxy, get("/", proxy))


@async_test
async def test_check_page(monkeypatch):
    async with lend() as proxy:
        asked = answer_lookups(monkeypatch)
        mine = f"http://{ME}:{proxy.port}"
        for origin, allowed in [(mine, True), ("http://evil.example", False)]:
            reader, _ = await send(
                proxy,
                f"GET http://check.lend.invalid/ HTTP/1.1\r\nOrigin: {origin}\r\n\r\n".encode(),
            )
            got = (await everything(reader)).decode()
            assert got.startswith("HTTP/1.1 204 ")
            assert (f"Access-Control-Allow-Origin: {mine}\r\n" in got) is allowed
        assert asked == []


@async_test
async def test_no_site_names_in_logs(caplog):
    caplog.set_level(logging.DEBUG)
    async with lend() as proxy, Site(echo) as site:
        await connect(proxy, site.port, "localhost")
        reader, _ = await send(proxy, b"CONNECT secret-site.invalid:443 HTTP/1.1\r\n\r\n")
        await everything(reader)
        reader, _ = await send(proxy, b"GET http://secret-site.invalid/\x00 HTTP/1.1\r\n\r\n")
        await everything(reader)
    assert "secret-site" not in caplog.text and "localhost" not in caplog.text


@async_test
async def test_stats_show_who_is_connected():
    async with lend() as proxy, Site(echo) as site:
        await connect(proxy, site.port)
        stats = proxy.stats()
        assert (stats.connections, stats.in_use) == (1, [ME])


async def refuse_then_listen(seen, reader, writer):
    """Answers a request and keeps the connection, recording whatever else arrives."""
    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi")
    seen.extend(await reader.read(1000))


@async_test
async def test_second_request_after_a_declined_upgrade():
    seen = bytearray()

    async def serve(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        await refuse_then_listen(seen, reader, writer)

    async with lend() as proxy, Site(serve) as site:
        ask = f"GET http://{ME}:{site.port}/ HTTP/1.1\r\nConnection: Upgrade\r\nUpgrade: x\r\n\r\n"
        reader, writer = await send(proxy, ask.encode())
        await reader.readuntil(b"\r\n\r\nhi")
        writer.write(b"GET http://other.example/private HTTP/1.1\r\n\r\n")
        assert await everything(reader) == b""
    assert seen == b""


@async_test
async def test_second_request_after_a_chunked_upload():
    seen, body = bytearray(), b"5;x=1\r\nhello\r\nA\r\n0123456789\r\n0\r\nTrailer: 1\r\n\r\n"

    async def serve(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        assert await reader.readexactly(len(body)) == body
        await refuse_then_listen(seen, reader, writer)

    async with lend() as proxy, Site(serve) as site:
        ask = f"POST http://{ME}:{site.port}/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"
        reader, writer = await send(proxy, ask.encode())
        for i in range(len(body)):  # In the smallest pieces, to split it everywhere.
            writer.write(body[i : i + 1])
            await asyncio.sleep(0)
        await reader.readuntil(b"\r\n\r\nhi")
        writer.write(b"GET http://other.example/private HTTP/1.1\r\n\r\n")
        assert await everything(reader) == b""
    assert seen == b""


@async_test
async def test_nothing_is_sent_if_turned_off_while_connecting(monkeypatch):
    real, seen = asyncio.open_connection, bytearray()

    async def serve(reader, writer):
        seen.extend(await reader.read(1000))

    async with lend() as proxy, Site(serve) as site:

        async def open_connection(host, port, **options):
            streams = await real(host, port, **options)
            if port == site.port:
                proxy.sharing = False
            return streams

        monkeypatch.setattr(asyncio, "open_connection", open_connection)
        reader, _ = await send(proxy, f"GET http://{ME}:{site.port}/ HTTP/1.1\r\n\r\n".encode())
        assert await everything(reader) == b""
        await asyncio.sleep(0.05)
    assert seen == b""


@async_test
async def test_recent_sites_say_whether_they_used_the_vpn():
    async with lend() as proxy, Site(echo) as site:
        await connect(proxy, site.port)
        assert proxy.recent() == [(ME, False)]
        proxy._system.others = [Interface("utun9", ip_interface(f"{ME}/32"))]
        await connect(proxy, site.port, "localhost")
        await connect(proxy, site.port)
        assert proxy.recent() == [(ME, True), ("localhost", True)]  # Newest first, once each.
        proxy.sharing = False
        assert proxy.recent() == []


@async_test
async def test_only_fifty_recent_sites_are_kept(monkeypatch):
    async with lend() as proxy, Site(echo) as site:

        async def look_up(request):
            return [ME]

        monkeypatch.setattr(proxy, "_look_up", look_up)
        for number in range(55):
            await connect(proxy, site.port, f"site{number}.example")
        recent = proxy.recent()
        assert len(recent) == 50 and recent[0] == ("site54.example", False)


@async_test
async def test_a_phone_is_in_use_for_a_moment_after_a_short_connection(monkeypatch):
    async with lend() as proxy, Site(echo) as site:
        reader, writer = await connect(proxy, site.port)
        writer.write_eof()
        await everything(reader)
        while proxy.stats().connections:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
        assert proxy.stats().in_use == [ME]
        later = time.monotonic() + 6
        monkeypatch.setattr("lend.engine.proxy.time.monotonic", lambda: later)
        assert proxy.stats().in_use == []
        monkeypatch.undo()
        proxy.sharing = False
        assert proxy.stats().in_use == []
