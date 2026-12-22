from ipaddress import ip_interface

import pytest

from lend.policy.addresses import Interface, is_blocked

WIFI = Interface("en0", ip_interface("192.0.2.10/24"))
VPN = Interface("utun5", ip_interface("10.8.0.2/32"))


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "::1", "0.0.0.0", "::", "169.254.1.1", "fe80::1", "224.0.0.1",
        "255.255.255.255", "192.0.2.10", "192.0.2.77", "10.8.0.2",
        "::ffff:127.0.0.1", "::ffff:192.0.2.10", "64:ff9b::7f00:1", "not an address",
    ],
)  # fmt: skip
def test_blocked(address):
    assert is_blocked(address, [WIFI, VPN])


@pytest.mark.parametrize("address", ["93.184.216.34", "10.20.30.40", "2606:4700::1111"])
def test_allowed(address):
    assert not is_blocked(address, [WIFI, VPN])


def test_a_vpn_network_is_not_the_macs_own():
    vpn = Interface("utun5", ip_interface("10.8.0.2/16"))
    assert not is_blocked("10.8.0.77", [WIFI, vpn])


def test_everything_is_blocked_when_the_networks_are_unknown():
    assert is_blocked("93.184.216.34", [])
