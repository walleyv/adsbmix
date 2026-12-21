"""Tests unitaires : python3 -m unittest discover -s tests -v   (depuis la racine du projet)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adsbmix.decoder import (cpr_global_airborne, cpr_local, crc24, decode,  # noqa: E402
                             decode_ac13, syndrome)
from adsbmix.framing import (AutoParser, AvrParser, BeastParser, Sbs3Parser,  # noqa: E402
                             crc16_ccitt, encode_beast, encode_sbs, parse_sbs)
from adsbmix.tracker import Tracker  # noqa: E402

IDENT = bytes.fromhex("8D4840D6202CC371C32CE0576098")
POS_EVEN = bytes.fromhex("8D40621D58C382D690C8AC2863A7")
POS_ODD = bytes.fromhex("8D40621D58C386435CC412692AD6")
VELOCITY = bytes.fromhex("8D485020994409940838175B284F")


def make_df4(icao, alt_ft, fs=0):
    n = (alt_ft + 1000) // 25
    ac13 = ((n & 0x7E0) << 2) | ((n & 0x10) << 1) | (n & 0xF) | 0x10
    head = ((4 << 27) | (fs << 24) | ac13).to_bytes(4, "big")
    return head + (crc24(head) ^ icao).to_bytes(3, "big")


class DecoderTests(unittest.TestCase):
    def test_crc(self):
        for msg in (IDENT, POS_EVEN, POS_ODD, VELOCITY):
            self.assertEqual(syndrome(msg), 0)
        bad = bytearray(IDENT)
        bad[5] ^= 0x10
        self.assertIsNone(decode(bytes(bad)))

    def test_identification(self):
        m = decode(IDENT)
        self.assertEqual(m["addr"], 0x4840D6)
        self.assertEqual(m["callsign"], "KLM1023")
        self.assertEqual(m["category"], "A0")

    def test_position_fields(self):
        m = decode(POS_EVEN)
        self.assertEqual(m["addr"], 0x40621D)
        self.assertEqual(m["alt_baro"], 38000)
        self.assertEqual(m["cpr"][0], 0)
        self.assertEqual(decode(POS_ODD)["cpr"][0], 1)

    def test_cpr_global(self):
        e, o = decode(POS_EVEN)["cpr"], decode(POS_ODD)["cpr"]
        lat, lon = cpr_global_airborne(e[1:3], o[1:3], latest_odd=False)
        self.assertAlmostEqual(lat, 52.2572, places=3)
        self.assertAlmostEqual(lon, 3.9194, places=3)

    def test_cpr_local(self):
        e = decode(POS_EVEN)["cpr"]
        lat, lon = cpr_local(52.258, 3.918, e[1], e[2], False, False)
        self.assertAlmostEqual(lat, 52.2572, places=3)
        self.assertAlmostEqual(lon, 3.9194, places=3)

    def test_velocity(self):
        m = decode(VELOCITY)
        self.assertAlmostEqual(m["gs"], 159.2, places=1)
        self.assertAlmostEqual(m["track"], 182.88, places=1)
        self.assertEqual(m["baro_rate"], -832)

    def test_address_parity(self):
        df4 = make_df4(0x4840D6, 38000)
        self.assertIsNone(decode(df4))                       # adresse inconnue
        m = decode(df4, is_known=lambda a: a == 0x4840D6)
        self.assertEqual(m["addr"], 0x4840D6)
        self.assertEqual(m["alt_baro"], 38000)
        self.assertFalse(m["ground"])

    def test_ac13_gillham(self):
        self.assertIsNone(decode_ac13(0))


class TrackerTests(unittest.TestCase):
    def test_global_position_and_json(self):
        t = Tracker()
        for i, msg in enumerate((POS_ODD, POS_EVEN, IDENT)):
            m = decode(msg, t.is_known)
            t.update(m, 1000.0 + i, "src")
        ac = t.aircraft[0x40621D]
        self.assertAlmostEqual(ac.lat, 52.2572, places=3)
        js = t.to_json(1003.0)
        hexes = {a["hex"]: a for a in js["aircraft"]}
        self.assertEqual(hexes["4840d6"]["flight"], "KLM1023")
        self.assertEqual(hexes["40621d"]["alt_baro"], 38000)

    def test_sbs_roundtrip(self):
        t = Tracker()
        m = decode(POS_ODD)
        t.update(m, 1000.0, "a")
        m = decode(POS_EVEN)
        ac = t.update(m, 1001.0, "a")
        line = encode_sbs(m, ac, 1001.0)
        self.assertTrue(line.startswith("MSG,3,1,1,40621D,1,"))
        s = parse_sbs(line.strip())
        self.assertEqual(s["alt_baro"], 38000)
        self.assertAlmostEqual(s["pos"][0], 52.2572, places=3)


class FramingTests(unittest.TestCase):
    def test_beast_roundtrip_with_escape(self):
        frame = encode_beast(IDENT, ts=0x1A1A1A1A1A1A, sig=0x1A)
        p = BeastParser()
        ev = []
        for b in frame + frame:            # octet par octet
            ev += p.feed(bytes((b,)))
        self.assertEqual(len(ev), 2)
        self.assertEqual(ev[0], ("modes", IDENT, 0x1A1A1A1A1A1A, 0x1A))

    def test_avr(self):
        p = AvrParser()
        ev = p.feed(b"*8D4840D6202CC371C32CE0576098;\n@0000000012348D40621D58C382D690C8AC2863A7;\n*8D48")
        self.assertEqual(len(ev), 2)
        self.assertEqual(ev[1][2], 0x1234)
        self.assertEqual(ev[1][1], POS_EVEN)

    def test_autodetect(self):
        p = AutoParser()
        ev = p.feed(b"\x00\x13garbage" + encode_beast(IDENT) * 40)
        self.assertEqual(p.detected, "beast")
        self.assertEqual(len(ev), 40)
        p = AutoParser()
        p.feed(b"MSG,1,1,1,4840D6,1,2026/01/01,00:00:00.000,2026/01/01,00:00:00.000,KLM1023,,,,,,,,,,,\r\n" * 8)
        self.assertEqual(p.detected, "sbs")
        p = AutoParser()
        p.feed((SBS3_DF17 + SBS3_DF4) * 30)
        self.assertEqual(p.detected, "sbs3")


# Trames réelles d'un Kinetic SBS-3 (port 10001)
SBS3_DF17 = bytes.fromhex("1002 01 00fa509d 8d407f7b99096fa538049900 0000 1003 0243".replace(" ", ""))
SBS3_DF4 = bytes.fromhex("1002 07 0013189c 2000199 34d2397 1003 e615".replace(" ", ""))


def sbs3_frame(body):
    crc = crc16_ccitt(body).to_bytes(2, "big")
    esc = lambda b: b.replace(b"\x10", b"\x10\x10")  # noqa: E731
    return b"\x10\x02" + esc(body) + b"\x10\x03" + esc(crc)


class Sbs3Tests(unittest.TestCase):
    def test_real_frames(self):
        ev = Sbs3Parser().feed(SBS3_DF17 + SBS3_DF4)
        self.assertEqual(len(ev), 2)
        df17, df4 = ev[0][1], ev[1][1]
        self.assertEqual(syndrome(df17), 0)               # parité ADS-B recalculée
        self.assertEqual(decode(df17)["addr"], 0x407F7B)
        self.assertEqual(syndrome(df4), 0x4D2397)         # parité = CRC xor adresse
        self.assertIsNone(decode(df4))                    # avion inconnu : rejeté
        self.assertIsNotNone(decode(df4, is_known=lambda a: a == 0x4D2397))

    def test_escaped_crc_and_chunks(self):
        # cherche un corps dont le CRC contient 0x10 (doit être doublé)
        body = None
        for k in range(5000):
            cand = bytes((0x07,)) + k.to_bytes(4, "little") + make_df4(0x4840D6, 38000)
            if 0x10 in crc16_ccitt(cand).to_bytes(2, "big"):
                body = cand
                break
        stream = sbs3_frame(body) + SBS3_DF17
        p = Sbs3Parser()
        ev = []
        for b in stream:
            ev += p.feed(bytes((b,)))
        self.assertEqual(len(ev), 2)
        self.assertEqual(p.bad_frames, 0)


if __name__ == "__main__":
    unittest.main()
