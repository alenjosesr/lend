"""Draws the picture shown when someone shares a link to Lend.

    (cd site && npm ci)      for the fonts
    uv run --with pillow scripts/social.py

Writes docs/images/social-preview.png, 1280 x 640. GitHub takes it only by hand:
Settings > General > Social preview. The docs site uses it by itself. Needs Google Chrome.
"""

import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/images/social-preview.png"
FONTS = ROOT / "site/node_modules/@fontsource"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
WIDTH, HEIGHT = 1280, 640


def font(name: str, weight: int) -> str:
    file = FONTS / name / "files" / f"{name}-latin-{weight}-normal.woff2"
    if not file.exists():
        raise SystemExit("The fonts are missing. Run: (cd site && npm ci)")
    return f"@font-face{{font-family:'{name}';font-weight:{weight};src:url('{file.as_uri()}')}}"


PAGE = """<!doctype html><meta charset="utf-8"><style>FONTS
*{box-sizing:border-box;margin:0}
body{width:1280px;height:640px;overflow:hidden;position:relative;color:#f2f5ec;background:
 radial-gradient(620px 460px at 82% 46%,rgb(95 224 210/.15),transparent 70%),
 radial-gradient(620px 420px at 4% 0,rgb(182 255 74/.10),transparent 70%),#0a0c0b}
body:before{content:"";position:absolute;inset:0;background:
 linear-gradient(#ffffff09 1px,transparent 1px) 0 0/40px 40px,
 linear-gradient(90deg,#ffffff09 1px,transparent 1px) 0 0/40px 40px}
.words{position:absolute;left:72px;top:112px;width:600px}
.name{display:flex;align-items:center;gap:26px;font:800 116px/1 archivo;letter-spacing:-.045em}
.name svg{width:112px;height:112px}
h1{font:800 49px/1.14 archivo;letter-spacing:-.025em;margin-top:44px}
h1 b{color:#b6ff4a;font-weight:800}
.run{display:inline-block;margin-top:40px;padding:15px 24px;border:2px solid #3a473f;
 border-radius:14px;background:#0d110f;font:500 27px/1.2 jetbrains-mono;color:#d7dccf}
.run i{color:#b6ff4a;font-style:normal}
.art{position:absolute;left:654px;top:30px}
</style>
<div class="words">
 <div class="name">LOGO<span>Lend</span></div>
 <h1>Your Mac's connection,<br>on your phone.<br><b>VPN included.</b></h1>
 <div class="run"><i>$</i> uv tool install lend</div>
</div>
<svg class="art" width="560" height="640" viewBox="0 0 560 640" fill="none">
 <defs>
  <linearGradient id="flow" x1="280" x2="400" y1="0" y2="0" gradientUnits="userSpaceOnUse">
   <stop stop-color="#5fe0d2"/><stop offset="1" stop-color="#b6ff4a"/></linearGradient>
  <filter id="glow" x="260" y="230" width="160" height="110" filterUnits="userSpaceOnUse">
   <feGaussianBlur stdDeviation="12"/></filter>
 </defs>
 <!-- the Mac, standing on the same line as the phone -->
 <rect x="27" y="203" width="250" height="172" rx="17" fill="#0d110f" stroke="#5fe0d2"
  stroke-width="10"/>
 <path d="M12 402H292" stroke="#5fe0d2" stroke-width="20" stroke-linecap="round"/>
 <path d="M152 232l45 16v36c0 31-20 50-45 60-25-10-45-29-45-60v-36z" fill="#5fe0d226"
  stroke="#5fe0d2" stroke-width="7" stroke-linejoin="round"/>
 <path d="M133 287l14 14 26-28" stroke="#5fe0d2" stroke-width="9" stroke-linecap="round"
  stroke-linejoin="round"/>
 <!-- the connection -->
 <path d="M290 288H384" stroke="url(#flow)" stroke-width="22" filter="url(#glow)"/>
 <path d="M296 288H378" stroke="url(#flow)" stroke-width="10" stroke-linecap="round"/>
 <path d="M362 268l21 20-21 20" stroke="#b6ff4a" stroke-width="10" stroke-linecap="round"
  stroke-linejoin="round"/>
 <!-- the phone, with the same shield -->
 <rect x="404" y="112" width="150" height="300" rx="32" fill="#b6ff4a"/>
 <rect x="416" y="124" width="126" height="276" rx="21" fill="#0d110f"/>
 <path d="M463 142h32" stroke="#b6ff4a" stroke-width="7" stroke-linecap="round"/>
 <path d="M479 188l38 14v31c0 26-17 42-38 51-21-9-38-25-38-51v-31z" fill="#b6ff4a22"
  stroke="#b6ff4a" stroke-width="7" stroke-linejoin="round"/>
 <path d="M463 235l12 12 22-24" stroke="#b6ff4a" stroke-width="8" stroke-linecap="round"
  stroke-linejoin="round"/>
 <path d="M441 322h76M441 345h76M441 368h46" stroke="#3a473f" stroke-width="9"
  stroke-linecap="round"/>
 <g font-family="jetbrains-mono" font-weight="500" font-size="25" text-anchor="middle">
  <text x="152" y="462" fill="#5fe0d2">your Mac</text>
  <text x="479" y="462" fill="#b6ff4a">your phone</text>
 </g>
</svg>"""


def main() -> None:
    fonts = font("archivo", 800) + font("jetbrains-mono", 500)
    logo = (ROOT / "docs/design/logo.svg").read_text()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        page, shot = Path(name, "page.html"), Path(name, "shot.png")
        page.write_text(PAGE.replace("FONTS", fonts).replace("LOGO", logo))
        chrome = subprocess.Popen(
            [
                CHROME, "--headless=new", f"--user-data-dir={name}/chrome", "--no-first-run",
                "--allow-file-access-from-files", "--hide-scrollbars",
                "--host-resolver-rules=MAP * ~NOTFOUND", "--force-device-scale-factor=2",
                f"--window-size={WIDTH},{HEIGHT + 200}", f"--screenshot={shot}", page.as_uri(),
            ],
            stderr=subprocess.DEVNULL,
        )  # fmt: skip
        try:
            end = time.monotonic() + 30
            while not (shot.exists() and shot.stat().st_size) and time.monotonic() < end:
                time.sleep(0.2)
            time.sleep(1)  # Until it's all written.
        finally:
            chrome.terminate()  # It can stay open after its work is done.
            chrome.wait()
        picture = Image.open(shot).convert("RGB").crop((0, 0, WIDTH * 2, HEIGHT * 2))
    picture.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).save(OUT, optimize=True)
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
