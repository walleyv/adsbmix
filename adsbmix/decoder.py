"""Mode S / ADS-B message decoding (1090 MHz).

Pure Python implementation: Mode S CRC, DF0/4/5/11/16/17/18/20/21,
ADS-B (identification, CPR airborne/surface positions, velocities, emergency squawk).
"""
import math

# --------------------------------------------------------------------------
# Mode S CRC (generator polynomial 0x1FFF409, 24 bits)
# --------------------------------------------------------------------------
CRC_POLY = 0xFFF409
_CRC_TABLE = []
for _i in range(256):
    _c = _i << 16
    for _ in range(8):
        _c = (_c << 1) ^ CRC_POLY if _c & 0x800000 else _c << 1
    _CRC_TABLE.append(_c & 0xFFFFFF)
del _i, _c


def crc24(data):
    """Mode S CRC remainder of the given bytes (parity to compare with the last 3 bytes)."""
    crc = 0
    table = _CRC_TABLE
    for b in data:
        crc = ((crc << 8) & 0xFFFFFF) ^ table[((crc >> 16) ^ b) & 0xFF]
    return crc


def syndrome(msg):
    """0 if the message is intact (DF11/17/18); the ICAO address for DF0/4/5/16/20/21."""
    return crc24(msg[:-3]) ^ int.from_bytes(msg[-3:], "big")


def getbits(v, nbits, first, last):
    """Bits `first`..`last` (numbered from 1, as in the standards)."""
    return (v >> (nbits - last)) & ((1 << (last - first + 1)) - 1)


# --------------------------------------------------------------------------
# Basic fields
# --------------------------------------------------------------------------
AIS_CHARSET = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"
EMERGENCY = ("none", "general", "lifeguard", "minfuel", "nordo",
             "unlawful", "downed", "reserved")


def decode_callsign(v, nbits, first):
    chars = "".join(AIS_CHARSET[getbits(v, nbits, first + 6 * i, first + 6 * i + 5)]
                    for i in range(8))
    if "#" in chars:
        return None
    chars = chars.strip()
    return chars or None


def decode_id13(f):
    """13-bit identity field -> 'Gillham hex' value 0xABCD (one nibble per digit)."""
    g = 0
    if f & 0x1000: g |= 0x0010  # C1
    if f & 0x0800: g |= 0x1000  # A1
    if f & 0x0400: g |= 0x0020  # C2
    if f & 0x0200: g |= 0x2000  # A2
    if f & 0x0100: g |= 0x0040  # C4
    if f & 0x0080: g |= 0x4000  # A4
    if f & 0x0020: g |= 0x0100  # B1
    if f & 0x0010: g |= 0x0001  # D1
    if f & 0x0008: g |= 0x0200  # B2
    if f & 0x0004: g |= 0x0002  # D2
    if f & 0x0002: g |= 0x0400  # B4
    if f & 0x0001: g |= 0x0004  # D4
    return g


def squawk_from_id13(f):
    return "%04x" % decode_id13(f)


def mode_a_to_c(a):
    """Gillham code (Mode A) -> Mode C altitude in hundreds of feet, or None."""
    if (a & 0xFFFF8889) or not (a & 0x00F0):
        return None
    hundreds = 0
    five_hundreds = 0
    if a & 0x0010: hundreds ^= 0x007  # C1
    if a & 0x0020: hundreds ^= 0x003  # C2
    if a & 0x0040: hundreds ^= 0x001  # C4
    if (hundreds & 5) == 5:
        hundreds ^= 2
    if hundreds > 5:
        return None
    if a & 0x0002: five_hundreds ^= 0x0FF  # D2
    if a & 0x0004: five_hundreds ^= 0x07F  # D4
    if a & 0x1000: five_hundreds ^= 0x03F  # A1
    if a & 0x2000: five_hundreds ^= 0x01F  # A2
    if a & 0x4000: five_hundreds ^= 0x00F  # A4
    if a & 0x0100: five_hundreds ^= 0x007  # B1
    if a & 0x0200: five_hundreds ^= 0x003  # B2
    if a & 0x0400: five_hundreds ^= 0x001  # B4
    if five_hundreds & 1:
        hundreds = 6 - hundreds
    return five_hundreds * 5 + hundreds - 13


def decode_ac13(f):
    """13-bit altitude (DF0/4/16/20) in feet, or None."""
    if not f:
        return None
    if f & 0x0040:          # M bit: metric altitude (very rare)
        return None
    if f & 0x0010:          # Q bit: 25 ft steps
        n = ((f & 0x1F80) >> 2) | ((f & 0x0020) >> 1) | (f & 0x000F)
        return n * 25 - 1000
    n = mode_a_to_c(decode_id13(f))
    if n is None or n < -12:
        return None
    return n * 100


def decode_ac12(f):
    """12-bit altitude (ADS-B positions) in feet, or None."""
    if not f:
        return None
    if f & 0x10:
        n = ((f & 0x0FE0) >> 1) | (f & 0x000F)
        return n * 25 - 1000
    n = ((f & 0x0FC0) << 1) | (f & 0x003F)
    n = mode_a_to_c(decode_id13(n))
    if n is None or n < -12:
        return None
    return n * 100


