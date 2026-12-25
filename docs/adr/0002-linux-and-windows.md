# ADR 0002: Lend on Linux and Windows

- **Status:** Proposed
- **Date:** 2026-12-25
- **Owner:** Alen Joses R
- **Builds on:** [ADR 0001](0001-lend.md), which chose Linux after macOS and left Windows for
  later. Everything it decides about safety and privacy applies here unchanged.
- **Decides:** how Lend supports three systems, in what order, what each must prove before
  release, and what stays the same everywhere

## 1. Summary

Lend works on macOS, then Linux, then Windows, as **one package with one engine**. Only a
small part differs: the questions Lend asks the operating system. Each system gets its own
version of that part, and all of them pass the same tests.

- **Linux is the smaller step.** Most of Lend already passes its tests there.
- **Windows is a bigger one.** Lend can't start there today, and its private channel, file
  protection and firewall all need their own answers.
- **A system counts as supported only after a real computer, VPN and phone have worked.**
  Until then Lend calls it "experimental".

## 2. Where Lend stands today

Checked on 2026-12-25 with version 0.1.1.

| | Linux | Windows |
|---|---|---|
| Installs | Yes, tried in a container | Expected; not tried |
| Tests | 7 of 228 are skipped, because they need a Mac. The rest pass | Never run |
| Container test | A phone, a VPN and a stranger behave correctly, with a stand-in for the system part | – |
| `lend` | Shares nothing and says "This Mac isn't on Wi-Fi or Ethernet", which is misleading | Can't start: `cli.py` and `control.py` import `termios` and `fcntl`, which Windows doesn't have |

ADR 0001 says `system` is the only part that differs. Reading the code for this ADR found
five places where that isn't true yet:

| Where | What is tied to the Mac or to Unix |
|---|---|
| `control.py` | Always uses `MacSystem`; the private channel is a Unix socket; one engine at a time through `fcntl`; stopping through a Unix signal |
| `control.py`, the clock | Counts time asleep only on a Mac. On Linux the same clock stops during sleep, so the turn-off timer and the sleep check would both be wrong |
| `cli.py` | Reads single keys and clears early typing through `termios`; asks macOS about reduced motion |
| `settings.py` | The Mac's folder, and Unix file permissions |
| Words on screen | "This Mac", "macOS asks" |

## 3. Decision

1. **One package, one engine, one screen.** `pip install lend` and `uv tool install lend` are
   the same everywhere. No separate Linux or Windows edition.
2. **Everything that differs moves into `system/`:** `macos.py`, `linux.py` and `windows.py`,
   chosen once at the start. The rest of Lend never checks which system it's on.
3. **No new dependencies in the engine.** Linux answers come from `/sys` and the `ip` command.
   Windows answers come from Windows' own functions through Python's `ctypes`.
4. **Same rules on every system.** Two words and a yes before a phone connects, the same
   blocked addresses, and no saved site names. If a system can't do one of them, Lend
   doesn't share there.
5. **Lend never changes the firewall, network or VPN,** and never asks for administrator
   rights. It explains what to allow.
6. **An unsupported system gets a clear message,** never a guess: "Lend can't share from this
   computer yet. `lend --demo` works."

## 4. How each system answers

The last column says how sure this is. **Documented** means the system's own documentation
says so. **To check** means it must be tried on a real computer first (section 7).

### 4.1 Linux

| Question | Answer | How sure |
|---|---|---|
| Which addresses and networks? | `ip -json address` | Documented |
| Which one do phones reach? | The one with the default route, if it's real hardware (`/sys/class/net/NAME/device`). Never Docker, bridge or virtual ones | To check |
| Which are VPNs? | `tun`, `ppp` and WireGuard interfaces | To check with real VPNs |
| Which device has this address? | `ip -json neigh` | Documented |
| Same network as before? | The router's hardware address, as on the Mac | Documented |
| Name for phones | `NAME.local` only if Avahi runs, otherwise the number address | To check |
| Stay awake | `systemd-inhibit --what=idle:sleep`; without it, Lend says the computer may sleep | Documented; permission to check |
| Time including sleep | `CLOCK_BOOTTIME` | Documented |
| Firewall | `ufw` or `firewalld` may block port 8899. Lend shows the exact command and doesn't run it | To check |
| Private files | `~/.local/state/lend`, readable only by you, as on the Mac | Known |

### 4.2 Windows

| Question | Answer | How sure |
|---|---|---|
| Which addresses and networks? | `GetAdaptersAddresses` | Documented |
| Which one do phones reach? | `GetBestInterfaceEx`, limited to Wi-Fi and Ethernet | To check |
| Which are VPNs? | Adapter types "tunnel" and "PPP". Some VPN apps look like ordinary Ethernet, so the type alone isn't enough | **To check first** |
| Which device has this address? | `GetIpNetTable2` | Documented |
| Name for phones | The number address, unless `.local` names prove reliable | To check |
| Stay awake | `SetThreadExecutionState`, on only while sharing. Microsoft warns that holding it drains a modern laptop's battery even with the lid closed, so it goes with the turn-off timer | Documented |
| Time including sleep | `GetTickCount64` | Documented |
| Single keys | `msvcrt`; the terminal screen itself comes from Textual | To check |
| Private files | `%LOCALAPPDATA%\lend`, which other ordinary users can't read | To check |

**The Windows firewall needs care.** Windows asks when a program first listens. Microsoft's
documentation says that if the person **isn't an administrator, it creates block rules
whatever they answer**. That is common on work laptops, which are also where the VPNs are.
Lend must say this plainly and name the rule to change. It must not suggest turning the
firewall off.

### 4.3 The private channel on Windows

