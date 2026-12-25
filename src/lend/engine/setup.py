"""Setting up a phone: the one-time link, the two words, and the page the phone shows."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from importlib.resources import files
from typing import Literal

_LINK_SECONDS = 300
_FIRST = """
amber apple autumn birch blue bold brave bright calm cedar clear cloudy cobalt copper coral
crisp dawn deep eager early fern first frosty gentle golden grand green happy hazel honest
indigo ivory jade jolly kind lemon light lively lucky maple mellow misty noble olive opal orange
pearl pine plum polar proud quiet rapid rosy ruby rustic sandy silver simple snowy solar sunny
teal violet
""".split()
_SECOND = """
anchor arrow basket beach bell boat bridge brook button camera candle canyon castle circle comet
corner desert dragon falcon feather field forest garden glacier guitar harbor hill island kettle
kite lake lantern leaf lion marble market meadow mirror moon mountain ocean orchard otter owl
paddle panda pencil piano planet pocket rabbit rainbow river rocket sailor shell star stone
summit tiger tower train tunnel turtle
""".split()


@dataclass(eq=False)
class Pending:
    """A phone that opened a setup link."""

    ip: str
    kind: Literal["iPhone", "Android phone", "Phone"]
    words: str
    state: Literal["waiting", "allowed", "blocked"] = "waiting"


@dataclass(eq=False)
class _Link:
    token: str
    expires: float
    opened_by: Pending | None = None


def _pick_words() -> str:
    return f"{secrets.choice(_FIRST)}-{secrets.choice(_SECOND)}"


def _kind(user_agent: str) -> Literal["iPhone", "Android phone", "Phone"]:
    if "iPhone" in user_agent:
        return "iPhone"
    return "Android phone" if "Android" in user_agent else "Phone"


class Setup:
    def __init__(self, clock: Callable[[], float], pick: Callable[[], str] = _pick_words) -> None:
        self._clock = clock
        self._pick = pick
        self._links: list[_Link] = []

    def new_token(self) -> str:
        now = self._clock()
        self._links = [k for k in self._links if k.opened_by or k.expires > now]
        link = _Link(secrets.token_urlsafe(16), now + _LINK_SECONDS)
        self._links.append(link)
        return link.token

    def open(self, token: str, ip: str, user_agent: str) -> Pending | None:
        """The first device to open a link owns it. It can open it again, even after it expires."""
        given = token.encode()
        link = next(
            (k for k in self._links if secrets.compare_digest(k.token.encode(), given)), None
        )
        if not link:
            return None
        if link.opened_by:
            return link.opened_by if link.opened_by.ip == ip else None
        if self._clock() >= link.expires:
            return None
        waiting = self.pending()
        link.opened_by = next((p for p in waiting if p.ip == ip), None)
        if not link.opened_by:
            words = self._pick()
            while words in {p.words for p in waiting}:
                words = self._pick()
            link.opened_by = Pending(ip, _kind(user_agent), words)
        return link.opened_by

    def forget(self) -> None:
        """An address can pass to another device, so no question may outlive its session."""
        self._links.clear()

    def pending(self) -> list[Pending]:
        found = [k.opened_by for k in self._links if k.opened_by]
        return [p for p in dict.fromkeys(found) if p.state == "waiting"]

    def decide(self, ip: str, allow: bool) -> Pending | None:
        asked = next((p for p in self.pending() if p.ip == ip), None)
        if asked:
            asked.state = "allowed" if allow else "blocked"
        return asked


def page(asked: Pending, base: str) -> str:
    """The setup page. `base` is the address the phone opened, like http://my-mac.local:8899."""
    html = files("lend.engine").joinpath("setup.html").read_text("utf-8")
    values = {"STATE": asked.state, "KIND": asked.kind, "WORDS": asked.words, "BASE": base}
    for name, value in values.items():
        html = html.replace(f"__{name}__", escape(value))
    return html
