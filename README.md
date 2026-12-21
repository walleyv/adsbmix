# adsbmix — complete guide (English)

*Version française : [LISEZMOI.md](LISEZMOI.md)*

**Download:** [latest release](https://github.com/walleyv/adsbmix/releases/latest)
(`.deb` package for Raspberry Pi / Debian, or `.tar.gz` archive).

adsbmix is an **ADS-B / Mode S feed mixer** for Linux and the Raspberry Pi.
It does the same job as ModeSMixer2:

- it collects messages from several receivers (dump1090, readsb, Kinetic
  SBS-1/SBS-3, other software);
- it merges them and removes duplicates;
- it decodes them and redistributes them in the usual formats (Beast, AVR,
  SBS-30003, JSON);
- it shows a live web map.

It is written in **pure Python 3 with no dependencies**: nothing to install with
`pip`. It runs on every Raspberry Pi and on any Linux with Python 3.7 or later.

---

## Contents

1. [Features](#1-features)
2. [Requirements](#2-requirements)
3. [Package contents](#3-package-contents)
4. [Copying the files to the Raspberry Pi](#4-copying-the-files-to-the-raspberry-pi)
5. [Installation](#5-installation)
6. [First setup](#6-first-setup)
7. [Configuration file and all options](#7-configuration-file-and-all-options)
8. [Input formats](#8-input-formats)
9. [Output formats and choosing ports](#9-output-formats-and-choosing-ports)
10. [Configuration examples](#10-configuration-examples)
11. [Web map and JSON API](#11-web-map-and-json-api)
12. [Managing the service](#12-managing-the-service)
13. [Upgrading and uninstalling](#13-upgrading-and-uninstalling)
14. [How it works](#14-how-it-works)
15. [Troubleshooting](#15-troubleshooting)
16. [Known limitations](#16-known-limitations)
17. [Tests, licence, history](#17-tests-licence-history)

---

## 1. Features

| Feature | Details |
|---|---|
| Multiple inputs | Outgoing connections to receivers (`--inConnect`) and listening ports where receivers push their data (`--inServer`). Automatic reconnection. |
| Input formats | Beast binary, AVR text (with or without timestamp), SBS‑1/BaseStation text (port 30003), Kinetic SBS‑1/SBS‑3 binary (port 10001). The format is detected automatically. |
| De-duplication | A message received by several receivers is forwarded only once. |
| Decoding | CRC check; DF0/4/5/11/16/17/18/20/21; callsign, category, altitude, airborne and surface positions (global and local CPR), speed, track, vertical rate, squawk, emergencies. |
| Outputs | TCP servers for Beast, AVR, timestamped AVR and SBS‑30003 (`--outServer`); push to a remote server (`--outConnect`). |
| Web | Live map (Leaflet/OpenStreetMap), aircraft table, status of inputs and outputs. |
| JSON | dump1090-style `aircraft.json`, served over HTTP or written to a folder (for tar1090/SkyAware). |
| Service | `.deb` package or install script, hardened systemd service, starts at boot. |

## 2. Requirements

- A Raspberry Pi (any model, including the Pi Zero) or another Linux computer:
  Raspberry Pi OS, Debian, Ubuntu… It was tested on Raspberry Pi OS Bookworm
  (Python 3.11).
- Python 3.7 or later. It is already present on Raspberry Pi OS; check with
  `python3 --version`.
- At least one data source: an RTL-SDR dongle with dump1090-fa or readsb, a
  Kinetic SBS-1/SBS-3 box, or any other receiver on the network.
- SSH access to the Pi to copy the files. To enable it:
  `sudo raspi-config` → *Interface Options* → *SSH* → *Enable*.

adsbmix does not drive a radio dongle itself: it reads what decoders produce.

## 3. Package contents

Two files are provided. You only need one installation method.

| File | Use |
|---|---|
| `adsbmix_1.1.1_all.deb` | **Recommended.** Debian package, installed with `apt`. |
| `adsbmix-1.1.1.tar.gz` | Full archive: source, tests, `install.sh` and `uninstall.sh` scripts, documentation. |

Once installed:

| Location | Contents |
|---|---|
| `/opt/adsbmix/adsbmix/` | The program |
| `/etc/adsbmix.conf` | The configuration (kept on upgrades) |
| `adsbmix.service` | The systemd service, in `/lib/systemd/system/` (`.deb` package) or `/etc/systemd/system/` (`install.sh` script) |
| `/usr/bin/adsbmix` (`.deb` package) or `/usr/local/bin/adsbmix` (script) | The `adsbmix` command |
| `/usr/share/doc/adsbmix/` (`.deb` package) or `/usr/local/share/doc/adsbmix/` (script) | The documentation |

The service runs as a dedicated system user, `adsbmix`, without administrator
rights.

## 4. Copying the files to the Raspberry Pi

Replace `pi` with the Pi's user name and `192.168.1.50` with its address.

**From Windows (PowerShell), macOS or Linux**: `scp` is already installed.

```
scp adsbmix_1.1.1_all.deb pi@192.168.1.50:~/
```

On the first connection, SSH asks you to confirm the Pi's fingerprint: type
`yes`. Then enter the Pi's password; nothing is shown while you type, which is
normal.

**Other ways:**

- **WinSCP** (Windows) or **FileZilla** in SFTP mode: drag and drop to the Pi.
- **USB stick**: copy the file, plug the stick into the Pi, then copy the file
  to your home folder.

## 5. Installation

### 5.1 With the .deb package (recommended)

On the Pi:

```
sudo apt install ./adsbmix_1.1.1_all.deb
```

The `./` is required: it tells `apt` that this is a local file. The
installation:

- creates the `adsbmix` system user;
- creates `/etc/adsbmix.conf`;
- enables and starts the service.

### 5.2 With the archive and the script

```
tar xzf adsbmix-1.1.1.tar.gz
cd adsbmix-1.1.1
python3 -m unittest discover -s tests     # optional: 16 tests, about 2 seconds
sudo sh install.sh
```

The script does the same as the package. It also checks that the service
started and, if not, prints the last lines of its log.

### 5.3 Without installing (trial)

```
tar xzf adsbmix-1.1.1.tar.gz
cd adsbmix-1.1.1
python3 -m adsbmix --inConnect 127.0.0.1:30005 --outServer sbs:35003 --web 8090
```

Stop with Ctrl+C.

### 5.4 Check

```
systemctl status adsbmix          # should say "active (running)"
journalctl -u adsbmix -n 20       # the last log lines
```

Then open `http://PI-ADDRESS:8090/` in a browser.

## 6. First setup

The default configuration reads a local decoder in Beast format on port 30005
(dump1090-fa, readsb). It opens the SBS 35003, Beast 35005 and AVR 35002
outputs, and the web map on port 8090.

1. Open the configuration: `sudo nano /etc/adsbmix.conf`.
2. Enter **the antenna position**, to within about 100 m:
   `--location 48.86:2.35`. If dump1090-fa is installed, it already knows it:
   `curl -s http://127.0.0.1:8080/data/receiver.json`.
3. Add your other receivers (`--inConnect` lines).
4. Save (Ctrl+O, Enter, Ctrl+X), then:
   `sudo systemctl restart adsbmix`.

## 7. Configuration file and all options

`/etc/adsbmix.conf` holds one or more options per line. Anything after a `#` is
a comment. The service reads it with `adsbmix @/etc/adsbmix.conf`. The same
options can also be used directly on the command line.

### Inputs

| Option | Description | Default |
|---|---|---|
| `--inConnect [FMT:]HOST:PORT[:NAME]` | Connects to a source. Repeatable. `FMT`: `auto`, `beast`, `avr`, `sbs`, `sbs3`. `NAME` is shown on the map and in the statistics. Alias: `--inConnectId`. | `FMT=auto` |
| `--inServer [FMT:]PORT[:NAME]` | Listens on a port where receivers push their data. Repeatable. Alias: `--inServerId`. | |
| `--input-timeout S` | Reconnects if a source is silent for S seconds. `0` = never. | 600 |

### Outputs

| Option | Description | Default |
|---|---|---|
| `--outServer FMT:PORT` | Output TCP server. Repeatable. `FMT`: `beast`, `avr`, `avrmlat`, `sbs` (alias `msg`). | |
| `--outConnect FMT:HOST:PORT` | Connects to a remote server and sends it the feed. Repeatable. | |
| `--bind ADDRESS` | Listening address of all servers. `127.0.0.1` = local access only. | 0.0.0.0 |
| `--web PORT` | Enables the web map and the JSON API. | off |
| `--write-json FOLDER` | Writes `aircraft.json` and `receiver.json` to this folder. With the service, only `/run/adsbmix` is writable. | |
| `--write-json-every S` | JSON write interval. | 1 |

### Processing

| Option | Description | Default |
|---|---|---|
| `--location LAT:LON` | Antenna position, in decimal degrees. If the latitude is negative, write `--location=-33.86:151.2`. | none |
| `--max-range KM` | Rejects positions further than this from the antenna. | 450 with `--location`, otherwise none |
| `--dedup-window S` | De-duplication window between sources. `0` = off. | 1.0 |
| `--aircraft-timeout S` | Forgets an aircraft after S seconds without a message. | 300 |

### Miscellaneous

| Option | Description | Default |
|---|---|---|
| `--stats-every S` | Summary in the log every S seconds. `0` = never. | 60 |
| `-v`, `--verbose` | Detailed log. | |
| `--version` | Shows the version. | |
| `-h`, `--help` | Help. | |
| `@FILE` | Reads options from a file. | |

## 8. Input formats

| Format | Usual port | Produced by | Notes |
|---|---|---|---|
| `beast` | 30005 | dump1090, readsb, Radarcape, modesbeast | The most complete format: timestamp and signal level. **Preferred.** |
| `avr` | 30002 | dump1090, rtl1090 | Text `*8D...;`, with or without timestamp (`@`, `%`, `<`). |
| `sbs` | 30003 | dump1090, BaseStation, VRS, ModeSMixer | Already decoded data. It feeds the map, the JSON and the SBS output, but **not** the Beast or AVR outputs. |
| `sbs3` | 10001 | Kinetic SBS-1, SBS-1e, SBS-3 | Kinetic binary frames (see below). |
| `auto` | | | Default. adsbmix tries each format on the first bytes received and keeps the one that recognises the most messages. |

**Kinetic SBS-1 / SBS-3.** The box sends `10 02 … 10 03` frames followed by a
CRC-16. It replaces the Mode S parity with zeros or with the aircraft address.
adsbmix recomputes the real parity, so the messages come out in Beast, AVR or
SBS exactly like dump1090's, and duplicates with other receivers are removed.
About 25 % of SBS-3 messages are rejected: they are doubtful receptions that
the box forwards anyway. This is normal.

## 9. Output formats and choosing ports

| Format | Contents | For |
|---|---|---|
| `sbs` | BaseStation text `MSG,…` ("30003" format) | Virtual Radar Server, PlanePlotter, BaseStation, scripts |
| `beast` | Beast binary, raw messages | dump1090/readsb `--net-connector`, tar1090, feeder sites |
| `avr` | Text `*…;` | Older software |
| `avrmlat` | Text `@<timestamp>…;` | Software that expects the timestamp |

**Watch out for ports already in use.** A Pi that feeds sharing sites uses many
ports. If adsbmix tries to open one that is taken, the service stops with
"address already in use". Before choosing, list the ports in use:

```
sudo ss -ltnp
```

Ports often taken:

| Ports | Program |
|---|---|
| 80, 8080 | lighttpd (SkyAware / tar1090 maps) |
| 30002, 30003, 30004, 30005, 30104 | dump1090-fa / readsb |
| 30005 | fr24feed (when it decodes itself) |
| 30053–30055 | pfclient (Plane Finder) |
| 30105, 30106 | fa-mlat-client (FlightAware) |
| 30154, 30157, **31003** | feed-adsbx, mlat-client (ADS-B Exchange) |
| 32004–32459 | rbfeeder (RadarBox) |
| 8754 | fr24feed (web interface) |

The default ports **35002, 35003, 35005** and **8090** are free on a typical
installation.

## 10. Configuration examples

**A single local decoder**

```
--inConnect beast:127.0.0.1:30005:local
--outServer sbs:35003
--web 8090
--location 48.86:2.35
```

**Local decoder + Kinetic SBS-3 box**

```
--inConnect beast:127.0.0.1:30005:local
--inConnect sbs3:192.168.1.30:10001:sbs3
--outServer sbs:35003
--outServer beast:35005
--web 8090
--location 48.86:2.35
```

**Several Raspberry Pis at different sites** (on the central Pi)

```
--inConnect beast:192.168.1.21:30005:north
--inConnect beast:192.168.1.22:30005:south
--inConnect beast:10.8.0.5:30005:cabin
--outServer beast:35005
--web 8090
```

**Remote receivers push to the central Pi** (useful behind NAT). On the
central Pi:

```
--inServer beast:35104:remote
```

On each remote Pi, with dump1090-fa:
`--net-connector CENTRAL-IP,35104,beast_out`. With readsb:
`--net-connector=CENTRAL-IP,35104,beast_out`.

**Send the mix to a server**

```
--outConnect beast:server.example.org:30004
```

**Feed tar1090 / SkyAware through files**

```
--write-json /run/adsbmix
```

## 11. Web map and JSON API

The map is at `http://PI-ADDRESS:PORT/`. It shows:

- aircraft coloured by altitude, with their trails;
- 100, 200 and 300 km rings around the antenna (when `--location` is set);
- a sortable table (click a header); clicking a row centres the map on the aircraft;
- the status of each source and the number of clients of each output.

The page is in English, or in French when the browser is set to French.

Map tiles come from the Internet (OpenStreetMap). Without Internet access on
the browser side, only the table is shown.

| Address | Contents |
|---|---|
| `/data/aircraft.json` | Aircraft, in dump1090 format (see below) |
| `/data/receiver.json` | Version, antenna position |
| `/data/stats.json` | Counters, sources, outputs |

Fields of each aircraft in `aircraft.json`:

| Field | Description |
|---|---|
| `hex` | ICAO address (a leading `~` = non-ICAO address, TIS-B) |
| `flight` | Callsign |
| `alt_baro` | Barometric altitude in feet, or `"ground"` |
| `alt_geom` | GNSS altitude in feet |
| `gs`, `ias`, `tas` | Ground speed, indicated and true airspeed (knots) |
| `track`, `heading` | Track and heading (degrees) |
| `baro_rate`, `geom_rate` | Vertical rate (feet/minute) |
| `squawk`, `emergency`, `category` | Transponder code, emergency type, category (A0…D7) |
| `lat`, `lon`, `seen_pos` | Position and age of the position (seconds) |
| `r_dst` | Distance from the antenna (km) |
| `alert`, `spi` | Alert and ident flags |
| `messages`, `seen`, `rssi` | Message count, age of the last message, signal level (dBFS) |
| `sources` | Names of the sources that see this aircraft |

## 12. Managing the service

```
sudo systemctl status adsbmix      # status
sudo systemctl restart adsbmix     # restart (after changing the configuration)
sudo systemctl stop adsbmix        # stop
sudo systemctl disable adsbmix     # do not start at boot any more
journalctl -u adsbmix -f           # live log (Ctrl+C to quit)
```

The log prints a summary every `--stats-every` seconds: number of aircraft,
valid and invalid messages, duplicates and the rate of each source.

## 13. Upgrading and uninstalling

**.deb package**

```
sudo apt install ./adsbmix_NEW_VERSION_all.deb   # upgrade, configuration kept
sudo apt remove adsbmix                          # uninstall, keep /etc/adsbmix.conf
sudo apt purge adsbmix                           # also remove the configuration and the user
```

**Archive**

```
sudo sh install.sh                 # from the new version's folder
sudo sh uninstall.sh               # uninstall, keep the configuration
sudo sh uninstall.sh --purge       # also remove the configuration and the user
```

## 14. How it works

- **Validation.** DF11, DF17 and DF18 messages carry a full CRC and are checked
  directly. DF0, DF4, DF5, DF16, DF20 and DF21 hide the aircraft address in the
  CRC: they are accepted only for an aircraft already identified within the
  last minute, as dump1090 does.
- **De-duplication.** An identical message received from *another* source less
  than `--dedup-window` seconds earlier is dropped. Repeats from the same
  source are kept, because they are real retransmissions by the aircraft.
- **Positions.** Global decoding uses an even/odd message pair received less
  than 10 s apart. Local decoding uses a single message, relative to the
  aircraft's last known position or to `--location`. A position that would
  imply an impossible speed is rejected.
- **Slow clients.** An output client that cannot keep up (more than 2 MB
  waiting) is disconnected so that it does not slow the others down.

## 15. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Service failed, log says `address already in use` | An output port is already taken. Run `sudo ss -ltnp`, pick a free port in `/etc/adsbmix.conf`, then restart the service. |
| Log says `cannot connect to …` | The source is off, the address or port is wrong, or a firewall is blocking. Test with `nc -vz HOST PORT`. adsbmix retries by itself. |
| No aircraft on the map, but aircraft in the table | No Internet access in the browser (map tiles), or no position yet: wait a few seconds or set `--location`. |
| No distance shown | Set `--location`. |
| Many "invalid" messages at start-up | Normal: Mode S replies are rejected until the aircraft has been identified. The rate drops afterwards. |
| About 25 % rejected on an `sbs3` source | Normal (see section 8). |
| `Permission denied` with `scp` or `ssh` | Wrong password or user name. Recent Raspberry Pi OS has no default password: it is the one chosen in Raspberry Pi Imager. |
| `sudo apt install adsbmix_…deb` cannot find the package | Put `./` in front of the file name. |
| An `auto` source is not recognised | Specify the format, for example `beast:` or `sbs3:`. |

For a detailed diagnosis, stop the service and run adsbmix by hand:

```
sudo systemctl stop adsbmix
adsbmix @/etc/adsbmix.conf -v
```

## 16. Known limitations

- Beast timestamps are passed through unchanged. After mixing several
  receivers they can no longer be used for multilateration (MLAT). For MLAT,
  feed each MLAT client from its own receiver.
- A text SBS source does not feed the Beast and AVR outputs, because it does
  not contain the raw messages.
- The SBS-3 provides neither a usable timestamp nor a signal level.
- Metric altitudes (M bit) and Comm-B messages other than identification
  (BDS 2,0) are not decoded.
- IPv6 is not supported in `--inConnect` and `--outConnect` addresses.

## 17. Tests, licence, history

- Tests: `python3 -m unittest discover -s tests -v`, from the archive folder.
  They cover the decoder, the formats and a full network run.
- Licence: GNU GPL version 3 (`LICENSE` file). You may use, modify and
  redistribute adsbmix freely; any modified version you distribute must stay
  under the same licence, with its source code.
- Source code and issue tracker: https://github.com/walleyv/adsbmix
- Version history: `CHANGELOG.md`.
