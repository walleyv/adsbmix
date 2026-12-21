#!/usr/bin/env python3
"""Construit les paquets de distribution / builds the distribution packages.

    python3 build.py

Produit / produces, dans / in  dist/ :
    adsbmix_<version>_all.deb   paquet Debian / Raspberry Pi OS
    adsbmix-<version>.tar.gz    archive complète (sources, tests, scripts, docs)
    SHA256SUMS                  empreintes / checksums

Python pur : fonctionne aussi sous Windows ou macOS (pas besoin de dpkg-deb).
Pure Python: also works on Windows or macOS (no dpkg-deb needed).
"""
import gzip
import hashlib
import io
import os
import re
import sys
import tarfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "dist")
MTIME = int(os.environ.get("SOURCE_DATE_EPOCH", time.time()))

with open(os.path.join(ROOT, "adsbmix", "__init__.py"), encoding="utf-8") as fh:
    VERSION = re.search(r'__version__ = "([^"]+)"', fh.read()).group(1)

TEXT_EXT = (".py", ".sh", ".md", ".conf", ".service", ".html", "")
SKIP_DIRS = {"__pycache__", "dist", ".git", ".pytest_cache"}

SOURCE_FILES = ["README.md", "LISEZMOI.md", "CHANGELOG.md", "LICENSE",
                "install.sh", "uninstall.sh", "build.py"]
SOURCE_DIRS = ["adsbmix", "tests", "packaging"]
EXECUTABLES = {"install.sh", "uninstall.sh", "build.py", "packaging/adsbmix",
               "packaging/debian/postinst", "packaging/debian/prerm",
               "packaging/debian/postrm"}


def read(rel):
    """Lit un fichier ; les fichiers texte sont normalisés en fins de ligne LF."""
    with open(os.path.join(ROOT, rel), "rb") as fh:
        data = fh.read()
    if os.path.splitext(rel)[1] in TEXT_EXT:
        data = data.replace(b"\r\n", b"\n")
    return data


def walk(rel_dir):
    out = []
    for base, dirs, files in os.walk(os.path.join(ROOT, rel_dir)):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f.endswith((".pyc", ".pyo")):
                continue
            out.append(os.path.relpath(os.path.join(base, f), ROOT).replace(os.sep, "/"))
    return out


class TarWriter:
    """Archive tar.gz reproductible, propriétaire root, droits explicites."""

    def __init__(self, path=None):
        self.buf = io.BytesIO()
        self.gz = gzip.GzipFile(filename="", mode="wb", fileobj=self.buf, mtime=MTIME)
        self.tar = tarfile.open(fileobj=self.gz, mode="w", format=tarfile.GNU_FORMAT)
        self.dirs = set()
        self.size = 0

    def _info(self, name, mode, kind=tarfile.REGTYPE, size=0):
        ti = tarfile.TarInfo(name)
        ti.type, ti.mode, ti.size, ti.mtime = kind, mode, size, MTIME
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = "root"
        return ti

    def add_dir(self, name):
        name = name.rstrip("/") + "/"
        if name in self.dirs:
            return
        parent = os.path.dirname(name.rstrip("/"))
        if parent and parent not in (".",):
            self.add_dir(parent)
        self.dirs.add(name)
        self.tar.addfile(self._info(name, 0o755, tarfile.DIRTYPE))

    def add_file(self, name, data, mode=0o644):
        parent = os.path.dirname(name)
        if parent:
            self.add_dir(parent)
        self.tar.addfile(self._info(name, mode, size=len(data)), io.BytesIO(data))
        self.size += len(data)

    def close(self):
        self.tar.close()
        self.gz.close()
        return self.buf.getvalue()


def ar_archive(members):
    out = bytearray(b"!<arch>\n")
    for name, data in members:
        header = (name.ljust(16) + str(MTIME).ljust(12) + "0".ljust(6) + "0".ljust(6)
                  + "100644".ljust(8) + str(len(data)).ljust(10) + "`\n")
        out += header.encode("ascii") + data
        if len(data) % 2:
            out += b"\n"
    return bytes(out)


def build_tarball():
    top = "adsbmix-%s" % VERSION
    tw = TarWriter()
    tw.add_dir(top)
    files = list(SOURCE_FILES)
    for d in SOURCE_DIRS:
        files += walk(d)
    for rel in files:
        mode = 0o755 if rel in EXECUTABLES else 0o644
        tw.add_file("%s/%s" % (top, rel), read(rel), mode)
    path = os.path.join(DIST, "%s.tar.gz" % top)
    with open(path, "wb") as fh:
        fh.write(tw.close())
    return path, len(files)


