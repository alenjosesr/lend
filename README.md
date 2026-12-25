<p align="center">
  <img src="docs/design/logo.svg" width="112" alt="Lend's logo: a laptop, drawn as the letter L, holding up a phone">
</p>

<h1 align="center">Lend</h1>

<p align="center">
  Your Mac's connection, on your phone.<br>
  VPN included.
</p>

<p align="center">
  <a href="https://github.com/alenjosesr/lend/actions/workflows/ci.yml"><img src="https://github.com/alenjosesr/lend/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/lend/"><img src="https://img.shields.io/pypi/v/lend?color=b6ff4a&label=pypi&cacheSeconds=3600" alt="Version on PyPI"></a>
  <a href="https://alenjosesr.github.io/lend/"><img src="https://img.shields.io/badge/docs-alenjosesr.github.io%2Flend-b6ff4a" alt="Documentation"></a>
  <img src="https://img.shields.io/badge/macOS-5fe0d2?logo=apple&logoColor=0a0c0b" alt="For macOS">
  <img src="https://img.shields.io/badge/python-3.11%2B-5fe0d2?logo=python&logoColor=0a0c0b" alt="Python 3.11 or newer">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
</p>

<p align="center">
  <a href="https://alenjosesr.github.io/lend/"><b>Documentation</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#privacy-and-safety">Privacy</a> ·
  <a href="#stop-and-undo">Undo</a>
</p>

<p align="center">
  <img src="docs/images/demo.gif" width="820" alt="Lend in a terminal. A code appears to scan. A phone asks to connect and both screens show the words amber-river. After it's allowed, a line from This Mac through the VPN to the iPhone moves with the traffic, and sites appear, each marked VPN or Wi-Fi.">
</p>

Your Mac is on the VPN and your phone isn't. **Lend shares the Mac's connection
with the phone.** Scan a code, check two words, change one Wi-Fi setting, and sites
that need the VPN open on the phone too. There's no VPN app and no certificate to
install on it.

<a id="quick-start"></a>

## <img src="docs/images/icons/rocket.svg" width="30" align="top" alt=""> Quick start

