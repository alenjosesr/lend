"""The settings file. Only the person who runs Lend can read it."""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

FOLDER = Path.home() / "Library" / "Application Support" / "lend"


@dataclass
class Phone:
    hardware_address: str
    name: str


@dataclass
class Settings:
    auto_off_minutes: int | None = 120
    vpn_confirmed: bool = False
    # Approved phones, by the network they were approved on.
    phones: dict[str, list[Phone]] = field(default_factory=dict)


def _read(data: dict) -> Settings:
    minutes = data.get("auto_off_minutes", 120)
    if minutes is not None and (type(minutes) is not int or minutes <= 0):
        raise ValueError("auto_off_minutes")
    phones = {
        str(network): [Phone(str(p["hardware_address"]), str(p["name"])) for p in listed]
        for network, listed in data.get("phones", {}).items()
    }
    return Settings(minutes, data.get("vpn_confirmed") is True, phones)


def load(path: Path) -> Settings:
    try:
        return _read(json.loads(path.read_text()))
    except FileNotFoundError:
        return Settings()
    except (ValueError, TypeError, KeyError, AttributeError):
        # Start again rather than guess who was approved, but keep the old file to look at.
        path.replace(path.with_name(path.name + ".damaged"))
        return Settings()


def private_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)


def save(settings: Settings, path: Path) -> None:
    private_folder(path.parent)
    new = path.with_name(path.name + ".new")
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(asdict(settings), f, indent=2)
    new.replace(path)
