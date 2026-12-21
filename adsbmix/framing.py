"""Formats de flux : Beast binaire, AVR (texte), SBS-1/BaseStation (port 30003),
binaire Kinetic SBS-1/SBS-3 (port 10001).

Chaque parseur est incrémental : feed(octets) -> liste d'événements
  ("modes", message_bytes, timestamp_ou_None, signal_ou_None)
  ("sbs", ligne_str)
"""
import datetime

from .decoder import NON_ICAO, crc24

INPUT_FORMATS = ("auto", "beast", "avr", "sbs", "sbs3")
OUTPUT_FORMATS = ("beast", "avr", "avrmlat", "sbs")
FORMAT_ALIASES = {"msg": "sbs", "basestation": "sbs", "raw": "avr", "beastbin": "beast",
                  "kinetic": "sbs3", "sbs1bin": "sbs3"}

_MAX_BUF = 64 * 1024


class BeastParser:
    LENS = {0x31: 2, 0x32: 7, 0x33: 14}   # '1' Mode A/C, '2' Mode S court, '3' long

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        buf = self.buf
        buf += data
        events = []
        n = len(buf)
        i = 0
        while True:
            start = buf.find(0x1A, i)
            if start < 0:
                i = n
                break
            if start + 1 >= n:
                i = start
                break
            t = buf[start + 1]
            plen = self.LENS.get(t)
            if plen is None:
                # type inconnu ou paire d'échappement hors trame : resynchronisation
                i = start + (2 if t == 0x1A else 1)
                continue
            need = 7 + plen
            out = bytearray()
            j = start + 2
            status = 0      # 0 complet, 1 incomplet, 2 perte de synchro
            while len(out) < need:
                if j >= n:
                    status = 1
                    break
                b = buf[j]
                if b == 0x1A:
                    if j + 1 >= n:
                        status = 1
                        break
                    if buf[j + 1] == 0x1A:
                        out.append(0x1A)
                        j += 2
                        continue
                    status = 2
                    break
                out.append(b)
                j += 1
            if status == 1:
                i = start
                break
            if status == 2:
                i = j
                continue
            events.append(("modes", bytes(out[7:]),
                           int.from_bytes(out[0:6], "big"), out[6]))
            i = j
        del buf[:i]
        if len(buf) > _MAX_BUF:
            buf.clear()
        return events


class AvrParser:
    """'*8D...;'  '@<12 hex horodatage>8D...;'  '%...;'  '<<12 ts><2 signal>...;'"""

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        parts = self.buf.split(b";")
        self.buf = parts.pop()
        if len(self.buf) > 1024:
            self.buf = b""
        events = []
        for p in parts:
            p = p.strip()
            if len(p) < 5:
                continue
            c = p[0:1]
            body = p[1:]
            ts = sig = None
            try:
                if c == b"*" or c == b":":
                    hexs = body
                elif c == b"@" or c == b"%":
                    ts = int(body[:12], 16)
                    hexs = body[12:]
                elif c == b"<":
                    ts = int(body[:12], 16)
                    sig = int(body[12:14], 16)
                    hexs = body[14:]
                else:
                    continue
                msg = bytes.fromhex(hexs.decode("ascii"))
            except (ValueError, UnicodeDecodeError):
                continue
            if len(msg) in (2, 7, 14):
                events.append(("modes", msg, ts, sig))
        return events


class SbsParser:
    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        lines = self.buf.split(b"\n")
        self.buf = lines.pop()
        if len(self.buf) > 4096:
            self.buf = b""
        events = []
        for raw in lines:
            line = raw.strip().decode("ascii", "replace")
            if line.startswith("MSG,"):
                events.append(("sbs", line))
        return events


def _make_crc16_table():
    table = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        table.append(c)
    return table


_CRC16_TABLE = _make_crc16_table()


def crc16_ccitt(data):
    c = 0
    for b in data:
        c = ((c << 8) & 0xFFFF) ^ _CRC16_TABLE[((c >> 8) ^ b) & 0xFF]
    return c


def sbs3_rebuild(payload):
    """Le SBS-3 remplace la parité Mode S : des zéros pour DF11/17/18, l'adresse
    présumée de l'avion pour les autres. On recalcule la vraie parité ; les
    DF0/4/5/16/20/21 restent ensuite soumis à la règle « avion déjà identifié »,
    car le SBS-3 transmet aussi des réceptions douteuses."""
    msg = bytearray(payload)
    df = msg[0] >> 3
    parity = crc24(bytes(msg[:-3]))
    if df not in (11, 17, 18):
        parity ^= int.from_bytes(msg[-3:], "big")      # parité = CRC xor adresse
    msg[-3:] = parity.to_bytes(3, "big")
    return bytes(msg)


