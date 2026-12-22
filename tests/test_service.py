import asyncio
import contextlib
import errno
import threading
from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_interface

import pytest
from aio import async_test
from fakes import FakeSystem

from lend.engine.service import Engine, NoNetwork, PortInUse, VpnNotConfirmed
from lend.engine.setup import Setup
from lend.policy.addresses import Interface
from lend.policy.approval import Approvals
from lend.settings import Settings


class FakeProxy:
    """Records what the engine asks for. The real one is covered by test_proxy."""

    def __init__(self):
        self.ip, self.sharing, self.error, self.dropped = None, False, None, 0

    async def start(self, ip, port):
        if self.error:
            raise self.error
        self.ip, self.port = ip, port

    async def stop(self):
        self.ip = None

    def drop_unapproved(self):
        self.dropped += 1

    def stats(self):
        from lend.engine.proxy import Stats

        return Stats(1, 20, 10, ["192.0.2.77"])


@pytest.fixture
def system():
    system = FakeSystem()
    system.hardware = {"192.0.2.77": "6a:00:5e:00:53:01"}
    return system


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def proxy():
    return FakeProxy()


@pytest.fixture
def engine(system, settings, proxy):
    approvals = Approvals(system, settings, system.clock, lambda _: None)
    return Engine(system, settings, system.clock, proxy, approvals, Setup(system.clock))


@async_test
async def test_on(engine, proxy):
    assert engine.status().state == "off"
    await engine.turn_on()
    engine.approvals.approve("192.0.2.77", "iPhone")
    status = engine.status()
    assert (status.state, status.address) == ("on", "http://my-mac.local:8899")
    assert (status.off_in_seconds, status.phones) == (7200, ["iPhone"])
    assert (status.bytes_down, status.bytes_up) == (20, 10)
    assert (proxy.ip, proxy.port, proxy.sharing) == ("192.0.2.10", 8899, True)


@async_test
async def test_auto_off(engine, system, proxy):
    await engine.turn_on()
    system.clock.advance(7199)
    await engine.tick()
    assert engine.status().state == "on"
    system.clock.advance(1)
    await engine.tick()
    assert engine.status().state == "off"
    assert proxy.ip and not proxy.sharing  # Still listening, to hang up on the phone.


@async_test
async def test_auto_off_never(engine, system, settings):
    settings.auto_off_minutes = None
    await engine.turn_on()
    system.clock.advance(360_000)
    await engine.tick()
    assert (engine.status().state, engine.status().off_in_seconds) == ("on", None)


@async_test
async def test_mac_changes_address(engine, system, proxy):
    await engine.turn_on()
    system.shared = Interface("en0", ip_interface("192.0.2.20/24"))
    await engine.tick()
    assert (proxy.ip, proxy.sharing, engine.status().state) == ("192.0.2.20", True, "on")


@async_test
async def test_another_network_with_the_same_address(engine, system, proxy):
    await engine.turn_on()
    engine.approvals.approve("192.0.2.77", "iPhone")
    assert engine.approvals.allowed("192.0.2.77")
    system.network, proxy.dropped = "router-2", 0
    await engine.tick()
    assert not engine.approvals.allowed("192.0.2.77") and proxy.dropped == 1


@async_test
async def test_wifi_lost_and_back(engine, system, proxy):
    await engine.turn_on()
    wifi, system.shared = system.shared, None
    await engine.tick()
    status = engine.status()
    assert (status.state, status.problem) == ("problem", "This Mac isn't on Wi-Fi or Ethernet.")
    assert proxy.ip is None
    system.shared = wifi
    await engine.tick()
    assert (engine.status().state, proxy.ip) == ("on", "192.0.2.10")


@async_test
async def test_no_network_at_the_start(engine, system):
    system.shared = None
    with pytest.raises(NoNetwork, match="This Mac isn't on Wi-Fi or Ethernet."):
        await engine.turn_on()
    assert (engine.status().state, system.awake) == ("off", 0)


@async_test
async def test_port_in_use(engine, system, proxy):
    proxy.error = OSError(errno.EADDRINUSE, "in use")
    with pytest.raises(PortInUse) as error:
        await engine.turn_on()
    assert str(error.value) == "Port 8899 is used by another program. Close it and try again."
    assert (engine.status().state, system.awake) == ("off", 0)


