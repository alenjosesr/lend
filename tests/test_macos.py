import sys

import pytest

from lend.system import macos
from lend.system.macos import MacSystem, parse_arp, parse_ifconfig, parse_route

IFCONFIG = """\
lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
\tinet6 ::1 prefixlen 128
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tether 6a:00:5e:00:53:99
\tinet6 fe80::1%en0 prefixlen 64 secured scopeid 0xf
\tinet 192.0.2.10 netmask 0xffffff00 broadcast 192.0.2.255
\tinet6 2001:db8::10 prefixlen 64 autoconf secured
utun0: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1500
\tinet6 fe80::2%utun0 prefixlen 64 scopeid 0x10
utun5: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1400
\tinet 10.8.0.2 --> 10.8.0.2 netmask 0xffffffff
"""


def test_ifconfig():
    found = parse_ifconfig(IFCONFIG)
    assert ("en0", "192.0.2.10/24") in [(i.name, str(i.address)) for i in found]
    assert ("en0", "2001:db8::10/64") in [(i.name, str(i.address)) for i in found]
    assert [i.name for i in found if i.is_tunnel and i.address.version == 4] == ["utun5"]


def test_arp():
    assert (
        parse_arp("? (192.0.2.77) at 6a:0:5e:0:53:1 on en0 ifscope [ethernet]")
        == "6a:00:5e:00:53:01"
    )
    assert parse_arp("? (192.0.2.77) at (incomplete) on en0 ifscope [ethernet]") is None
    assert parse_arp("192.0.2.77 (192.0.2.77) -- no entry") is None


def test_route():
    text = "   route to: default\n    gateway: 192.0.2.1\n  interface: en0\n"
    assert parse_route(text) == ("en0", "192.0.2.1")
    assert parse_route("route: writing to routing socket: not in table") == (None, None)


@pytest.mark.skipif(sys.platform != "darwin", reason="asks this Mac")
def test_this_mac_answers():
    system = MacSystem()
    assert any(i.address.ip.is_loopback for i in system.interfaces())
    assert system.host_name().endswith(".local")
    shared = system.sharing()
    assert shared is None or (shared.address.version == 4 and not shared.is_tunnel)


def test_network_is_remembered_while_the_router_is_quiet(monkeypatch):
    arp = "? (192.0.2.1) at 6a:0:5e:0:53:1 on en0 ifscope [ethernet]"
    gateway = "192.0.2.1"
    now = 1000.0

    def run(*command):
        return {
            "/sbin/ifconfig": IFCONFIG,
            "/sbin/route": f"  gateway: {gateway}\n  interface: en0\n",
            "/usr/sbin/arp": arp,
        }[command[0]]

    monkeypatch.setattr(macos, "_run", run)
    monkeypatch.setattr(macos.time, "monotonic", lambda: now)
    system = MacSystem()
    assert system.network_id() == "6a:00:5e:00:53:01"
    arp, now = "? (192.0.2.1) at (incomplete) on en0", now + 60
    assert system.network_id() == "6a:00:5e:00:53:01"
    gateway, now = "192.0.2.254", now + 60  # A different network, not a quiet router.
    assert system.network_id() is None


def test_interfaces_are_remembered_when_macos_does_not_answer(monkeypatch):
    text, now = IFCONFIG, 1000.0
    monkeypatch.setattr(macos, "_run", lambda *_: text)
    monkeypatch.setattr(macos.time, "monotonic", lambda: now)
    system = MacSystem()
    known = system.interfaces()
    text, now = "", now + 60
    assert known and system.interfaces() == known
