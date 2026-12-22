"""Stand-ins for the clock and the operating system."""

from contextlib import contextmanager
from ipaddress import ip_interface

from lend.policy.addresses import Interface


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeSystem:
    def __init__(self):
        self.clock = FakeClock()
        self.shared = Interface("en0", ip_interface("192.0.2.10/24"))
        self.others = []
        self.hardware = {}
        self.network = "router-1"
        self.awake = 0

    def interfaces(self):
        return [i for i in [self.shared, *self.others] if i]

    def sharing(self):
        return self.shared

    def hardware_address(self, ip):
        return self.hardware.get(ip)

    def network_id(self):
        return self.network

    def host_name(self):
        return "my-mac.local"

    @contextmanager
    def keep_awake(self):
        self.awake += 1
        try:
            yield
        finally:
            self.awake -= 1