def surface_speed(mov):
    """'movement' field of surface positions -> knots."""
    if mov == 0 or mov > 124:
        return None
    if mov == 1:
        return 0.0
    if mov <= 8:
        return (mov - 1) * 0.125
    if mov <= 12:
        return 1.0 + (mov - 8) * 0.25
    if mov <= 38:
        return 2.0 + (mov - 12) * 0.5
    if mov <= 93:
        return 15.0 + (mov - 38)
    if mov <= 108:
        return 70.0 + (mov - 93) * 2
    if mov <= 123:
        return 100.0 + (mov - 108) * 5
    return 175.0


# --------------------------------------------------------------------------
# CPR (Compact Position Reporting)
# --------------------------------------------------------------------------
CPR_MAX = 131072.0
_NL_A = 1.0 - math.cos(math.pi / 30.0)


def cpr_nl(lat):
    """Number of longitude zones at a given latitude."""
    lat = abs(lat)
    if lat < 1e-9:
        return 59
    if lat > 87.0:
        return 1
    if abs(lat - 87.0) < 1e-9:
        return 2
    x = 1.0 - _NL_A / (math.cos(math.radians(lat)) ** 2)
    if x <= -1.0:
        return 1
    return int(math.floor(2.0 * math.pi / math.acos(x)))


def _norm_lon(lon):
    lon = math.fmod(lon, 360.0)
    if lon >= 180.0:
        lon -= 360.0
    elif lon < -180.0:
        lon += 360.0
    return lon


def cpr_global_airborne(even, odd, latest_odd):
    """Global decoding from an even/odd pair of raw (lat, lon) values."""
    lat0, lon0 = even
    lat1, lon1 = odd
    j = math.floor((59 * lat0 - 60 * lat1) / CPR_MAX + 0.5)
    rlat0 = (360.0 / 60) * (j % 60 + lat0 / CPR_MAX)
    rlat1 = (360.0 / 59) * (j % 59 + lat1 / CPR_MAX)
    if rlat0 >= 270:
        rlat0 -= 360
    if rlat1 >= 270:
        rlat1 -= 360
    if not (-90 <= rlat0 <= 90 and -90 <= rlat1 <= 90):
        return None
    nl = cpr_nl(rlat0)
    if nl != cpr_nl(rlat1):
        return None  # the pair straddles a zone boundary
    m = math.floor((lon0 * (nl - 1) - lon1 * nl) / CPR_MAX + 0.5)
    if latest_odd:
        ni = max(nl - 1, 1)
        lon = (360.0 / ni) * (m % ni + lon1 / CPR_MAX)
        lat = rlat1
    else:
        ni = max(nl, 1)
        lon = (360.0 / ni) * (m % ni + lon0 / CPR_MAX)
        lat = rlat0
    return lat, _norm_lon(lon)


def cpr_local(ref_lat, ref_lon, lat_cpr, lon_cpr, odd, surface):
    """Local decoding of a single message against a reference position."""
    span = 90.0 if surface else 360.0
    dlat = span / (59 if odd else 60)
    j = math.floor(ref_lat / dlat) + math.floor(
        0.5 + (ref_lat % dlat) / dlat - lat_cpr / CPR_MAX)
    rlat = dlat * (j + lat_cpr / CPR_MAX)
    if not -90 <= rlat <= 90:
        return None
    nl = cpr_nl(rlat) - (1 if odd else 0)
    dlon = span / nl if nl > 0 else span
    m = math.floor(ref_lon / dlon) + math.floor(
        0.5 + (ref_lon % dlon) / dlon - lon_cpr / CPR_MAX)
    rlon = dlon * (m + lon_cpr / CPR_MAX)
    return rlat, _norm_lon(rlon)


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


# --------------------------------------------------------------------------
# Full message decoding
# --------------------------------------------------------------------------
NON_ICAO = 0x1000000  # flag added to non-ICAO addresses (TIS-B...)


def _apply_fs(m, fs):
    if fs in (1, 3):
        m["ground"] = True
    elif fs in (0, 2):
        m["ground"] = False
    m["alert"] = fs in (2, 3, 4)
    m["spi"] = fs in (4, 5)


