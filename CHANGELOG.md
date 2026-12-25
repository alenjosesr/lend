# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-12-25

The first release, for macOS. 0.1.0 was tagged but never published.

### Added

- `lend`: share your Mac's connection with your phone, VPN included. Scan a code, check two
  words, and allow the phone.
- A colourful terminal screen: live speed, the phones in use, and recent sites with the
  path each one took. Dark and light, by keyboard or mouse.
- `lend --demo` to try the screen without sharing anything, and `lend --plain` for plain
  lines.
- `lend status`, `lend phones`, `lend off` and `lend quit`, and an automatic turn-off.

### Known limits

- Lend can't pause sharing when the VPN drops.
- After Lend turns off, pages may not load on the phone until its **Configure Proxy** is
  set to **Off**.
- Tested on one iPhone. Android is untested.