class Sbs3Parser:
    """Flux binaire Kinetic SBS-1/SBS-3 (port 10001).

    Trame : DLE STX | type | horodatage 4 octets | message | DLE ETX | CRC-16 CCITT
    (DLE = 0x10, doublé dans les données). Types 01 = ADS-B, 05 = Mode S long,
    07 = Mode S court ; les autres (état du boîtier) sont ignorés.
    """
    MODES_TYPES = (0x01, 0x05, 0x07)

    def __init__(self):
        self.buf = bytearray()
        self.bad_frames = 0

    def feed(self, data):
        buf = self.buf
        buf += data
        events = []
        n = len(buf)
        i = 0
        while True:
            start = buf.find(b"\x10\x02", i)
            if start < 0:
                i = n - 1 if n and buf[-1] == 0x10 else n
                break
            j = start + 2
            out = bytearray()
            status = 0          # 0 trame complète, 1 incomplète, 2 resynchronisation
            while True:
                if j >= n:
                    status = 1
                    break
                b = buf[j]
                if b != 0x10:
                    out.append(b)
                    j += 1
                    if len(out) > 128:
                        status = 2
                        break
                    continue
                if j + 1 >= n:
                    status = 1
                    break
                nb = buf[j + 1]
                if nb == 0x10:
                    out.append(0x10)
                    j += 2
                elif nb == 0x03:
                    j += 2
                    break
                else:
                    status = 2          # DLE STX ou octet invalide : nouvelle trame
                    break
            if status == 0:
                # CRC-16 sur 2 octets, avec 0x10 doublé lui aussi
                crc = bytearray()
                while len(crc) < 2:
                    if j >= n:
                        status = 1
                        break
                    b = buf[j]
                    if b == 0x10:
                        if j + 1 >= n:
                            status = 1
                            break
                        if buf[j + 1] != 0x10:
                            status = 2
                            break
                        j += 1
                    crc.append(b)
                    j += 1
            if status == 1:
                i = start
                break
            if status == 2:
                i = j if j > start + 2 else start + 2
                continue
            i = j
            if crc16_ccitt(out) != int.from_bytes(crc, "big"):
                self.bad_frames += 1
                continue
            if len(out) >= 12 and out[0] in self.MODES_TYPES:
                payload = bytes(out[5:])
                if len(payload) in (7, 14):
                    events.append(("modes", sbs3_rebuild(payload), None, None))
        del buf[:i]
        if len(buf) > _MAX_BUF:
            buf.clear()
        return events


class AutoParser:
    """Détecte le format : on essaie chaque parseur sur les premiers octets
    et on garde celui qui reconnaît le plus de messages."""

    CANDIDATES = (("beast", BeastParser), ("sbs3", Sbs3Parser),
                  ("avr", AvrParser), ("sbs", SbsParser))
    MIN_BYTES = 512

    def __init__(self):
        self.inner = None
        self.detected = None
        self._pending = b""

    def feed(self, data):
        if self.inner is not None:
            return self.inner.feed(data)
        data = self._pending + data
        if len(data) < self.MIN_BYTES:
            self._pending = data
            return []
        best = None
        for name, cls in self.CANDIDATES:
            count = len(cls().feed(data))
            if count and (best is None or count > best[0]):
                best = (count, name, cls)
        if best is None:
            self._pending = data[-4096:]
            return []
        self.detected = best[1]
        self.inner = best[2]()
        self._pending = b""
        return self.inner.feed(data)


def make_parser(fmt):
    return {"beast": BeastParser, "avr": AvrParser, "sbs": SbsParser,
            "sbs3": Sbs3Parser, "auto": AutoParser}[fmt]()


# --------------------------------------------------------------------------
# Encodeurs
# --------------------------------------------------------------------------
_BEAST_TYPE = {2: b"1", 7: b"2", 14: b"3"}


def encode_beast(msg, ts=None, sig=None):
    body = ((ts or 0) & 0xFFFFFFFFFFFF).to_bytes(6, "big") + \
        bytes((sig if sig is not None else 0,)) + msg
    return b"\x1a" + _BEAST_TYPE[len(msg)] + body.replace(b"\x1a", b"\x1a\x1a")


def encode_avr(msg):
    return b"*" + msg.hex().upper().encode() + b";\n"


def encode_avrmlat(msg, ts=None):
    return b"@%012X" % ((ts or 0) & 0xFFFFFFFFFFFF) + msg.hex().upper().encode() + b";\n"


