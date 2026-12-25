"""Turning sharing on and off, and keeping up with the network."""

import asyncio
import contextlib
import errno
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

from lend.engine.proxy import Proxy
from lend.engine.setup import Pending, Setup
from lend.policy.approval import Approvals
from lend.settings import Settings
from lend.system.base import System

PORT = 8899
_ASLEEP_SECONDS = 30  # A gap this long between ticks means the Mac was asleep.


class Problem(Exception):
    """Something the user can act on. The message is shown as it is."""


class PortInUse(Problem):
    def __init__(self, port: int) -> None:
        super().__init__(f"Port {port} is used by another program. Close it and try again.")


class NoNetwork(Problem):
    def __init__(self) -> None:
        super().__init__("This Mac isn't on Wi-Fi or Ethernet.")


class VpnNotConfirmed(Problem):
    def __init__(self) -> None:
        super().__init__(
            "Phones you allow can reach what this Mac's VPN reaches. "
            "If it isn't your own VPN, check you're allowed to share it."
        )


@dataclass(frozen=True)
class Status:
    state: Literal["on", "off", "problem"]
    problem: str | None
    address: str | None
    off_in_seconds: int | None
    phones: list[str]
    pending: list[Pending]
    bytes_down: int
    bytes_up: int


class Engine:
    def __init__(
        self,
        system: System,
        settings: Settings,
        clock: Callable[[], float],
        proxy: Proxy,
        approvals: Approvals,
        setup: Setup,
        port: int = PORT,
    ) -> None:
        self.approvals = approvals
        self.setup = setup
        self._system = system
        self._settings = settings
        self._clock = clock
        self._proxy = proxy
        self._port = port
        self._on = False
        self._off_at: float | None = None
        self._problem: str | None = None
        self._keep_open = False  # From the first time on until quit, even while off.
        self._listening: str | None = None  # The address the port is open on.
        self._network: str | None = None
        self._last_tick = clock()
        self._awake = contextlib.ExitStack()
        self._changing = asyncio.Lock()
        # Its own thread, so stuck name lookups can't stop Lend from being turned off.
        self._questions = ThreadPoolExecutor(1)

    async def turn_on(self) -> None:
        """Also starts the time until auto-off again, if sharing is already on."""
        async with self._changing:
            if self.vpn_is_up() and not self._settings.vpn_confirmed:
                raise VpnNotConfirmed
            await self._listen()
            self._keep_open = True
            if not self._on:
                self._awake.enter_context(self._system.keep_awake())
            self._on, self._problem = True, None
            self._proxy.sharing = True
            minutes = self._settings.auto_off_minutes
            self._off_at = None if minutes is None else self._clock() + minutes * 60

    async def turn_off(self) -> None:
        """Stops sharing. The port stays open so phones are hung up on, not left waiting."""
        self._turn_off()  # At once, whatever else is going on. Then again, in case that was "on".
        async with self._changing:
            self._turn_off()

    async def quit(self) -> None:
        async with self._changing:
            self._turn_off()
            self._keep_open = False
            await self._close()
            self._questions.shutdown(wait=False)

    async def tick(self) -> None:
        """Runs every couple of seconds."""
        async with self._changing:
            if self._on and self._off_at is not None and self._clock() >= self._off_at:
                self._turn_off()
            before, self._last_tick = self._last_tick, self._clock()
            if self._last_tick - before > _ASLEEP_SECONDS:
                # The Mac may have been moved to a network that looks the same.
                self._network_changed()
            if not self._keep_open:
                return
            try:
                await self._listen()
                self._problem = None
            except Problem as problem:
                self._problem = str(problem)

    def status(self) -> Status:
        stats = self._proxy.stats()
        state = "off" if not self._on else "problem" if self._problem else "on"
        left = None if self._off_at is None else max(0, round(self._off_at - self._clock()))
        names = {self.approvals.name(ip) for ip in stats.in_use}
        return Status(
            state=state,
            problem=self._problem if self._on else None,
            address=self.address() if state == "on" else None,
            off_in_seconds=left if self._on else None,
            phones=sorted(n for n in names if n),
            pending=self.setup.pending(),
            bytes_down=stats.bytes_down,
            bytes_up=stats.bytes_up,
        )

    async def look(self) -> None:
        """Asks macOS now, away from the traffic, so what a screen asks next is ready."""
        await asyncio.get_running_loop().run_in_executor(
            self._questions, lambda: (self._system.interfaces(), self._system.network_id())
        )

    def address(self) -> str:
        return f"http://{self._system.host_name()}:{self._proxy.port}"

    def vpn_is_up(self) -> bool:
        # macOS keeps tunnels of its own, but only with IPv6 addresses.
        return any(i.is_tunnel and i.address.version == 4 for i in self._system.interfaces())

    def _turn_off(self) -> None:
        self._on, self._off_at = False, None
        self._proxy.sharing = False
        self.approvals.end_session()
        self.setup.forget()
        self._awake.close()

    def _network_changed(self) -> None:
        self.approvals.network_changed()
        self.setup.forget()
        self._proxy.drop_unapproved()

    async def _close(self) -> None:
        if self._listening:
            self._listening = None
            await self._proxy.stop()

    async def _listen(self) -> None:
        """Opens the port on the current network, moving it if the network changed."""
        shared, network = await asyncio.get_running_loop().run_in_executor(
            self._questions, lambda: (self._system.sharing(), self._system.network_id())
        )
        ip = str(shared.address.ip) if shared else None
        if ip != self._listening:
            await self._close()
            self._network_changed()
        if network != self._network:
            self._network = network
            self._network_changed()
        if not ip:
            raise NoNetwork
        if self._listening:
            return
        try:
            await self._proxy.start(ip, self._port)
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                raise PortInUse(self._port) from None
            raise NoNetwork from None  # The address went away as we asked for it.
        self._listening = ip
