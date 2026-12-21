"""Suivi des aéronefs : fusion des messages de toutes les sources."""
import math

from .decoder import (addr_to_hex, cpr_global_airborne, cpr_local,
                      haversine_km)

# Durée de validité (s) des champs avant qu'ils ne disparaissent du JSON
FIELD_TTL = {"callsign": 600, "category": 600, "squawk": 120}
DEFAULT_TTL = 60
FIELDS = ("callsign", "category", "squawk", "alt_baro", "alt_geom", "gs",
          "track", "heading", "ias", "tas", "baro_rate", "geom_rate",
          "emergency")


class Aircraft:
    __slots__ = ("addr", "hex", "first_seen", "last_seen", "last_reliable",
                 "messages", "data", "lat", "lon", "pos_time", "cpr_even",
                 "cpr_odd", "sources", "rssi", "pos_reject", "on_ground",
                 "alert", "spi")

    def __init__(self, addr, now):
        self.addr = addr
        self.hex = addr_to_hex(addr)
        self.first_seen = now
        self.last_seen = now
        self.last_reliable = 0.0
        self.messages = 0
        self.data = {}
        self.lat = self.lon = None
        self.pos_time = 0.0
        self.cpr_even = self.cpr_odd = None
        self.sources = {}
        self.rssi = None
        self.pos_reject = 0
        self.on_ground = None
        self.alert = None
        self.spi = None

    def get(self, key, now):
        e = self.data.get(key)
        if e is None or now - e[1] > FIELD_TTL.get(key, DEFAULT_TTL):
            return None
        return e[0]


