"""Pretends to be the engine, so the screens can be tried without sharing anything."""

import random
import time

_SITES = [
    ("git.example.com", True), ("apple.com", False), ("wiki.example.com", True),
    ("openstreetmap.org", False), ("wikipedia.org", False), ("builds.example.com", True),
]  # fmt: skip


class DemoEngine:
    def __init__(self, speed: float = 1) -> None:
        self._speed = speed
        self._on, self._minutes, self._since = False, 120, 0.0
        self._phones: list[dict] = []
        self._asked: str | None = None
        self._scan_at: float | None = None
        self._phone_at = self._last = 0.0
        self._down = 0.0
        self._sites: list[tuple[str, bool]] = []

    def _now(self) -> float:
        return time.monotonic() * self._speed

    def start(self) -> None:
        pass

    def reachable(self, ip: str, port: int) -> bool:
        return True

    def call(self, action: str, **values) -> dict:
        now = self._now()
        match action:
            case "on":
                self._on, self._since = True, now
                self._minutes = values.get("minutes", self._minutes)
            case "off":
                self._on, self._sites, self._asked, self._scan_at = False, [], None, None
            case "token":
                self._scan_at = now + 6
                link = "/s/this-is-only-a-demo000"
                return {
                    "ok": True,
                    "url": f"http://my-mac.local:8899{link}",
                    "ip_url": f"http://192.0.2.10:8899{link}",
                }
            case "decide":
                self._asked = None
                if values["allow"]:
                    self._phone_at = self._last = now
                    name = f"iPhone {len(self._phones) + 1}" if self._phones else "iPhone"
                    self._phones.append({"name": name, "hardware_address": name})
                return {"ok": True, "remembered": True}
            case "remove":
                gone = values["hardware_address"]
                self._phones = [p for p in self._phones if p["hardware_address"] != gone]
            case "watch":
                return self._watch(now)
        return {"ok": True}

    def _watch(self, now: float) -> dict:
        if self._on and self._scan_at is not None and now >= self._scan_at:
            self._asked, self._scan_at = "amber-river", None
        using = self._on and self._phones and now > self._phone_at + 3
        if using:
            self._down += random.uniform(0.2, 3e6) * (now - self._last) / self._speed
            if len(self._sites) < 2 or random.random() < 0.3:
                site = random.choice(_SITES)
                self._sites = [site, *(s for s in self._sites if s != site)]
        self._last = now
        left = None if self._minutes is None else round(self._minutes * 60 - (now - self._since))
        waiting = {"ip": "192.0.2.77", "kind": "iPhone", "words": self._asked, "state": "waiting"}
        return {
            "ok": True,
            "status": {
                "state": "on" if self._on else "off",
                "problem": None,
                "address": "http://my-mac.local:8899" if self._on else None,
                "off_in_seconds": left if self._on else None,
                "phones": [p["name"] for p in self._phones] if using else [],
                "pending": [waiting] if self._asked else [],
                "bytes_down": round(self._down),
                "bytes_up": round(self._down / 20),
            },
            "phones": self._phones,
            "recent": self._sites,
            "vpn": self._on,
            "listening": ["192.0.2.10", 8899] if self._on else None,
        }
