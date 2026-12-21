"""Entry point: python3 -m adsbmix [options]   (or  python3 -m adsbmix @file.conf)"""
import argparse
import asyncio
import logging
import os
import signal
import sys
import time

from . import __version__
from .framing import FORMAT_ALIASES, INPUT_FORMATS, OUTPUT_FORMATS
from .network import (Hub, OutputConnect, OutputServer, Source,
                      run_input_connect, start_input_server)
from .tracker import Tracker
from .web import WebServer, write_json_files

log = logging.getLogger("adsbmix")


class _ArgParser(argparse.ArgumentParser):
    def convert_arg_line_to_args(self, line):
        """@config file: one or more options per line, '#' = comment."""
        line = line.split("#", 1)[0].strip()
        return line.split() if line else []


def _fmt(name, allowed):
    name = FORMAT_ALIASES.get(name.lower(), name.lower())
    return name if name in allowed else None


def parse_input(spec, server):
    """[format:]host:port[:name]  (connect)   or   [format:]port[:name]  (server)."""
    parts = spec.split(":")
    fmt = _fmt(parts[0], INPUT_FORMATS) if parts else None
    if fmt:
        parts = parts[1:]
    else:
        fmt = "auto"
    try:
        if server:
            port = int(parts[0])
            name = parts[1] if len(parts) > 1 else None
            return fmt, None, port, name
        host, port = parts[0], int(parts[1])
        name = parts[2] if len(parts) > 2 else None
        return fmt, host, port, name
    except (IndexError, ValueError):
        raise SystemExit("invalid input specification: %r" % spec)


def parse_output(spec, server):
    """format:port  (server)   or   format:host:port  (connect)."""
    parts = spec.split(":")
    fmt = _fmt(parts[0], OUTPUT_FORMATS)
    if not fmt:
        raise SystemExit("unknown output format in %r (choices: %s; aliases: %s)"
                         % (spec, ", ".join(OUTPUT_FORMATS), ", ".join(FORMAT_ALIASES)))
    try:
        if server:
            return fmt, None, int(parts[1])
        return fmt, parts[1], int(parts[2])
    except (IndexError, ValueError):
        raise SystemExit("invalid output specification: %r" % spec)


def parse_location(s):
    for sep in (":", ","):
        if sep in s:
            try:
                lat, lon = (float(x) for x in s.split(sep, 1))
            except ValueError:
                break
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon
    raise SystemExit("invalid location: %r (expected lat:lon, e.g. 48.86:2.35)" % s)


def build_parser():
    p = _ArgParser(
        prog="adsbmix", fromfile_prefix_chars="@",
        description="Mixes several ADS-B/Mode S feeds (Beast, AVR, SBS, SBS-3) and "
                    "serves them again (Beast, AVR, SBS-30003, JSON, web map).",
        epilog="Example: python3 -m adsbmix --inConnect 127.0.0.1:30005 "
               "--inConnect beast:192.168.1.20:30005:roof --outServer sbs:35003 "
               "--outServer beast:35005 --web 8090 --location 48.86:2.35")
    g = p.add_argument_group("inputs")
    g.add_argument("--inConnect", "--inConnectId", action="append", default=[],
                   metavar="[FMT:]HOST:PORT[:NAME]",
                   help="connect to a source (FMT = auto|beast|avr|sbs|sbs3, default auto; "
                        "sbs3 = Kinetic SBS-1/SBS-3 binary, port 10001)")
    g.add_argument("--inServer", "--inServerId", action="append", default=[],
                   metavar="[FMT:]PORT[:NAME]",
                   help="listen on a port where receivers push their data")
    g.add_argument("--input-timeout", type=float, default=600, metavar="S",
                   help="reconnect after S seconds without data (0 = never)")
    g = p.add_argument_group("outputs")
    g.add_argument("--outServer", action="append", default=[], metavar="FMT:PORT",
                   help="output TCP server (FMT = beast|avr|avrmlat|sbs, alias msg=sbs)")
    g.add_argument("--outConnect", action="append", default=[], metavar="FMT:HOST:PORT",
                   help="push a feed to a remote server")
    g.add_argument("--bind", default="0.0.0.0", help="listen address (default 0.0.0.0)")
    g.add_argument("--web", type=int, metavar="PORT", help="enable the web map on this port")
    g.add_argument("--write-json", metavar="DIR",
                   help="write aircraft.json/receiver.json to this directory (dump1090 style)")
    g.add_argument("--write-json-every", type=float, default=1.0, metavar="S")
    g = p.add_argument_group("processing")
    g.add_argument("--location", type=parse_location, metavar="LAT:LON",
                   help="receiver location (local CPR decoding, distances)")
    g.add_argument("--max-range", type=float, metavar="KM",
                   help="reject positions more than KM from the receiver "
                        "(default 450 with --location, otherwise no limit)")
    g.add_argument("--dedup-window", type=float, default=1.0, metavar="S",
                   help="de-duplication window between sources (0 = off)")
    g.add_argument("--aircraft-timeout", type=float, default=300, metavar="S",
                   help="forget an aircraft after S seconds without messages")
    g = p.add_argument_group("misc")
    g.add_argument("--stats-every", type=float, default=60, metavar="S",
                   help="log statistics every S seconds (0 = never)")
    g.add_argument("-v", "--verbose", action="store_true")
    g.add_argument("--version", action="version", version="adsbmix " + __version__)
    return p