@async_test
async def test_awake_only_while_on(engine, system):
    await engine.turn_on()
    await engine.turn_on()
    assert system.awake == 1
    await engine.turn_off()
    assert system.awake == 0


@async_test
async def test_a_vpn_must_be_confirmed_once(engine, system, settings, proxy):
    system.others = [Interface("utun5", ip_interface("10.8.0.2/32"))]
    with pytest.raises(VpnNotConfirmed):
        await engine.turn_on()
    assert engine.status().state == "off" and proxy.ip is None
    settings.vpn_confirmed = True
    await engine.turn_on()
    assert engine.status().state == "on"


@async_test
async def test_a_tunnel_without_ipv4_is_not_a_vpn(engine, system):
    system.others = [Interface("utun0", ip_interface("fe80::2/64"))]
    await engine.turn_on()


@async_test
async def test_quit_closes_the_port(system, settings):
    from lend.engine.proxy import Proxy

    system.shared = Interface("en0", ip_interface("127.0.0.1/8"))
    approvals = Approvals(system, settings, system.clock, lambda _: None)
    setup = Setup(system.clock)
    proxy = Proxy(system, approvals, setup)
    engine = Engine(system, settings, system.clock, proxy, approvals, setup, port=0)
    await engine.turn_on()
    port = proxy.port
    _, writer = await asyncio.open_connection("127.0.0.1", port)
    await engine.turn_off()
    _, again = await asyncio.open_connection("127.0.0.1", port)
    await engine.quit()
    with pytest.raises(ConnectionRefusedError):
        await asyncio.open_connection("127.0.0.1", port)
    for w in (writer, again):
        w.close()
        with contextlib.suppress(ConnectionError):
            await w.wait_closed()


@async_test
async def test_port_opens_again_after_the_network_was_lost_while_off(engine, system, proxy):
    await engine.turn_on()
    await engine.turn_off()
    wifi, system.shared = system.shared, None
    await engine.tick()
    assert proxy.ip is None
    system.shared = wifi
    await engine.tick()
    assert proxy.ip == "192.0.2.10" and not proxy.sharing
    assert engine.status().state == "off"


@async_test
async def test_off_works_at_once_while_macos_is_slow(engine, system, proxy):
    await engine.turn_on()
    answer = threading.Event()
    system.sharing = lambda: answer.wait(5) and system.shared
    tick = asyncio.create_task(engine.tick())
    await asyncio.sleep(0.05)
    off = asyncio.create_task(engine.turn_off())
    await asyncio.sleep(0.05)
    sharing = proxy.sharing
    answer.set()
    await asyncio.gather(tick, off)
    assert not sharing and engine.status().state == "off"


@async_test
async def test_stuck_name_lookups_do_not_hold_up_the_engine(engine):
    stuck = threading.Event()
    with ThreadPoolExecutor(1) as lookups:
        asyncio.get_running_loop().set_default_executor(lookups)
        lookups.submit(stuck.wait, 6)
        try:
            async with asyncio.timeout(1):
                await engine.turn_on()
        finally:
            stuck.set()


@pytest.mark.parametrize("ends", ["off", "auto-off", "network", "address", "sleep"])
@async_test
async def test_session_approval_ends(engine, system, proxy, ends):
    system.hardware, system.network = {}, None
    await engine.turn_on()
    engine.approvals.approve("192.0.2.77", "iPhone")
    system.clock.advance(2)
    await engine.tick()
    assert engine.approvals.allowed("192.0.2.77")
    proxy.dropped = 0
    if ends == "off":
        await engine.turn_off()
    elif ends == "auto-off":
        for _ in range(720):
            system.clock.advance(10)
            await engine.tick()
    else:
        if ends == "network":
            system.network = "router-2"
        elif ends == "address":
            system.shared = Interface("en0", ip_interface("192.0.2.20/24"))
        else:
            system.clock.advance(60)  # Ticks stop while the Mac sleeps, perhaps to be moved.
        await engine.tick()
        assert proxy.dropped
    assert not engine.approvals.allowed("192.0.2.77")