def build_deb():
    data = TarWriter()
    data.add_dir(".")
    md5 = []

    def put(dest, content, mode=0o644):
        data.add_file("." + dest, content, mode)
        md5.append("%s  %s" % (hashlib.md5(content).hexdigest(), dest.lstrip("/")))

    for rel in walk("adsbmix"):
        put("/opt/adsbmix/" + rel, read(rel))
    put("/usr/bin/adsbmix", read("packaging/adsbmix"), 0o755)
    put("/etc/adsbmix.conf", read("packaging/adsbmix.conf"))
    put("/lib/systemd/system/adsbmix.service", read("packaging/adsbmix.service"))
    doc = "/usr/share/doc/adsbmix/"
    for f in ("README.md", "LISEZMOI.md", "CHANGELOG.md"):
        put(doc + f, read(f))
    copyright_txt = (
        "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n"
        "Upstream-Name: adsbmix\n\n"
        "Files: *\nCopyright: 2026 the adsbmix authors\nLicense: GPL-3\n\n"
        "License: GPL-3\n"
        " This program is free software: you can redistribute it and/or modify\n"
        " it under the terms of the GNU General Public License as published by\n"
        " the Free Software Foundation, version 3.\n"
        " .\n"
        " This program is distributed in the hope that it will be useful,\n"
        " but WITHOUT ANY WARRANTY; without even the implied warranty of\n"
        " MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.\n"
        " .\n"
        " On Debian systems, the complete text of the GNU General Public License\n"
        " version 3 can be found in /usr/share/common-licenses/GPL-3.\n").encode("utf-8")
    put(doc + "copyright", copyright_txt)
    installed_kb = (data.size + 1023) // 1024
    data_tgz = data.close()

    control = (
        "Package: adsbmix\n"
        "Version: %s\n"
        "Architecture: all\n"
        "Maintainer: adsbmix authors <adsbmix@localhost>\n"
        "Installed-Size: %d\n"
        "Depends: python3 (>= 3.7), passwd\n"
        "Section: net\n"
        "Homepage: https://github.com/walleyv/adsbmix\n"
        "Priority: optional\n"
        "Description: ADS-B / Mode S feed mixer (Beast, AVR, SBS, Kinetic SBS-3)\n"
        " Collects ADS-B / Mode S messages from several receivers (dump1090, readsb,\n"
        " Kinetic SBS-1/SBS-3...), removes duplicates, decodes them and redistributes\n"
        " them as Beast, AVR, SBS-30003 and dump1090-style JSON, with a live web map.\n"
        " Melangeur de flux ADS-B / Mode S, avec carte web.\n" % (VERSION, installed_kb)
    ).encode("utf-8")

    ctl = TarWriter()
    ctl.add_dir(".")
    ctl.add_file("./control", control)
    ctl.add_file("./md5sums", ("\n".join(md5) + "\n").encode("ascii"))
    ctl.add_file("./conffiles", b"/etc/adsbmix.conf\n")
    for script in ("postinst", "prerm", "postrm"):
        ctl.add_file("./" + script, read("packaging/debian/" + script), 0o755)
    control_tgz = ctl.close()

    deb = ar_archive([("debian-binary", b"2.0\n"),
                      ("control.tar.gz", control_tgz),
                      ("data.tar.gz", data_tgz)])
    path = os.path.join(DIST, "adsbmix_%s_all.deb" % VERSION)
    with open(path, "wb") as fh:
        fh.write(deb)
    return path, len(md5)


def main():
    os.makedirs(DIST, exist_ok=True)
    tgz, n_src = build_tarball()
    deb, n_deb = build_deb()
    sums = []
    for p in (deb, tgz):
        with open(p, "rb") as fh:
            sums.append("%s  %s" % (hashlib.sha256(fh.read()).hexdigest(), os.path.basename(p)))
    with open(os.path.join(DIST, "SHA256SUMS"), "w", newline="\n") as fh:
        fh.write("\n".join(sums) + "\n")
    print("adsbmix %s" % VERSION)
    print("  %-34s %7d octets, %d fichiers" % (os.path.basename(deb), os.path.getsize(deb), n_deb))
    print("  %-34s %7d octets, %d fichiers" % (os.path.basename(tgz), os.path.getsize(tgz), n_src))
    print("  SHA256SUMS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
