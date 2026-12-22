# ADR 0001: review history

[ADR 0001](0001-lend.md) was reviewed by its author, Claude, on 2026-12-22,
before any app code. Nobody else has reviewed it. The ADR holds the current rules; this
file is history only.

## Before writing: tests that changed the design

| Assumed | Found | Change |
|---|---|---|
| The default route shows whether a VPN is on | It stayed on Wi-Fi with the VPN on | Detect tunnels by address, and label each connection (6.5) |
| "Everything" sends personal browsing through the VPN | Not with a split VPN | The panel says which kind it is (6.4) |
| The guard can pause by closing the port or refusing | The request goes direct | Hold connections open instead (6.6) |
| The phone goes direct whenever Lend is off | Only while the Mac is awake | Keep awake, warnings, and check G3 (6.7) |

## Round 1: logic and safety

- **Held requests were closed when the VPN returned.** That would have sent
  the retry direct. They are now continued (6.6).
- **A failed VPN lookup returned an error**, which also sends the phone
  direct. It is now held (6.6).
- **There was a gap between the VPN dropping and macOS reporting it.** The VPN
  is now checked at the moment of use (6.6).
- **Auto-off during a pause** would have released everything. It now waits
  (6.6).
- **Connection limits** didn't say what happens when full. New connections
  wait (6.2).
- **Private addresses always went direct**, which broke VPN sites opened by
  address. Only the shared Wi-Fi network does now (6.4).
- **Setup stopped if the panel closed** while the user picked up the phone.
  It now carries on (6.1).
- **Two audience claims were wrong.** A Wi-Fi login that allows one device
  would often block the phone from the Mac too, so it was removed. "A site
  only the Mac can reach" suggested the Mac's own services, which are blocked.

## Round 2: rereading the changes

- **The VPN's domain list disappears when the VPN drops**, just when the guard
  needs it. It is now remembered (6.6).
- **Learning sites from use** can't work in **My sites** mode, since the Mac
  never sees unlisted sites (6.4).
- **A name could be looked up on ordinary DNS** after the VPN dropped. The
  check now comes before the lookup (6.6).

## Round 3: Python command instead of a Swift app

The owner asked for a command that anyone can install, a terminal screen in
the style of Claude Code, an optional browser page, and Android.

- The engine, code layout, packaging and roadmap changed. No feature was
  removed; the menu bar app moved to phase 7.
- **New risks:** a browser page that controls Lend, other users of the same
  Mac, and sharing that outlives a closed terminal. Each has an answer (7.1,
  8.1).
- **A new speed check (P1)** decides whether Python is fast enough before the
  engine is built.
- **The first phone result was misleading.** "Site A loaded while held" looked
  like a leak, but the phone wasn't using the Mac yet. The test page now
  checks this first.
- If the guard leaks on a phone, the owner decides what happens. The ADR no
  longer removes it automatically.

## Round 4: first full iPhone run

- **The guard held** on a real iPhone, so it stays.
- **Turning off by closing the port was wrong.** A Mac in stealth mode ignores
  closed ports, and the phone stalls. Lend now hangs up instead (6.7).
- **Refusing with a 403 was wrong for phones.** The Mac goes around it; the
  iPhone didn't within 15 s (6.2).
- **A changed IP address silently lost approval.** It now follows the hardware
  address (6.3).
- **Ruled out:** one failed site making Apple's networking skip the proxy for
  every site. Tested on the Mac with four kinds of failure; it doesn't.

## Round 5: second iPhone run and speed

- **A VPN site works** through Lend's own proxy, and the guard held again.
- **Python is fast enough**: about eight times tinyproxy on the same Mac.
- **"Lend off" is not solved.** It took 8.6 s once and over 12 s once.
- **The sleep result was corrected.** It was reported as working, but the
  Mac's log shows only the screen turned off.

## Checked by running it

- The example PAC script, through Apple's own engine: listed sites go to the
  Mac, and a lookalike (`notexample.com`) does not.
- Text contrast in both themes: lowest 5.41, where WCAG AA needs 4.5.

## Not checked

- On an iPhone: a sleeping Mac, and G4 to G7. On Android: anything.
- The other apps in 2.3, which were judged from their listings.
- Whether the name is a trademark.