The screens talk to the engine through a socket file that only you can open. Python's
standard event loops don't support that on Windows.

| Option | For | Against |
|---|---|---|
| **A connection inside the computer, with a secret (chosen)** | Uses only documented Python; the same code can be tested on every system | Any program on the computer can knock, so both sides must prove they know the secret |
| A named pipe | Windows' usual way | By default everyone may read from it, so it needs its own permissions through `ctypes`; Python's support for it isn't documented |

Rules for the chosen way:

- A new random secret each time the engine starts, in the private folder.
- **Both sides prove it before anything else is said,** without sending it. Otherwise another
  program could take the port first and pretend to be the engine.
- It doesn't speak HTTP, so a web page can't talk to it.
- Phones can't reach it: Lend already refuses connections to the computer itself.

macOS and Linux keep the socket file, which is simpler and stronger.

## 5. What people see

The words follow the computer: "This Mac", "This PC", or "This computer" on Linux. The
colours, keys and steps stay the same, and so does everything on the phone.

The main line becomes "Your computer's connection, on your phone" when Linux is released, not
before.

## 6. Order and roadmap

| Step | Scope | Done when |
|---|---|---|
| **A. Prepare** | Move the five places in section 2 into `system/`. Clear message on unsupported systems. Tests run on Windows in CI | Nothing changes on a Mac, and `lend --demo` runs on all three |
| **B. Linux, experimental** | `linux.py`, the firewall message, `.local` or number address | The container test passes with the **real** Linux part, not the stand-in |
| **C. Linux, supported** | Fixes from real use | Section 7 passes on a real Linux computer |
| **D. Windows check** | A small throwaway program that answers the "to check" rows | The VPN and firewall rows have an answer, and this ADR is updated |
| **E. Windows, experimental** | `windows.py`, the private channel, file protection | All tests pass on Windows in CI, including ones that attack the channel |
| **F. Windows, supported** | Fixes from real use | Section 7 passes on a real Windows computer |

**Two things come before B:** pausing when the VPN drops, and turning off without breaking the
phone's internet. They affect everyone who uses Lend today, and building them once is cheaper
than fixing them on three systems. Step A can happen at any time.

Nothing planned in ADR 0001 is dropped. The menu bar app stays Mac-only.

## 7. Proof before "supported"

On a real computer, with a real VPN and an iPhone or Android phone:

1. A phone connects by scanning, comparing and allowing.
2. A normal site and a VPN site both open, and Lend marks each one correctly.
3. A phone that wasn't allowed gets nothing.
4. The computer sleeps and wakes, and Lend says what is true.
5. The timer turns Lend off on time, including after sleep.
6. `lend quit` leaves the network, VPN and firewall as they were.

**Automatic tests** run on Mac, Linux and Windows for every pull request. They use the same
list of questions for each system, so all three must give the same kind of answers. GitHub's
computers have no Wi-Fi, phone or work VPN, so they can't replace the list above.

**Releases** are built once, on Linux, and only after the tests passed on every supported
system for that exact commit.

## 8. Not included

- **Windows Subsystem for Linux (WSL).** Its network is normally hidden behind Windows, so
  phones can't reach it. People there should use Lend for Windows.
- **Lend on a server, in a container or on a router.** Lend needs a person to approve a phone.
- **Getting around a company's rules.** If a work computer blocks incoming connections, Lend
  says so and stops there.
- **Older systems.** The exact versions are chosen in steps C and F, from what was tested.

## 9. Alternatives considered

| Instead of | Considered | Why not |
|---|---|---|
| Linux first | Windows first | Probably more people, but much more new work, and Linux forces the same clean-up first |
| One package | A package for each system | Three places to fix every security problem |
| Asking the system directly | `psutil` | It lists addresses but not routes or neighbours, so the hard part would remain, plus a dependency |
| Python | Rewriting the engine in Go or Rust | One file to install is attractive, but it throws away a tested engine. Worth another look if installing Python proves to be what stops people |
| "Experimental" first | Waiting until everything is proven | People with other VPNs can find problems that one owner can't |

## 10. Risks

| Risk | What we do |
|---|---|
| A VPN isn't recognised on Windows, so Lend shares it without asking first | Check first (step D). If Lend can't tell, it asks before sharing |
| Another program on Windows talks to the engine | Both sides prove the secret; tests attack it |
| Every feature costs three times the testing | The shared part stays large and `system/` stays small |
| No Linux or Windows computer, VPN and phone to test with | Stay "experimental" and say so |
| Someone uses it where it isn't allowed | Same rule as ADR 0001, 7.4: check with whoever runs the VPN |

## 11. Questions for the owner

1. **Which computers can you test on?** "Supported" needs a real Linux and a real Windows
   computer. Without them, both stay "experimental".
2. **Is it fine that the two fixes come before Linux?** This ADR recommends it.

## 12. References

- Python, [asyncio on Windows](https://docs.python.org/3/library/asyncio-platforms.html): no
  Unix sockets or signal handlers
- Linux, [clock_gettime](https://man7.org/linux/man-pages/man3/clock_gettime.3.html) and
  [systemd-inhibit](https://man7.org/linux/man-pages/man1/systemd-inhibit.1.html)
- Microsoft:
  [adapter types](https://learn.microsoft.com/en-us/windows/win32/api/iptypes/ns-iptypes-ip_adapter_addresses_lh),
  [GetIpNetTable2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getipnettable2),
  [GetBestInterfaceEx](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getbestinterfaceex),
  [staying awake](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate),
  [time and sleep](https://learn.microsoft.com/en-us/windows/win32/sysinfo/windows-time),
  [firewall rules](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/rules),
  [named pipes](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createnamedpipea),
  [WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking)