def _decode_es(m, v, n):
    """ME field (56 bits) of DF17/DF18 extended squitters."""
    tc = getbits(v, n, 33, 37)
    m["tc"] = tc
    if 1 <= tc <= 4:
        m["category"] = "DCBA"[tc - 1] + str(getbits(v, n, 38, 40))
        cs = decode_callsign(v, n, 41)
        if cs:
            m["callsign"] = cs
    elif 5 <= tc <= 8:
        m["ground"] = True
        gs = surface_speed(getbits(v, n, 38, 44))
        if gs is not None:
            m["gs"] = gs
        if getbits(v, n, 45, 45):
            m["track"] = getbits(v, n, 46, 52) * 360.0 / 128
        m["cpr"] = (getbits(v, n, 54, 54), getbits(v, n, 55, 71),
                    getbits(v, n, 72, 88), True)
    elif 9 <= tc <= 18 or 20 <= tc <= 22:
        ss = getbits(v, n, 38, 39)
        m["alert"] = ss in (1, 2)
        m["emergency_flag"] = ss == 1
        m["spi"] = ss == 3
        alt = decode_ac12(getbits(v, n, 41, 52))
        if alt is not None:
            m["alt_baro" if tc <= 18 else "alt_geom"] = alt
        m["cpr"] = (getbits(v, n, 54, 54), getbits(v, n, 55, 71),
                    getbits(v, n, 72, 88), False)
        m["ground"] = False
    elif tc == 19:
        st = getbits(v, n, 38, 40)
        if st in (1, 2):
            ew = getbits(v, n, 47, 56)
            ns = getbits(v, n, 58, 67)
            if ew and ns:
                mult = 4 if st == 2 else 1
                vx = (ew - 1) * mult * (-1 if getbits(v, n, 46, 46) else 1)
                vy = (ns - 1) * mult * (-1 if getbits(v, n, 57, 57) else 1)
                m["gs"] = math.hypot(vx, vy)
                m["track"] = math.degrees(math.atan2(vx, vy)) % 360.0
        elif st in (3, 4):
            if getbits(v, n, 46, 46):
                m["heading"] = getbits(v, n, 47, 56) * 360.0 / 1024
            aspd = getbits(v, n, 58, 67)
            if aspd:
                spd = (aspd - 1) * (4 if st == 4 else 1)
                m["tas" if getbits(v, n, 57, 57) else "ias"] = spd
        if 1 <= st <= 4:
            vr = getbits(v, n, 70, 78)
            if vr:
                vr = (vr - 1) * 64 * (-1 if getbits(v, n, 69, 69) else 1)
                m["geom_rate" if getbits(v, n, 68, 68) else "baro_rate"] = vr
    elif tc == 28:
        if getbits(v, n, 38, 40) == 1:
            m["emergency"] = EMERGENCY[getbits(v, n, 41, 43)]
            id13 = getbits(v, n, 44, 56)
            if id13:
                m["squawk"] = squawk_from_id13(id13)


def decode(msg, is_known=None):
    """Decodes a raw Mode S message (7 or 14 bytes).

    `is_known(icao)` validates messages whose parity is overlaid with the
    address (DF0/4/5/16/20/21). Returns a dict, or None if the message is
    invalid or cannot be checked.
    """
    ln = len(msg)
    if ln not in (7, 14):
        return None
    df = msg[0] >> 3
    if df > 24:
        df = 24
    if ln != (14 if df >= 16 else 7):
        return None
    n = ln * 8
    v = int.from_bytes(msg, "big")
    syn = syndrome(msg)
    m = {"df": df}

    if df == 11:
        if syn & ~0x7F:          # non-zero remainder outside the interrogator identifier
            return None
        icao = getbits(v, n, 9, 32)
        ca = getbits(v, n, 6, 8)
        if ca == 4:
            m["ground"] = True
        elif ca == 5:
            m["ground"] = False
        m["reliable"] = syn == 0
    elif df == 17:
        if syn:
            return None
        icao = getbits(v, n, 9, 32)
        ca = getbits(v, n, 6, 8)
        if ca == 4:
            m["ground"] = True
        elif ca == 5:
            m["ground"] = False
        m["reliable"] = True
        _decode_es(m, v, n)
    elif df == 18:
        if syn:
            return None
        cf = getbits(v, n, 6, 8)
        m["cf"] = cf
        icao = getbits(v, n, 9, 32)
        if cf in (1, 5):
            icao |= NON_ICAO
        m["reliable"] = True
        if cf in (0, 1, 2, 6):
            _decode_es(m, v, n)
    elif df in (0, 4, 5, 16, 20, 21):
        icao = syn
        if is_known is None or not is_known(icao):
            return None
        m["reliable"] = False
        if df in (0, 16):
            m["ground"] = bool(getbits(v, n, 6, 6))
            alt = decode_ac13(getbits(v, n, 20, 32))
            if alt is not None:
                m["alt_baro"] = alt
        else:
            _apply_fs(m, getbits(v, n, 6, 8))
            if df in (4, 20):
                alt = decode_ac13(getbits(v, n, 20, 32))
                if alt is not None:
                    m["alt_baro"] = alt
            else:
                id13 = getbits(v, n, 20, 32)
                if id13:
                    m["squawk"] = squawk_from_id13(id13)
            if df in (20, 21) and getbits(v, n, 33, 40) == 0x20:  # Comm-B BDS 2,0
                cs = decode_callsign(v, n, 41)
                if cs:
                    m["callsign"] = cs
    else:
        return None

    m["addr"] = icao
    return m


def addr_to_hex(addr):
    if addr & NON_ICAO:
        return "~%06x" % (addr & 0xFFFFFF)
    return "%06x" % addr