class Tracker:
    def __init__(self, location=None, max_range_km=0.0, timeout=300.0):
        self.aircraft = {}
        self.location = location          # (lat, lon) du récepteur ou None
        self.max_range = max_range_km
        self.timeout = timeout
        self.total_messages = 0
        self.now = 0.0

    # Validation des messages à parité superposée (DF0/4/5/16/20/21)
    def is_known(self, addr):
        ac = self.aircraft.get(addr)
        return ac is not None and self.now - ac.last_reliable < 60

    def _get_or_create(self, addr, now, create):
        ac = self.aircraft.get(addr)
        if ac is None and create:
            ac = Aircraft(addr, now)
            self.aircraft[addr] = ac
        return ac

    def update(self, m, now, source, signal=None):
        """Applique un message décodé. Met m['pos'] si une position est obtenue."""
        self.now = now
        ac = self._get_or_create(m["addr"], now, m.get("reliable"))
        if ac is None:
            return None
        self.total_messages += 1
        ac.last_seen = now
        ac.messages += 1
        ac.sources[source] = now
        if m.get("reliable"):
            ac.last_reliable = now
        for k in FIELDS:
            if k in m:
                ac.data[k] = (m[k], now)
        if "ground" in m:
            ac.on_ground = m["ground"]
        if "alert" in m:
            ac.alert = m["alert"]
        if "spi" in m:
            ac.spi = m["spi"]
        if signal:
            rssi = 10 * math.log10((signal / 255.0) ** 2 + 1e-12)
            ac.rssi = rssi if ac.rssi is None else ac.rssi * 0.8 + rssi * 0.2
        if "cpr" in m:
            pos = self._update_position(ac, m["cpr"], now)
            if pos:
                m["pos"] = pos
        return ac

    def update_sbs(self, s, now, source):
        """Applique une ligne SBS déjà décodée (voir framing.parse_sbs)."""
        self.now = now
        ac = self._get_or_create(s["addr"], now, True)
        self.total_messages += 1
        ac.last_seen = now
        ac.last_reliable = now
        ac.messages += 1
        ac.sources[source] = now
        for k in ("callsign", "alt_baro", "gs", "track", "baro_rate", "squawk"):
            if k in s:
                ac.data[k] = (s[k], now)
        if "ground" in s:
            ac.on_ground = s["ground"]
        if "alert" in s:
            ac.alert = s["alert"]
        if "spi" in s:
            ac.spi = s["spi"]
        if "pos" in s and self._range_ok(s["pos"]):
            ac.lat, ac.lon = s["pos"]
            ac.pos_time = now
        return ac

    def _range_ok(self, pos):
        if self.location and self.max_range:
            return haversine_km(self.location[0], self.location[1],
                                pos[0], pos[1]) <= self.max_range
        return True

    def _update_position(self, ac, cpr, now):
        odd, lat_cpr, lon_cpr, surface = cpr
        rec = (lat_cpr, lon_cpr, now, surface)
        if odd:
            ac.cpr_odd = rec
        else:
            ac.cpr_even = rec
        e, o = ac.cpr_even, ac.cpr_odd
        pos = None
        method = None
        if (not surface and e and o and not e[3] and not o[3]
                and abs(e[2] - o[2]) <= 10):
            pos = cpr_global_airborne(e[:2], o[:2], bool(odd))
            method = "global"
        if pos is None:
            ref = None
            if ac.lat is not None and now - ac.pos_time < (50 if surface else 30):
                ref = (ac.lat, ac.lon)
            elif self.location:
                ref = self.location
            if ref:
                pos = cpr_local(ref[0], ref[1], lat_cpr, lon_cpr, bool(odd), surface)
                method = "local"
        if pos is None or not self._range_ok(pos):
            return None
        # Contrôle de vraisemblance : vitesse implicite depuis la dernière position
        if ac.lat is not None and now - ac.pos_time < 120:
            dt = max(now - ac.pos_time, 0.5)
            dist = haversine_km(ac.lat, ac.lon, pos[0], pos[1])
            if dist > 2.0 + dt * (0.15 if surface else 1.0):
                ac.pos_reject += 1
                # une position globale répétée l'emporte sur une référence douteuse
                if method != "global" or ac.pos_reject < 3:
                    return None
        ac.pos_reject = 0
        ac.lat, ac.lon = pos
        ac.pos_time = now
        return pos

    def expire(self, now):
        dead = [a for a, ac in self.aircraft.items() if now - ac.last_seen > self.timeout]
        for a in dead:
            del self.aircraft[a]
        for ac in self.aircraft.values():
            for src in [s for s, t in ac.sources.items() if now - t > self.timeout]:
                del ac.sources[src]

    # ------------------------------------------------------------------
    # Export JSON (compatible avec le format aircraft.json de dump1090)
    # ------------------------------------------------------------------
    def to_json(self, now):
        out = []
        for ac in self.aircraft.values():
            d = {"hex": ac.hex}
            cs = ac.get("callsign", now)
            if cs:
                d["flight"] = cs
            alt = ac.get("alt_baro", now)
            if ac.on_ground and now - ac.last_seen < 60:
                d["alt_baro"] = "ground"
            elif alt is not None:
                d["alt_baro"] = int(alt)
            for k in ("alt_geom", "gs", "ias", "tas", "track", "heading",
                      "baro_rate", "geom_rate"):
                v = ac.get(k, now)
                if v is not None:
                    d[k] = round(v, 1) if isinstance(v, float) else v
            for k in ("squawk", "category", "emergency"):
                v = ac.get(k, now)
                if v is not None:
                    d[k] = v
            if ac.lat is not None and now - ac.pos_time < 60:
                d["lat"] = round(ac.lat, 6)
                d["lon"] = round(ac.lon, 6)
                d["seen_pos"] = round(now - ac.pos_time, 1)
                if self.location:
                    d["r_dst"] = round(haversine_km(self.location[0], self.location[1],
                                                    ac.lat, ac.lon), 1)
            if ac.alert is not None:
                d["alert"] = int(ac.alert)
            if ac.spi is not None:
                d["spi"] = int(ac.spi)
            d["messages"] = ac.messages
            d["seen"] = round(now - ac.last_seen, 1)
            d["rssi"] = round(ac.rssi, 1) if ac.rssi is not None else -49.5
            d["sources"] = sorted(ac.sources)
            out.append(d)
        return {"now": round(now, 1), "messages": self.total_messages, "aircraft": out}
