import asyncio
import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from ipaddress import ip_interface
from pathlib import Path

import pytest
from aio import async_test
from fakes import FakeSystem

from lend import control
from lend.policy.addresses import Interface


@pytest.fixture
def folder():
    # Socket paths have a short maximum length, so not pytest's own long folder names.
    path = Path(tempfile.mkdtemp(prefix="lend", dir="/tmp"))
    yield path / "lend"
    shutil.rmtree(path)


@pytest.fixture
def system():
    system = FakeSystem()
    system.shared = Interface("en0", ip_interface("127.0.0.1/8"))
    system.hardware = {"127.0.0.1": "6a:00:5e:00:53:01"}
    return system


class running:
    """An engine in this process, on a free port, with a made-up system."""

    def __init__(self, folder, system):
        self.folder, self.system = folder, system

    async def __aenter__(self):
        self.task = asyncio.create_task(control.serve(self.folder, self.system, port=0))
        while not (self.folder / "engine.sock").exists():
            await asyncio.sleep(0.01)
            assert not self.task.done()
        return self.ask

    async def ask(self, action, **values):
        return await asyncio.to_thread(control.call, self.folder, action, **values)

    async def __aexit__(self, *_):
        if not self.task.done():
            await self.ask("quit")
        await self.task


async def scan(ask):
    """Opens a new setup link, as a phone's camera would."""
    url = (await ask("token"))["url"]
    port, path = url.split(":")[2].split("/", 1)
    reader, writer = await asyncio.open_connection("127.0.0.1", int(port))
    writer.write(
        f"GET /{path} HTTP/1.1\r\nHost: my-mac.local:{port}\r\nUser-Agent: iPhone\r\n\r\n".encode()
    )
    await reader.read()
    writer.close()


async def answer(ask, allow):
    """Answers the phone that is waiting."""
    [asked] = (await ask("status"))["status"]["pending"]
    return await ask("decide", ip=asked["ip"], words=asked["words"], allow=allow)


@async_test
async def test_files_are_private(folder, system):
    async with running(folder, system):
        assert folder.stat().st_mode & 0o777 == 0o700
        assert (folder / "engine.sock").stat().st_mode & 0o777 == 0o600