async def housekeeping(hub, args):
    tick = 0
    last_json = last_stats = 0.0
    while True:
        await asyncio.sleep(1)
        tick += 1
        now = time.time()
        if tick % 10 == 0:
            hub.tracker.expire(now)
            hub.prune(now)
            hub.update_rates(10)
        if args.write_json and now - last_json >= args.write_json_every:
            last_json = now
            try:
                write_json_files(hub, args.write_json)
            except OSError as e:
                log.warning("cannot write JSON: %s", e)
        if args.stats_every and now - last_stats >= args.stats_every:
            if last_stats:
                st = hub.stats()
                c = st["counters"]
                srcs = ", ".join("%s=%s%.0f/s" % (s["name"], "" if s["connected"] else "(disconnected) ",
                                                  s["rate"]) for s in st["sources"])
                log.info("aircraft %d (%d with position) | msgs %d ok %d bad %d duplicates %d | %s",
                         st["aircraft"], st["aircraft_with_pos"], c["messages"], c["good"],
                         c["bad"], c["duplicates"], srcs)
            last_stats = now


async def amain(args):
    max_range = args.max_range
    if max_range is None:
        max_range = 450.0 if args.location else 0.0
    tracker = Tracker(args.location, max_range, args.aircraft_timeout)
    hub = Hub(tracker, args.dedup_window)
    tasks, servers = [], []
    idle = args.input_timeout or None

    try:
        for spec in args.inConnect:
            fmt, host, port, name = parse_input(spec, server=False)
            src = Source(name or "%s:%d" % (host, port), fmt, "connect %s:%d" % (host, port), hub)
            hub.sources.append(src)
            tasks.append(asyncio.ensure_future(run_input_connect(src, host, port, idle)))
        for spec in args.inServer:
            fmt, _, port, name = parse_input(spec, server=True)
            src = Source(name or "listen:%d" % port, fmt, "server %s:%d" % (args.bind, port), hub)
            hub.sources.append(src)
            servers.append(await start_input_server(src, args.bind, port, idle))
        for spec in args.outServer:
            fmt, _, port = parse_output(spec, server=True)
            out = OutputServer(fmt, args.bind, port)
            servers.append(await out.start())
            hub.add_output(out)
        for spec in args.outConnect:
            fmt, host, port = parse_output(spec, server=False)
            out = OutputConnect(fmt, host, port)
            hub.add_output(out)
            tasks.append(asyncio.ensure_future(out.run()))
        if args.web:
            servers.append(await WebServer(hub, args.bind, args.web).start())
    except OSError as e:
        log.error("cannot open a port: %s", e)
        return 1

    if args.write_json:
        os.makedirs(args.write_json, exist_ok=True)
    tasks.append(asyncio.ensure_future(housekeeping(hub, args)))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGINT", None)):
        if sig is not None:
            try:
                loop.add_signal_handler(sig, stop.set)
            except (NotImplementedError, RuntimeError):
                pass                               # Windows: Ctrl+C -> KeyboardInterrupt
    log.info("adsbmix %s started: %d input(s), %d output(s)%s", __version__,
             len(hub.sources), len(hub.outputs), ", web :%d" % args.web if args.web else "")
    try:
        await stop.wait()
    finally:
        log.info("stopping...")
        for t in tasks:
            t.cancel()
        for s in servers:
            s.close()
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    if not args.inConnect and not args.inServer:
        build_parser().error("at least one input is required (--inConnect or --inServer)")
    try:
        return asyncio.run(amain(args))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
