# Changelog

## 1.1.1 — 2026-12-21

- Log messages, command-line help, scripts, configuration file and code
  comments are now in English.
- The web map is in English, or in French when the browser is set to French.

## 1.1.0 — 2026-12-21

- **New:** Kinetic SBS-1/SBS-3 binary input (`sbs3`, port 10001), with Mode S
  parity reconstruction so its messages de-duplicate against other receivers.
- More reliable format auto-detection: every format is tried on the first
  bytes received and the best match is kept.
- Default ports changed to 35002/35003/35005 and 8090, to avoid conflicts with
  dump1090, readsb and MLAT clients.
- Licensed under the GNU GPL v3.
- `.deb` package, `adsbmix` command, `uninstall.sh`, full documentation in
  English (README.md) and French (LISEZMOI.md).

## 1.0.0 — 2026-12-20

- First release: Beast, AVR and SBS inputs and outputs; de-duplication;
  ADS-B/Mode S decoding; web map; systemd service.
