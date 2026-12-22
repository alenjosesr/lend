<p align="center"><img src="docs/design/logo.svg" width="96" alt=""></p>

# Lend

Use your Mac's connection on your phone, VPN included.

Lend runs on your Mac. You scan a code, choose **Allow**, and change one Wi-Fi
setting on the phone. The phone's web traffic then goes through your Mac, so
sites that need your Mac's VPN open on the phone too.

**In development.** It works on macOS. Still to come: pausing when the VPN
drops, choosing which sites use the Mac, a full terminal screen, a browser page
and Linux. The plan is in [the design](docs/adr/0001-lend.md).

## Install

You need a Mac and [uv](https://docs.astral.sh/uv/). From a copy of this
repository:

```bash
uv tool install .
```

## Use

```bash
lend
```

1. Scan the code with your phone's camera.
2. Check that both screens show the same two words, then type `y` on the Mac.
3. Follow the steps on the phone and tap **Check my phone**.

The first time, macOS may ask whether Python may accept incoming connections.
Phones can connect only if you allow it. That permission belongs to Python, so
it also covers other scripts run by the same Python.

| Command | What it does |
|---|---|
| `lend` | Turns sharing on and shows the code |
| `lend --for 30m` | The same, for `30m`, `2h`, `8h` or `always`. Lend remembers it; it starts at `2h` |
| `lend status` | Shows whether sharing is on. `--json` is for scripts |
| `lend phones` | Lists the phones you allowed. `lend phones remove NAME` removes one |
| `lend off` | Stops sharing |
| `lend quit` | Stops the background program as well |

Recent macOS hides nearby devices from some copies of Python, including the ones
`uv` installs. Lend then can't remember a phone: it's allowed until Lend turns
off, the Mac sleeps or the network changes. After that, scan the code again. The
phone's proxy setting stays as it is.

Closing `lend` with Ctrl+C doesn't stop sharing. It turns off by itself when the
time is up.

## Know before you use it

- **If the VPN drops, the phone's traffic isn't paused yet.** It continues over
  your Mac's normal connection.
- **Only web traffic is covered.** Apps that ignore the phone's proxy setting,
  and most calls and games, use the phone's own connection.
- **Use it on networks you trust.** Someone on the same Wi-Fi who sets out to
  could pretend to be your Mac or an approved phone. Secure pages stay private,
  but they could see which sites you visit.
- **If the VPN isn't yours**, check you're allowed to share it. Phones you allow
  can reach what it reaches.
- Some Wi-Fi extenders make several devices look like one. Behind one of those,
  allowing one phone may allow the others too.
- Lend installs no certificate, can't read secure pages, never saves the sites
  you visit, and contacts nothing by itself.
- Phones can't reach the Mac itself or other devices on your network through
  Lend.
- Tested with an early version on one iPhone. **Android is untested.**

## Undo everything

1. On the phone, set **Configure Proxy** (Android: **Proxy**) to **Off** or
   **None** for your Wi-Fi network. If Lend is off or your Mac is asleep, pages
   may load slowly until you do.
2. On the Mac:

   ```bash
   lend quit
   ```

   ```bash
   uv tool uninstall lend
   ```

3. Delete the folder `~/Library/Application Support/lend`.

## Develop

```bash
make test lint
```

`uv run scripts/speed.py` compares its speed with tinyproxy's.

## Licence

[Apache-2.0](LICENSE)
