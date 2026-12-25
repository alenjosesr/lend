"""Draws the terminal screens from the demo, for the README and for looking at them.

uv run scripts/screens.py FOLDER
"""

import asyncio
import random
import sys
from pathlib import Path

from lend.tui.app import LendApp
from lend.tui.demo import DemoEngine
from lend.tui.screens import AskScreen, PairScreen


async def until(pilot, ready):
    async with asyncio.timeout(20):
        while not ready():
            await pilot.pause(0.05)
    await pilot.pause(0.2)


async def draw(folder: Path, name: str, size: tuple[int, int], light: bool) -> None:
    random.seed(7)
    app = LendApp(DemoEngine(speed=20), light=light, demo=True)
    app.refresh_seconds = 0.1

    def save(what: str) -> None:
        text = app.export_screenshot(title="lend")
        (folder / f"{name}-{what}.svg").write_text(text)

    async with app.run_test(size=size) as pilot:
        await until(pilot, lambda: isinstance(app.screen, PairScreen))
        save("code")
        await until(pilot, lambda: isinstance(app.screen, AskScreen))
        save("ask")
        await pilot.press("y")
        await until(pilot, lambda: len(app.query_one("#recent").sites) > 4)
        app.clear_notifications()
        await pilot.pause(0.3)
        save("on")
        await pilot.press("t")
        await pilot.pause(0.3)
        save("time")
        await pilot.press("escape", "o")
        await pilot.pause(0.4)
        save("off")


async def main(folder: Path) -> None:
    for name, size, light in (
        ("dark", (80, 26), False), ("light", (80, 26), True),
        ("small", (60, 20), False), ("wide", (120, 36), False),
    ):  # fmt: skip
        await draw(folder, name, size, light)


folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
asyncio.run(main(folder))