You need a Mac. Lend is [on PyPI](https://pypi.org/project/lend/), so one command installs it.
**Look around first**, with [uv](https://docs.astral.sh/uv/). This uses sample data and
shares nothing:

```bash
uvx lend --demo
```

**Then install it**, whichever way you prefer:

| With | Command |
|---|---|
| **uv** (easiest, gets Python for you) | `uv tool install lend` |
| **pipx** | `pipx install lend` |
| **pip**, in a [virtual environment](https://alenjosesr.github.io/lend/start/install/) | `pip install lend` |

**And start it:**

```bash
lend
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/diagram-approval-dark.svg">
  <img src="docs/images/diagram-approval-light.svg" alt="Four steps. 1, scan: the code opens a link that works once, for 5 minutes. 2, compare: both screens show the same two words. 3, allow: you press y on the Mac; Enter blocks. 4, set: paste one address in the phone's Wi-Fi settings." width="100%">
</picture>

<details>
<summary><b>The setting on an iPhone</b></summary>
<br>

1. Tap **Copy address** on the page the code opened.
2. Open **Settings → Wi-Fi** and tap **ⓘ** next to your network.
3. Tap **Configure Proxy → Automatic**, paste the address into **URL**, and tap **Save**.
4. Go back to the page and tap **Check my phone**.

</details>

<details>
<summary><b>The setting on Android</b> (not tested yet)</summary>
<br>

1. Tap **Copy address** on the page the code opened.
2. Open **Settings → Wi-Fi**, open your network and tap **Edit**.
3. Under **Advanced**, set **Proxy** to **Proxy Auto-Config**, paste the address and
   tap **Save**.
4. Go back to the page and tap **Check my phone**.

</details>

> [!IMPORTANT]
> **When you stop using Lend, set the phone's Configure Proxy to Off.** Until then,
> pages may not load on the phone while Lend is off or your Mac is asleep.
> [How to](#stop-and-undo)

<a id="what-you-get"></a>

## <img src="docs/images/icons/sparkles.svg" width="30" align="top" alt=""> What you get

| | | |
|:-:|---|---|
| <img src="docs/images/icons/shield-check.svg" width="32" alt=""> | **Your VPN on the phone** | Work sites go through the VPN, everything else over the Mac's normal connection |
| <img src="docs/images/icons/activity.svg" width="32" alt=""> | **A live screen** | Speed, phones in use, and the path each recent site took. Dark and light |
| <img src="docs/images/icons/smartphone.svg" width="32" alt=""> | **Only phones you allow** | Compare two words, then press <kbd>y</kbd>. <kbd>Enter</kbd> alone blocks |
| <img src="docs/images/icons/eye-off.svg" width="32" alt=""> | **Private** | Can't read secure pages, never saves the sites you visit, no analytics |
| <img src="docs/images/icons/timer.svg" width="32" alt=""> | **Turns itself off** | After 30 minutes, 2 hours or 8 hours, or stays on |
| <img src="docs/images/icons/eraser.svg" width="32" alt=""> | **Easy to undo** | Never touches the Mac's network, proxy or VPN settings |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/on-dark.png">
  <img src="docs/images/screens/on-light.png" alt="Lend's screen: sharing is on and turns off in 1 hour 58 minutes, an iPhone is in use through the VPN, with the speed and recent sites marked VPN or Wi-Fi" width="100%">
</picture>

<details>
<summary><b>More screens</b></summary>
<br>

| Add a phone | A phone asks |
|:-:|:-:|
| <img src="docs/images/screens/code-dark.png" alt="A code to scan, with short instructions beside it"> | <img src="docs/images/screens/ask-dark.png" alt="A phone wants to connect. Does it show the words amber-river? Allow or Block"> |
| **Choose how long** | **Turned off** |
| <img src="docs/images/screens/time-dark.png" alt="Turn off after 30 minutes, 2 hours, 8 hours, or until I turn it off"> | <img src="docs/images/screens/off-dark.png" alt="Sharing is off, with a reminder to set Configure Proxy to Off on the phone"> |

</details>

<a id="how-it-works"></a>

## <img src="docs/images/icons/route.svg" width="30" align="top" alt=""> How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/diagram-path-dark.svg">
  <img src="docs/images/diagram-path-light.svg" alt="The phone sends its web traffic over your own Wi-Fi to the Mac running Lend. From there, work sites go through the VPN and other sites go over the internet." width="100%">
</picture>

Lend is a web proxy that runs on your Mac. The phone asks it for a site, the Mac
connects the way it does for its own browser, and Lend passes the data along.
[More in the docs](https://alenjosesr.github.io/lend/understand/how-it-works/)

<a id="commands-and-keys"></a>

## <img src="docs/images/icons/keyboard.svg" width="30" align="top" alt=""> Commands and keys

| Command | What it does |
|---|---|
| `lend` | Turns sharing on and opens the screen |
| `lend --for 30m` | The same, for `30m`, `2h`, `8h` or `always`. Remembered |
| `lend --plain` | Plain lines instead of the screen, for example for a screen reader |
| `lend status` | Shows whether sharing is on. `--json` is for scripts |
| `lend phones` | Lists allowed phones. `lend phones remove NAME` removes one |
| `lend off` | Turns sharing off |
| `lend quit` | Stops the background program too |

On the screen: <kbd>a</kbd> add a phone · <kbd>o</kbd> on or off · <kbd>t</kbd> timer ·
<kbd>x</kbd> remove a phone · <kbd>l</kbd> light or dark · <kbd>q</kbd> close

> [!NOTE]
> Closing the screen doesn't stop sharing. Press <kbd>o</kbd> or run `lend off`.

<a id="privacy-and-safety"></a>

## <img src="docs/images/icons/lock.svg" width="30" align="top" alt=""> Privacy and safety

| Can Lend see… | |
|---|---|
| what's on secure pages? | **No.** They're encrypted from the phone to the site |
| which sites you visit? | Yes, by name. The last 50 are kept in memory and forgotten when it turns off |
| other devices on your network? | Phones can't reach them, or the Mac itself, through Lend |

> [!WARNING]
> - **Is it your employer's VPN?** Check that you're allowed to share it. Phones you
>   allow can reach what it reaches. [Work VPNs](https://alenjosesr.github.io/lend/understand/work-vpns/)
> - **Use it on Wi-Fi you trust.** Someone on the same network who sets out to could
>   pretend to be your Mac or an allowed phone.

<a id="limits"></a>

## <img src="docs/images/icons/construction.svg" width="30" align="top" alt=""> What it can't do yet

An early release, tested on one iPhone. **Android is untested.**

- **Pause when the VPN drops.** The phone's traffic continues over the Mac's normal
  connection.
- **Turn off cleanly.** The phone needs its proxy setting off as well.
- **Cover everything.** Apps that ignore the proxy setting, and most calls and games,
  use the phone's own connection.
- **Remember every phone.** Recent macOS hides devices from some copies of Python. Then
  you scan again after Lend turns off, the Mac sleeps or the network changes.

Next: pausing when the VPN drops, choosing which sites use the Mac, a browser page,
Homebrew, Linux and Windows. [Roadmap](https://alenjosesr.github.io/lend/project/roadmap/)

<a id="stop-and-undo"></a>

## <img src="docs/images/icons/undo-2.svg" width="30" align="top" alt=""> Stop and undo

1. **On the phone,** open **Settings → Wi-Fi → ⓘ → Configure Proxy** and choose **Off**.
   On Android, set **Proxy** to **None**.
2. **On the Mac:**

   ```bash
   lend quit
   uv tool uninstall lend   # or: pipx uninstall lend, pip uninstall lend
   ```

3. Delete the folder `~/Library/Application Support/lend`.

<a id="develop"></a>

## <img src="docs/images/icons/hammer.svg" width="30" align="top" alt=""> Develop

```bash
make test lint   # the tests
make e2e         # a Mac, a phone, a stranger and two sites, in containers with no internet
make docs        # the documentation, on your computer
```

Found a problem or have an idea? [Open an issue](https://github.com/alenjosesr/lend/issues),
then send a pull request. The maintainer merges and releases.

[Contributing](CONTRIBUTING.md) ·
[Design](docs/adr/0001-lend.md) · [Changelog](CHANGELOG.md)

<a id="licence"></a>

## <img src="docs/images/icons/scale.svg" width="30" align="top" alt=""> Licence

[Apache-2.0](LICENSE). You may use, change and share Lend, also commercially. If you share
it, or something built from it, keep the licence and the credit in [NOTICE](NOTICE), and say
which files you changed.