def _flag(v):
    if v is None:
        return ""
    return "-1" if v else "0"


def _num(v):
    return "" if v is None else "%d" % round(v)


def encode_sbs(m, ac, now):
    """Message décodé -> ligne SBS-1 (BaseStation), ou None."""
    df = m["df"]
    tc = m.get("tc")
    if df in (17, 18) and tc is not None:
        if 1 <= tc <= 4:
            t = 1
        elif 5 <= tc <= 8:
            t = 2
        elif 9 <= tc <= 18 or 20 <= tc <= 22:
            t = 3
        elif tc == 19 and ("gs" in m or "baro_rate" in m or "geom_rate" in m):
            t = 4
        elif tc == 28 and "squawk" in m:
            t = 6
        else:
            return None
    elif df in (4, 20):
        t = 5
    elif df in (5, 21):
        t = 6
    elif df in (0, 16):
        t = 7
    elif df == 11:
        t = 8
    else:
        return None

    dt = datetime.datetime.fromtimestamp(now)
    d = dt.strftime("%Y/%m/%d")
    tm = dt.strftime("%H:%M:%S.") + "%03d" % (dt.microsecond // 1000)
    addr = m["addr"]
    hexid = ("~%06X" if addr & NON_ICAO else "%06X") % (addr & 0xFFFFFF)
    f = ["MSG", str(t), "1", "1", hexid, "1", d, tm, d, tm] + [""] * 12
    alt = m.get("alt_baro", m.get("alt_geom"))
    pos = m.get("pos")
    ground = m.get("ground")

    if t == 1:
        f[10] = m.get("callsign", "")
    elif t == 2:
        f[12] = _num(m.get("gs"))
        f[13] = _num(m.get("track"))
        if pos:
            f[14], f[15] = "%.5f" % pos[0], "%.5f" % pos[1]
        f[21] = "-1"
    elif t == 3:
        f[11] = _num(alt)
        if pos:
            f[14], f[15] = "%.5f" % pos[0], "%.5f" % pos[1]
        f[18] = _flag(m.get("alert"))
        f[19] = _flag(m.get("emergency_flag"))
        f[20] = _flag(m.get("spi"))
        f[21] = "0"
    elif t == 4:
        f[12] = _num(m.get("gs"))
        f[13] = _num(m.get("track"))
        f[16] = _num(m.get("baro_rate", m.get("geom_rate")))
    elif t == 5:
        f[11] = _num(alt)
        f[18] = _flag(m.get("alert"))
        f[20] = _flag(m.get("spi"))
        f[21] = _flag(ground)
    elif t == 6:
        sq = m.get("squawk", "")
        f[17] = sq
        f[18] = _flag(m.get("alert"))
        f[19] = _flag(sq in ("7500", "7600", "7700")) if sq else ""
        f[20] = _flag(m.get("spi"))
        f[21] = _flag(ground)
    elif t == 7:
        f[11] = _num(alt)
        f[21] = _flag(ground)
    elif t == 8:
        f[21] = _flag(ground)
    return ",".join(f) + "\r\n"


def parse_sbs(line):
    """Ligne SBS-1 -> dict de champs utiles, ou None."""
    f = line.split(",")
    if len(f) < 22 or f[0] != "MSG":
        return None
    hexid = f[4].strip().lower()
    non_icao = hexid.startswith("~")
    try:
        addr = int(hexid.lstrip("~"), 16)
    except ValueError:
        return None
    if addr > 0xFFFFFF:
        return None
    if non_icao:
        addr |= NON_ICAO
    out = {"addr": addr, "type": f[1]}

    def num(i, conv=float):
        s = f[i].strip()
        if not s:
            return None
        try:
            return conv(s)
        except ValueError:
            return None

    if f[10].strip():
        out["callsign"] = f[10].strip()
    for key, idx in (("alt_baro", 11), ("gs", 12), ("track", 13),
                     ("baro_rate", 16)):
        val = num(idx)
        if val is not None:
            out[key] = val
    lat, lon = num(14), num(15)
    if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
        out["pos"] = (lat, lon)
    if f[17].strip():
        out["squawk"] = f[17].strip()
    for key, idx in (("alert", 18), ("emergency_flag", 19), ("spi", 20), ("ground", 21)):
        s = f[idx].strip()
        if s:
            out[key] = s not in ("0", "")
    return out


def sbs_dedup_key(line):
    """Clé de déduplication SBS : on ignore les horodatages propres à chaque récepteur."""
    f = line.split(",")
    return ",".join(f[1:2] + f[4:5] + f[10:22])
