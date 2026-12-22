"""What Lend needs to know from the operating system."""

from contextlib import AbstractContextManager
from typing import Protocol

from lend.policy.addresses import Interface


class System(Protocol):
    def interfaces(self) -> list[Interface]: ...

    def sharing(self) -> Interface | None:
        """The Wi-Fi or Ethernet interface phones reach this computer on. Never a tunnel."""

    def hardware_address(self, ip: str) -> str | None: ...

    def network_id(self) -> str | None:
        """Something stable that names the network this computer is on."""

    def host_name(self) -> str: ...

    def keep_awake(self) -> AbstractContextManager[None]: ...
