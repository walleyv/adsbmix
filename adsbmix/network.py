"""Entrées/sorties réseau et « hub » qui mélange toutes les sources."""
import asyncio
import logging
import socket
import time

from .decoder import decode
from .framing import (encode_avr, encode_avrmlat, encode_beast, encode_sbs,
                      make_parser, parse_sbs, sbs_dedup_key)

log = logging.getLogger("adsbmix")

MAX_CLIENT_BUFFER = 2 * 1024 * 1024   # client trop lent -> déconnecté


def _keepalive(writer):
    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except OSError:
            pass


class Source:
    """Une entrée (connexion sortante ou serveur d'écoute)."""

    def __init__(self, name, fmt, desc, hub):
        self.name = name
        self.fmt = fmt
        self.desc = desc
        self.hub = hub
        self.connected = 0
        self.detected = None
        self.messages = 0
        self.good = 0
        self.bad = 0
        self.dups = 0
        self.bytes = 0
        self.rate = 0.0
        self._last_count = 0
        self.last_data = None

    def process(self, events):
        hub = self.hub
        for ev in events:
            if ev[0] == "modes":
                hub.on_modes(ev[1], ev[2], ev[3], self)
            else:
                hub.on_sbs(ev[1], self)

    def stats(self):
        return {"name": self.name, "desc": self.desc, "format": self.fmt,
                "detected": self.detected, "connected": self.connected,
                "messages": self.messages, "good": self.good, "bad": self.bad,
                "duplicates": self.dups, "bytes": self.bytes,
                "rate": round(self.rate, 1),
                "last_data": round(time.time() - self.last_data, 1)
                if self.last_data else None}

    async def pump(self, reader, idle_timeout):
        """Lit un flux jusqu'à sa fermeture."""
        parser = make_parser(self.fmt)
        while True:
            if idle_timeout:
                data = await asyncio.wait_for(reader.read(65536), idle_timeout)
            else:
                data = await reader.read(65536)
            if not data:
                return
            self.bytes += len(data)
            self.last_data = time.time()
            self.process(parser.feed(data))
            if self.detected is None and getattr(parser, "detected", None):
                self.detected = parser.detected
                log.info("[%s] format détecté : %s", self.name, self.detected)


class Hub:
    def __init__(self, tracker, dedup_window=1.0):
        self.tracker = tracker
        self.dedup_window = dedup_window
        self.sources = []
        self.outputs = []
        self.sinks = {"beast": [], "avr": [], "avrmlat": [], "sbs": []}
        self._seen = {}
        self.started = time.time()
        self.counters = {"messages": 0, "good": 0, "bad": 0, "duplicates": 0,
                         "modeac": 0, "sbs": 0}

    def add_output(self, out):
        self.outputs.append(out)
        self.sinks[out.fmt].append(out)

    def _emit(self, fmt, data):
        for s in self.sinks[fmt]:
            s.send(data)

    def _is_dup(self, key, source, now):
        """Doublon = même message reçu d'une AUTRE source dans la fenêtre."""
        if not self.dedup_window:
            return False
        prev = self._seen.get(key)
        if prev is not None and now - prev[0] < self.dedup_window and prev[1] != source:
            return True
        self._seen[key] = (now, source)
        return False

    def prune(self, now):
        w = self.dedup_window
        self._seen = {k: v for k, v in self._seen.items() if now - v[0] < w}

    def on_modes(self, msg, ts, sig, source):
        now = time.time()
        self.counters["messages"] += 1
        source.messages += 1
        if len(msg) == 2:                       # réponse Mode A/C
            self.counters["modeac"] += 1
            if self.sinks["beast"]:
                self._emit("beast", encode_beast(msg, ts, sig))
            return
        if self._is_dup(msg, source.name, now):
            self.counters["duplicates"] += 1
            source.dups += 1
            return
        self.tracker.now = now
        m = decode(msg, self.tracker.is_known)
        if m is None:
            self.counters["bad"] += 1
            source.bad += 1
            return
        ac = self.tracker.update(m, now, source.name, sig)
        if ac is None:
            self.counters["bad"] += 1
            source.bad += 1
            return
        self.counters["good"] += 1
        source.good += 1
        sinks = self.sinks
        if sinks["beast"]:
            self._emit("beast", encode_beast(msg, ts, sig))
        if sinks["avr"]:
            self._emit("avr", encode_avr(msg))
        if sinks["avrmlat"]:
            self._emit("avrmlat", encode_avrmlat(msg, ts))
        if sinks["sbs"]:
            line = encode_sbs(m, ac, now)
            if line:
                self._emit("sbs", line.encode("ascii"))

    def on_sbs(self, line, source):
        now = time.time()
        self.counters["messages"] += 1
        self.counters["sbs"] += 1
        source.messages += 1
        s = parse_sbs(line)
        if s is None:
            self.counters["bad"] += 1
            source.bad += 1
            return
        if self._is_dup(sbs_dedup_key(line), source.name, now):
            self.counters["duplicates"] += 1
            source.dups += 1
            return
        self.tracker.update_sbs(s, now, source.name)
        self.counters["good"] += 1
        source.good += 1
        if self.sinks["sbs"]:
            self._emit("sbs", (line + "\r\n").encode("ascii", "replace"))

    def update_rates(self, interval):
        for s in self.sources:
            s.rate = (s.messages - s._last_count) / interval
            s._last_count = s.messages

    def stats(self):
        now = time.time()
        acs = self.tracker.aircraft.values()
        return {
            "uptime": round(now - self.started),
            "counters": self.counters,
            "aircraft": len(self.tracker.aircraft),
            "aircraft_with_pos": sum(1 for a in acs
                                     if a.lat is not None and now - a.pos_time < 60),
            "sources": [s.stats() for s in self.sources],
            "outputs": [o.stats() for o in self.outputs],
            "location": self.tracker.location,
        }


