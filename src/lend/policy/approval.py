"""Which phones may connect: known by hardware address, on the network they were approved on.

Recent macOS hides hardware addresses from some copies of Python. A phone approved then is known
by its IP address instead. That can pass to another device, so it counts for one session only.
"""

from collections.abc import Callable

from lend.settings import Phone, Settings
from lend.system.base import System

_REMEMBER_YES_SECONDS = 30
_REMEMBER_NO_SECONDS = 2


class Approvals:
    def __init__(
        self,
        system: System,
        settings: Settings,
        clock: Callable[[], float],
        save: Callable[[Settings], None],
    ) -> None:
        self._system = system
        self._settings = settings
        self._clock = clock
        self._save = save
        # Asking macOS takes milliseconds and happens on every connection, so remember the answer.
        self._session: dict[str, Phone] = {}  # By IP address.
        self._answers: dict[str, tuple[float, Phone | None]] = {}

    def _find(self, ip: str) -> Phone | None:
        if ip in self._session:
            return self._session[ip]
        now = self._clock()
        until, phone = self._answers.get(ip, (float("-inf"), None))
        if now >= until:
            address, network = self._system.hardware_address(ip), self._system.network_id()
            if not address or not network:
                return None  # Not a "no", only a gap in what macOS knows. Ask again next time.
            phone = next((p for p in self._known() if p.hardware_address == address), None)
            if len(self._answers) > 1000:
                self._answers.clear()
            keep = _REMEMBER_YES_SECONDS if phone else _REMEMBER_NO_SECONDS
            self._answers[ip] = (now + keep, phone)
        return phone

    def network_changed(self) -> None:
        self._answers.clear()
        self.end_session()

    def end_session(self) -> None:
        self._session.clear()

    def allowed(self, ip: str) -> bool:
        return self._find(ip) is not None

    def name(self, ip: str) -> str | None:
        phone = self._find(ip)
        return phone.name if phone else None

    def phones(self) -> list[Phone]:
        """The phones approved on the current network, then those approved for this session."""
        return self._known() + list(self._session.values())

    def _known(self) -> list[Phone]:
        return list(self._settings.phones.get(self._system.network_id() or "", []))

    def approve(self, ip: str, name: str) -> bool:
        """True if the phone will be remembered, False if it's allowed for this session only."""
        address, network = self._system.hardware_address(ip), self._system.network_id()
        taken, number, unique = {p.name for p in self.phones()}, 2, name
        while unique in taken:
            unique, number = f"{name} {number}", number + 1
        if not address or not network:
            # The IP address stands in for the hardware address, so remove() works on both.
            self._session.setdefault(ip, Phone(ip, unique))
            return False
        phones = self._settings.phones.setdefault(network, [])
        if all(p.hardware_address != address for p in phones):
            phones.append(Phone(address, unique))
            self._save(self._settings)
        self._answers.clear()
        return True

    def remove(self, hardware_address: str) -> None:
        """Forgets a phone on every network."""
        if self._session.pop(hardware_address, None):
            return
        kept = {
            network: [p for p in phones if p.hardware_address != hardware_address]
            for network, phones in self._settings.phones.items()
        }
        self._settings.phones = {network: phones for network, phones in kept.items() if phones}
        self._answers.clear()
        self._save(self._settings)
