"""Mini serveur HTTP (asyncio) : carte web + API JSON."""
import asyncio
import json
import logging
import os
import time

from . import __version__

log = logging.getLogger("adsbmix")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
_STATUS = {200: "OK", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed"}


class WebServer:
    def __init__(self, hub, bind, port):
        self.hub = hub
        self.bind = bind
        self.port = port

    def _route(self, path):
        now = time.time()
        tracker = self.hub.tracker
        if path in ("/", "/index.html"):
            with open(os.path.join(STATIC_DIR, "index.html"), "rb") as fh:
                return 200, "text/html; charset=utf-8", fh.read()
        if path == "/data/aircraft.json":
            return 200, "application/json", json.dumps(tracker.to_json(now)).encode()
        if path == "/data/receiver.json":
            loc = tracker.location
            body = {"version": "adsbmix " + __version__, "refresh": 1000, "history": 0}
            if loc:
                body["lat"], body["lon"] = loc
            return 200, "application/json", json.dumps(body).encode()
        if path == "/data/stats.json":
            return 200, "application/json", json.dumps(self.hub.stats()).encode()
        return 404, "text/plain", b"not found\n"

    async def _handle(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 10)
            parts = line.decode("latin-1").split()
            while True:                                   # en-têtes ignorés
                h = await asyncio.wait_for(reader.readline(), 10)
                if h in (b"\r\n", b"\n", b""):
                    break
            if len(parts) < 2:
                status, ctype, body = 400, "text/plain", b"bad request\n"
                method = "GET"
            else:
                method = parts[0].upper()
                if method not in ("GET", "HEAD"):
                    status, ctype, body = 405, "text/plain", b"method not allowed\n"
                else:
                    status, ctype, body = self._route(parts[1].split("?", 1)[0])
            head = ("HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
                    "Cache-Control: no-cache\r\nAccess-Control-Allow-Origin: *\r\n"
                    "Connection: close\r\n\r\n" % (status, _STATUS[status], ctype, len(body)))
            writer.write(head.encode("latin-1"))
            if method != "HEAD":
                writer.write(body)
            await writer.drain()
        except (OSError, asyncio.TimeoutError, UnicodeError):
            pass
        except Exception:                                   # ne jamais tuer le serveur
            log.exception("erreur HTTP")
        finally:
            writer.close()

    async def start(self):
        server = await asyncio.start_server(self._handle, self.bind, self.port,
                                            reuse_address=True)
        log.info("interface web sur http://%s:%s/", self.bind, self.port)
        return server


def write_json_files(hub, directory):
    """Écrit aircraft.json / receiver.json (comme dump1090 --write-json)."""
    now = time.time()
    files = {"aircraft.json": hub.tracker.to_json(now)}
    loc = hub.tracker.location
    rec = {"version": "adsbmix " + __version__, "refresh": 1000, "history": 0}
    if loc:
        rec["lat"], rec["lon"] = loc
    files["receiver.json"] = rec
    for name, obj in files.items():
        path = os.path.join(directory, name)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(obj, fh)
        os.replace(tmp, path)
