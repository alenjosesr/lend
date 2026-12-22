"""Which addresses Lend refuses to connect a phone to."""

from collections.abc import Sequence
from dataclasses import dataclass
from ipaddress import (
    IPv4Address,
    IPv4Interface,
    IPv6Address,
    IPv6Interface,
    ip_address,
    ip_network,
)

_NAT64 = ip_network("64:ff9b::/96")
_BROADCAST = IPv4Address("255.255.255.255")


@dataclass(frozen=True)
class Interface:
    name: str
    address: IPv4Interface | IPv6Interface

    @property
    def is_tunnel(self) -> bool:
        return self.name.startswith(("utun", "ipsec", "ppp", "tun", "wg"))


def _unwrap(address: IPv4Address | IPv6Address) -> IPv4Address | IPv6Address:
    """The IPv4 address inside an IPv6 one, so it can't be used to hide."""
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            return address.ipv4_mapped
        if address in _NAT64:
            return IPv4Address(int(address) & 0xFFFFFFFF)
    return address


def is_blocked(address: str, interfaces: Sequence[Interface]) -> bool:
    """True for this computer itself and its own local network. The VPN's network is allowed."""
    if not interfaces:
        return True  # Without knowing this computer's networks, nothing can be called safe.
    try:
        target = _unwrap(ip_address(address.split("%")[0]))
    except ValueError:
        return True
    if (
        target.is_loopback
        or target.is_link_local
        or target.is_multicast
        or target.is_unspecified
        or target == _BROADCAST
    ):
        return True
    return any(
        target == i.address.ip or (not i.is_tunnel and target in i.address.network)
        for i in interfaces
    )