@async_test
async def test_status_json(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        await scan(ask)
        status = (await ask("status"))["status"]
    assert set(status) == {
        "state", "problem", "address", "off_in_seconds",
        "phones", "pending", "bytes_down", "bytes_up",
    }  # fmt: skip
    assert status["state"] == "on"
    [asked] = status["pending"]
    assert (asked["ip"], asked["kind"], asked["state"]) == ("127.0.0.1", "iPhone", "waiting")


@async_test
async def test_allow_list_and_remove_a_phone(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        await scan(ask)
        assert (await answer(ask, True))["ok"]
        [phone] = (await ask("phones"))["phones"]
        assert phone["name"] == "iPhone"
        assert "6a:00:5e:00:53:01" in (folder / "settings.json").read_text()
        await ask("remove", hardware_address=phone["hardware_address"])
        assert (await ask("phones"))["phones"] == []


@async_test
async def test_a_phone_macos_hides_can_be_allowed_and_refused(folder, system):
    system.hardware, system.network = {}, None
    async with running(folder, system) as ask:
        await ask("on")
        for allow, names in [(True, ["iPhone"]), (False, [])]:
            await scan(ask)
            reply = await answer(ask, allow)
            assert reply == ({"ok": True, "remembered": False} if allow else {"ok": True})
            assert [p["name"] for p in (await ask("phones"))["phones"]] == names


@async_test
async def test_auto_off_choice_is_remembered(folder, system):
    async with running(folder, system) as ask:
        await ask("on", minutes=30)
        await ask("on")
        assert (await ask("status"))["status"]["off_in_seconds"] == 1800
        await ask("on", minutes=None)
        assert (await ask("status"))["status"]["off_in_seconds"] is None


@async_test
async def test_vpn_needs_a_yes(folder, system):
    system.others = [Interface("utun5", ip_interface("10.8.0.2/32"))]
    async with running(folder, system) as ask:
        reply = await ask("on")
        assert (reply["ok"], reply["needs"]) == (False, "vpn")
        assert (await ask("on", confirm_vpn=True))["ok"]
        assert (await ask("on"))["ok"]


@async_test
async def test_bad_request_gets_an_error(folder, system):
    def raw(data):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(folder / "engine.sock"))
            s.sendall(data)
            return json.loads(s.makefile().readline())

    async with running(folder, system) as ask:
        for data in (
            b"{\n",
            b"[]\n",
            b'{"do": "dance"}\n',
            b'{"do": "decide"}\n',
            b"\xff\n",
            b'{"do": "on", "minutes": "x"}\n',
        ):
            assert (await asyncio.to_thread(raw, data))["ok"] is False
        with contextlib.suppress(OSError):  # Far too long: cut off, with or without a reply.
            await asyncio.to_thread(raw, b"x" * 100_000 + b"\n")
        assert (await ask("status"))["ok"]


@async_test
async def test_dead_socket_is_replaced(folder, system):
    folder.mkdir()
    with socket.socket(socket.AF_UNIX) as dead:
        dead.bind(str(folder / "engine.sock"))
    with pytest.raises(control.NotRunning):
        control.call(folder, "status")
    task = asyncio.create_task(control.serve(folder, system, port=0))
    await asyncio.sleep(0.3)
    assert (await asyncio.to_thread(control.call, folder, "status"))["ok"]
    await asyncio.to_thread(control.call, folder, "quit")
    await task
    assert not (folder / "engine.sock").exists()


def test_second_engine_joins_the_first(folder):
    """The real thing: two commands at once start one engine between them."""
    env = {**os.environ, "LEND_FOLDER": str(folder)}
    code = (
        "from lend import control; f = control.folder(); control.ensure_running(f);"
        "print(control.call(f, 'ping')['pid'])"
    )
    both = [
        subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    try:
        first, second = (p.communicate(timeout=20)[0].strip() for p in both)
        assert first.isdigit() and first == second
        assert (folder / "engine.log").stat().st_mode & 0o777 == 0o600
    finally:
        control.call(folder, "quit")


@async_test
async def test_reachable(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        port = int((await ask("token"))["url"].split(":")[2].split("/")[0])
        assert await asyncio.to_thread(control.reachable, "127.0.0.1", port)
    with socket.create_server(("127.0.0.1", 0)) as silent:  # Like macOS holding a connection.
        port = silent.getsockname()[1]
        assert not await asyncio.to_thread(control.reachable, "127.0.0.1", port, 0.2)


@async_test
async def test_no_takes_back_an_earlier_yes(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        for allow in (True, False):
            await scan(ask)
            assert (await answer(ask, allow))["ok"]
        assert (await ask("phones"))["phones"] == []


def test_a_silent_engine_is_not_taken_for_a_stopped_one(folder, monkeypatch):
    folder.mkdir()
    monkeypatch.setattr(control, "_REPLY_SECONDS", 0.1, raising=False)
    with socket.socket(socket.AF_UNIX) as silent:
        silent.bind(str(folder / "engine.sock"))
        silent.listen()
        with pytest.raises(control.NotAnswering):
            control.call(folder, "off")


@async_test
async def test_watch_has_what_a_screen_shows(folder, system):
    async with running(folder, system) as ask:
        seen = await ask("watch")
        assert seen["status"]["state"] == "off" and seen["listening"] is None
        await ask("on")
        seen = await ask("watch")
        assert (seen["vpn"], seen["phones"], seen["recent"]) == (False, [], [])
        assert seen["listening"][0] == "127.0.0.1" and seen["listening"][1] > 0
        system.others = [Interface("utun9", ip_interface("198.51.100.7/32"))]
        assert (await ask("watch"))["vpn"] is True


@async_test
async def test_status_never_names_sites(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        assert "recent" not in json.dumps(await ask("status"))


@async_test
async def test_a_yes_counts_only_for_the_words_that_were_shown(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        await scan(ask)
        [asked] = (await ask("status"))["status"]["pending"]
        wrong = await ask("decide", ip=asked["ip"], words="other-words", allow=True)
        assert not wrong["ok"] and not (await ask("phones"))["phones"]
        right = await ask("decide", ip=asked["ip"], words=asked["words"], allow=True)
        assert right["ok"] and (await ask("phones"))["phones"]


@async_test
async def test_an_unanswered_phone_is_forgotten_when_turned_off(folder, system):
    async with running(folder, system) as ask:
        await ask("on")
        await scan(ask)
        [asked] = (await ask("status"))["status"]["pending"]
        await ask("off")
        assert (await ask("status"))["status"]["pending"] == []
        reply = await ask("decide", ip=asked["ip"], words=asked["words"], allow=True)
        assert not reply["ok"] and not (await ask("phones"))["phones"]


@async_test
async def test_an_unanswered_phone_is_forgotten_on_another_network(folder, system, monkeypatch):
    monkeypatch.setattr(control, "_TICK_SECONDS", 0.02)
    async with running(folder, system) as ask:
        await ask("on")
        await scan(ask)
        system.network = "router-2"
        await asyncio.sleep(0.2)
        assert (await ask("status"))["status"]["pending"] == []


def test_an_engine_that_cannot_be_started_is_explained(folder, monkeypatch):
    def refuse(*_, **__):
        raise OSError("no room")

    monkeypatch.setattr(control.subprocess, "Popen", refuse)
    with pytest.raises(control.CouldNotStart):
        control.ensure_running(folder)
