"""Test bout-en-bout : lance adsbmix, pousse des messages sur 2 entrées, lit les sorties."""
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from adsbmix.framing import BeastParser, encode_beast  # noqa: E402

MSGS = ["8D40621D58C382D690C8AC2863A7", "8D40621D58C386435CC412692AD6",
        "8D4840D6202CC371C32CE0576098", "8D485020994409940838175B284F"]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def connect(port, tries=50):
    for _ in range(tries):
        try:
            return socket.create_connection(("127.0.0.1", port), timeout=5)
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("port %d injoignable" % port)


class IntegrationTest(unittest.TestCase):
    def test_mix(self):
        p_avr, p_beast, p_sbs, p_bout, p_web = (free_port() for _ in range(5))
        proc = subprocess.Popen(
            [sys.executable, "-m", "adsbmix", "--bind", "127.0.0.1",
             "--inServer", "avr:%d:A" % p_avr, "--inServer", "beast:%d:B" % p_beast,
             "--outServer", "sbs:%d" % p_sbs, "--outServer", "beast:%d" % p_bout,
             "--web", str(p_web), "--location", "52.3:3.9"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            sbs = connect(p_sbs)
            bout = connect(p_bout)
            a = connect(p_avr)
            b = connect(p_beast)
            time.sleep(0.3)
            for h in MSGS:
                a.sendall(("*%s;\n" % h).encode())
                time.sleep(0.05)
                b.sendall(encode_beast(bytes.fromhex(h), ts=123, sig=200))  # doublon
                time.sleep(0.05)
            time.sleep(0.5)

            sbs.settimeout(2)
            lines = sbs.recv(65536).decode().splitlines()
            self.assertTrue(any(l.startswith("MSG,1,") and "KLM1023" in l for l in lines), lines)
            self.assertTrue(any(l.startswith("MSG,3,") and ",52.257" in l for l in lines), lines)
            self.assertEqual(len(lines), 4, lines)            # doublons supprimés

            bout.settimeout(2)
            ev = BeastParser().feed(bout.recv(65536))
            self.assertEqual([e[1].hex().upper() for e in ev], MSGS)

            base = "http://127.0.0.1:%d" % p_web
            ac = json.load(urllib.request.urlopen(base + "/data/aircraft.json", timeout=5))
            by_hex = {x["hex"]: x for x in ac["aircraft"]}
            self.assertEqual(by_hex["4840d6"]["flight"], "KLM1023")
            # dernière trame reçue = impaire -> position de référence 52.26578, 3.93891
            self.assertAlmostEqual(by_hex["40621d"]["lat"], 52.2658, places=3)
            self.assertAlmostEqual(by_hex["40621d"]["lon"], 3.9389, places=3)
            self.assertEqual(by_hex["485020"]["baro_rate"], -832)
            st = json.load(urllib.request.urlopen(base + "/data/stats.json", timeout=5))
            self.assertEqual(st["counters"]["duplicates"], 4)
            html = urllib.request.urlopen(base + "/", timeout=5).read()
            self.assertIn(b"adsbmix", html)
            for s in (sbs, bout, a, b):
                s.close()
        finally:
            proc.terminate()
            out = proc.communicate(timeout=10)[0].decode(errors="replace")
            if self._outcome and not getattr(self._outcome, "success", True):
                print(out)


if __name__ == "__main__":
    unittest.main()
