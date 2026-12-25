"""Draws the terminal screens from the demo, for the README and the documentation.

    uv run --with pillow scripts/screens.py

Writes docs/images/screens/<name>-dark.png and -light.png, and docs/images/demo.gif. Needs
Google Chrome, which turns the drawings into pictures. Nothing is shared and nothing is sent.
"""

import asyncio
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

from lend.tui.app import LendApp
from lend.tui.demo import DemoEngine
from lend.tui.screens import AskScreen, PairScreen

OUT = Path(__file__).resolve().parents[1] / "docs/images"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SIZE = (80, 26)
WIDTH, HEIGHT = 994, 685  # What Textual draws for that size.


async def until(pilot, ready) -> None:
    async with asyncio.timeout(20):
        while not ready():
            await pilot.pause(0.05)
    await pilot.pause(0.2)


AskScreen.settle_seconds = 0  # Nobody is typing.


async def draw(light: bool) -> tuple[dict[str, str], list[tuple[str, int]]]:
    """The still screens by name, and the frames of the animation with their milliseconds."""
    random.seed(7)
    app = LendApp(DemoEngine(speed=20), light=light, demo=True)
    app.refresh_seconds = 0.1
    stills: dict[str, str] = {}
    frames: list[tuple[str, int]] = []

    def save(name: str, hold: int = 0) -> None:
        stills[name] = app.export_screenshot(title="lend")
        if hold:
            frames.append((stills[name], hold))

    async with app.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: isinstance(app.screen, PairScreen))
        save("code", 2200)
        await until(pilot, lambda: isinstance(app.screen, AskScreen))
        save("ask", 2200)
        await pilot.press("y")
        await pilot.pause(0.2)
        app.clear_notifications()
        for _ in range(0 if light else 26):
            await pilot.pause(0.12)
            frames.append((app.export_screenshot(title="lend"), 180))
        await until(pilot, lambda: len(app._recent.sites) > 4)
        app.clear_notifications()
        await pilot.pause(0.2)
        save("on")
        await pilot.press("t")
        await pilot.pause(0.2)
        save("time")
        await pilot.press("escape", "o")
        await pilot.pause(0.3)
        save("off", 2600)
    return stills, frames


def picture(folder: Path, name: str, drawings: list[str], scale: int) -> Image.Image:
    """All the drawings, one under the other."""
    for number, drawing in enumerate(drawings):
        (folder / f"{name}{number}.svg").write_text(drawing)
    images = "".join(
        f"<img src={name}{n}.svg style='display:block;width:{WIDTH}px;height:{HEIGHT}px'>"
        for n in range(len(drawings))
    )
    (folder / f"{name}.html").write_text(f"<body style='margin:0'>{images}</body>")
    shot = folder / f"{name}.png"
    chrome = subprocess.Popen(
        [
            CHROME, "--headless=new", f"--user-data-dir={folder}/chrome-{name}", "--no-first-run",
            "--host-resolver-rules=MAP * ~NOTFOUND", "--allow-file-access-from-files",
            f"--force-device-scale-factor={scale}", "--default-background-color=00000000",
            f"--window-size={WIDTH},{HEIGHT * len(drawings)}", f"--screenshot={shot}",
            f"file://{folder}/{name}.html",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        # It doesn't always exit after the picture, so wait for the picture.
        for _ in range(150):
            if shot.exists() and shot.stat().st_size:
                break
            time.sleep(0.2)
        time.sleep(1)
    finally:
        chrome.terminate()
        chrome.wait()
    return Image.open(shot).convert("RGBA")


def slices(tall: Image.Image, count: int) -> list[Image.Image]:
    height = tall.height // count
    return [tall.crop((0, n * height, tall.width, (n + 1) * height)) for n in range(count)]


def main() -> None:
    if not Path(CHROME).exists():
        sys.exit("This needs Google Chrome.")
    (OUT / "screens").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        frames: list[tuple[str, int]] = []
        for theme in ("light", "dark"):
            stills, frames = asyncio.run(draw(theme == "light"))
            tall = picture(folder, theme, list(stills.values()), 2)
            for still, part in zip(stills, slices(tall, len(stills)), strict=True):
                small = part.quantize(256, method=Image.Quantize.FASTOCTREE)
                small.save(OUT / "screens" / f"{still}-{theme}.png", optimize=True)
        moving: list[Image.Image] = []
        for start in range(0, len(frames), 10):
            some = [drawing for drawing, _ in frames[start : start + 10]]
            moving += slices(picture(folder, f"frames{start}", some, 1), len(some))
        plain = []
        for frame in moving:
            page = Image.new("RGB", frame.size, "#0a0c0b")
            page.paste(frame, mask=frame.getchannel("A"))
            plain.append(page.quantize(64, dither=Image.Dither.NONE))
        plain[0].save(
            OUT / "demo.gif", save_all=True, append_images=plain[1:], loop=0,
            duration=[hold for _, hold in frames], optimize=True,
        )  # fmt: skip


main()
