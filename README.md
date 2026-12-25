<p align="center"><img src="https://raw.githubusercontent.com/alenjosesr/lend/main/docs/design/logo.svg" width="96" alt=""></p>

# Lend

Use your Mac's connection on your phone, VPN included.

Lend runs on your Mac. You scan a code, choose **Allow**, and change one Wi-Fi
setting on the phone. The phone's web traffic then goes through your Mac, so
sites that need your Mac's VPN open on the phone too.

![Lend's terminal screen: sharing is on, an iPhone is in use, and recent sites show whether they used the VPN](https://raw.githubusercontent.com/alenjosesr/lend/main/docs/images/on.png)

**Early release, for macOS.** Still to come: pausing when the VPN drops,
choosing which sites use the Mac, a browser page and Linux. The plan is in
[the design](https://github.com/alenjosesr/lend/blob/main/docs/adr/0001-lend.md).

## Install

You need a Mac and [uv](https://docs.astral.sh/uv/).

```bash
uv tool install lend
```

To see it first, without sharing anything:

```bash
uvx lend --demo
```

## Use

```bash
lend
```

![A code to scan, beside short instructions](https://raw.githubusercontent.com/alenjosesr/lend/main/docs/images/code.png)

1. Scan the code with your phone's camera.
2. Check that both screens show the same two words, then press `y` on the Mac.
3. Follow the steps on the phone and tap **Check my phone**.

The first time, macOS may ask whether Python may accept incoming connections.
Phones can connect only if you allow it. That permission belongs to Python, so
it also covers other scripts run by the same Python.

| Command | What it does |
|---|---|
| `lend` | Turns sharing on and opens the screen |
| `lend --for 30m` | The same, for `30m`, `2h`, `8h` or `always`. Lend remembers it; it starts at `2h` |
| `lend --plain` | The same with plain lines, for example for a screen reader |
| `lend status` | Shows whether sharing is on. `--json` is for scripts |
| `lend phones` | Lists the phones you allowed. `lend phones remove NAME` removes one |
| `lend off` | Stops sharing |
| `lend quit` | Stops the background program as well |

Recent macOS hides nearby devices from some copies of Python, including the ones
`uv` installs. Lend then can't remember a phone: it's allowed until Lend turns
off, the Mac sleeps or the network changes. After that, scan the code again. The
phone's proxy setting stays as it is.

On the screen, the keys are listed at the bottom: `a` adds a phone, `o` turns
sharing on or off, `t` changes the time, `x` removes a phone, `l` switches
between light and dark, and `q` closes the screen.

**Closing the screen doesn't stop sharing.** Press `o` or run `lend off` for
that. It also turns off by itself when the time is up.

## Know before you use it

- **When you stop using Lend, set the phone's Configure Proxy to Off.** Until
  then, pages may not load on the phone while Lend is off or your Mac is asleep.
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
- Lend installs no certificate, can't read secure pages, and contacts nothing by
  itself. The recent sites on its screen are only in memory, and are forgotten
  when Lend turns off.
- Phones can't reach the Mac itself or other devices on your network through
  Lend.
- Tested on one iPhone. **Android is untested.**

## Undo everything

1. On the phone, set **Configure Proxy** (Android: **Proxy**) to **Off** or
   **None** for your Wi-Fi network. If Lend is off or your Mac is asleep, pages
   may not load until you do.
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

`make e2e` tries everything with containers that play a Mac, a phone, a stranger
and two sites, on networks with no way out.

`uv run scripts/speed.py` compares its speed with tinyproxy's.

## Licence

[Apache-2.0](https://github.com/alenjosesr/lend/blob/main/LICENSE)