# --------------------------------------------------------------------------
# Entrées
# --------------------------------------------------------------------------
async def run_input_connect(source, host, port, idle_timeout):
    """Se connecte à host:port et se reconnecte automatiquement."""
    delay = 1
    while True:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), 10)
        except (OSError, asyncio.TimeoutError) as e:
            log.warning("[%s] connexion à %s:%s impossible (%s), nouvel essai dans %ds",
                        source.name, host, port, e or "timeout", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)
            continue
        delay = 1
        _keepalive(writer)
        source.connected += 1
        log.info("[%s] connecté à %s:%s", source.name, host, port)
        try:
            await source.pump(reader, idle_timeout)
            log.warning("[%s] connexion fermée par %s:%s", source.name, host, port)
        except asyncio.TimeoutError:
            log.warning("[%s] aucune donnée depuis %ss, reconnexion", source.name, idle_timeout)
        except OSError as e:
            log.warning("[%s] erreur : %s", source.name, e)
        finally:
            source.connected -= 1
            writer.close()
        await asyncio.sleep(delay)


async def start_input_server(source, bind, port, idle_timeout):
    """Écoute sur un port : les récepteurs viennent pousser leurs données."""
    async def handle(reader, writer):
        peer = writer.get_extra_info("peername")
        _keepalive(writer)
        source.connected += 1
        log.info("[%s] client entrant %s", source.name, peer)
        try:
            await source.pump(reader, idle_timeout)
        except (OSError, asyncio.TimeoutError) as e:
            log.warning("[%s] client %s : %s", source.name, peer, e or "timeout")
        finally:
            source.connected -= 1
            writer.close()
            log.info("[%s] client %s déconnecté", source.name, peer)

    server = await asyncio.start_server(handle, bind, port, reuse_address=True)
    log.info("[%s] écoute en entrée %s sur %s:%s", source.name, source.fmt, bind, port)
    return server


# --------------------------------------------------------------------------
# Sorties
# --------------------------------------------------------------------------
class _BufferedSink:
    """Regroupe les écritures d'un même tour de boucle asyncio."""

    def __init__(self, fmt, desc):
        self.fmt = fmt
        self.desc = desc
        self._buf = bytearray()
        self._scheduled = False
        self.sent_bytes = 0

    def send(self, data):
        self._buf += data
        if not self._scheduled:
            self._scheduled = True
            asyncio.get_running_loop().call_soon(self._flush)

    def _flush(self):
        self._scheduled = False
        if self._buf:
            data = bytes(self._buf)
            self._buf.clear()
            self.sent_bytes += len(data)
            self.write(data)


class OutputServer(_BufferedSink):
    """Serveur TCP : chaque client connecté reçoit le flux (comme --outServer)."""

    def __init__(self, fmt, bind, port):
        super().__init__(fmt, "server %s:%s" % (bind, port))
        self.bind = bind
        self.port = port
        self.clients = set()

    async def start(self):
        self.server = await asyncio.start_server(self._handle, self.bind, self.port,
                                                 reuse_address=True)
        log.info("sortie %s en écoute sur %s:%s", self.fmt, self.bind, self.port)
        return self.server

    async def _handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        _keepalive(writer)
        self.clients.add(writer)
        log.info("sortie %s:%s : client %s connecté", self.fmt, self.port, peer)
        try:
            while await reader.read(4096):
                pass                      # on ignore ce que le client envoie
        except OSError:
            pass
        finally:
            self.clients.discard(writer)
            writer.close()
            log.info("sortie %s:%s : client %s déconnecté", self.fmt, self.port, peer)

    def write(self, data):
        for w in list(self.clients):
            if w.is_closing():
                self.clients.discard(w)
                continue
            if w.transport.get_write_buffer_size() > MAX_CLIENT_BUFFER:
                log.warning("sortie %s:%s : client trop lent, déconnexion", self.fmt, self.port)
                self.clients.discard(w)
                w.close()
                continue
            w.write(data)

    def stats(self):
        return {"format": self.fmt, "desc": self.desc, "clients": len(self.clients),
                "sent_bytes": self.sent_bytes}


class OutputConnect(_BufferedSink):
    """Connexion sortante vers un agrégateur / serveur distant (--outConnect)."""

    def __init__(self, fmt, host, port):
        super().__init__(fmt, "connect %s:%s" % (host, port))
        self.host = host
        self.port = port
        self.writer = None

    async def run(self):
        delay = 1
        while True:
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port), 10)
            except (OSError, asyncio.TimeoutError) as e:
                log.warning("sortie %s -> %s:%s impossible (%s)", self.fmt,
                            self.host, self.port, e or "timeout")
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            delay = 1
            _keepalive(writer)
            self.writer = writer
            log.info("sortie %s connectée à %s:%s", self.fmt, self.host, self.port)
            try:
                while await reader.read(4096):
                    pass
            except OSError:
                pass
            finally:
                self.writer = None
                writer.close()
            log.warning("sortie %s -> %s:%s fermée", self.fmt, self.host, self.port)
            await asyncio.sleep(delay)

    def write(self, data):
        w = self.writer
        if w is None or w.is_closing():
            return
        if w.transport.get_write_buffer_size() > MAX_CLIENT_BUFFER:
            log.warning("sortie %s -> %s:%s saturée, données perdues", self.fmt,
                        self.host, self.port)
            return
        w.write(data)

    def stats(self):
        return {"format": self.fmt, "desc": self.desc,
                "clients": 1 if self.writer else 0, "sent_bytes": self.sent_bytes}
