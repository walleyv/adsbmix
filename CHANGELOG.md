# Historique / Changelog

## 1.1.0 — 2026-12-21

- **Nouveau / New :** entrée binaire Kinetic SBS-1/SBS-3 (`sbs3`, port 10001),
  avec reconstruction de la parité Mode S / with Mode S parity reconstruction.
- Détection automatique du format plus fiable : chaque format est essayé sur
  les premiers octets reçus / more reliable auto-detection: every format is
  tried on the first bytes received.
- Ports par défaut 35002/35003/35005 et 8090, pour éviter les conflits avec
  dump1090, readsb et les clients MLAT / default ports changed to avoid
  conflicts with dump1090, readsb and MLAT clients.
- Licence GNU GPL v3 / GNU GPL v3 licence.
- Paquet `.deb`, commande `adsbmix`, script `uninstall.sh`, documentation
  complète en français et en anglais / `.deb` package, `adsbmix` command,
  `uninstall.sh`, full French and English documentation.

## 1.0.0 — 2026-12-20

- Première version / first release : entrées Beast, AVR, SBS ; sorties Beast,
  AVR, SBS ; déduplication ; décodage ADS-B/Mode S ; carte web ; service
  systemd / Beast, AVR, SBS inputs and outputs; de-duplication; ADS-B/Mode S
  decoding; web map; systemd service.
