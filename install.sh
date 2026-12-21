#!/bin/sh
# adsbmix — installation sans paquet .deb / installation without the .deb package
# Usage :  sudo sh install.sh
set -e

say() { printf '%s\n' "$*"; }

if [ "$(id -u)" -ne 0 ]; then
    say "À lancer avec sudo / run with sudo :  sudo sh install.sh" >&2
    exit 1
fi
if dpkg -s adsbmix >/dev/null 2>&1; then
    say "Le paquet .deb adsbmix est déjà installé : mettez-le à jour avec apt." >&2
    say "The adsbmix .deb package is already installed: upgrade it with apt." >&2
    exit 1
fi
command -v python3 >/dev/null || { say "python3 introuvable / not found : sudo apt install python3" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 7))' || { say "Python 3.7+ requis / required" >&2; exit 1; }

SRC="$(cd "$(dirname "$0")" && pwd)"

id adsbmix >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin adsbmix

mkdir -p /opt/adsbmix
rm -rf /opt/adsbmix/adsbmix
cp -r "$SRC/adsbmix" /opt/adsbmix/
find /opt/adsbmix -name __pycache__ -type d -prune -exec rm -rf {} +
chmod -R a+rX /opt/adsbmix

install -m 0755 "$SRC/packaging/adsbmix" /usr/local/bin/adsbmix

mkdir -p /usr/local/share/doc/adsbmix
for f in README.md LISEZMOI.md CHANGELOG.md LICENSE; do
    if [ -f "$SRC/$f" ]; then
        install -m 0644 "$SRC/$f" /usr/local/share/doc/adsbmix/
    fi
done

if [ ! -f /etc/adsbmix.conf ]; then
    install -m 0644 "$SRC/packaging/adsbmix.conf" /etc/adsbmix.conf
    say "Configuration créée / created : /etc/adsbmix.conf"
else
    say "Configuration conservée / kept : /etc/adsbmix.conf"
fi

install -m 0644 "$SRC/packaging/adsbmix.service" /etc/systemd/system/adsbmix.service
systemctl daemon-reload
systemctl enable adsbmix >/dev/null 2>&1
systemctl restart adsbmix

sleep 3
if systemctl is-active --quiet adsbmix; then
    say ""
    say "adsbmix $(python3 -c 'import sys; sys.path.insert(0, "/opt/adsbmix"); import adsbmix; print(adsbmix.__version__)') : service actif / service running."
else
    say ""
    say "ATTENTION / WARNING : le service ne démarre pas / the service does not start." >&2
    journalctl -u adsbmix -n 10 --no-pager >&2 || true
    say "Port déjà utilisé ? Vérifiez avec / Port already in use? Check with :  sudo ss -ltnp" >&2
fi
say "  Journal / log :  journalctl -u adsbmix -f"
say "  Config        :  sudo nano /etc/adsbmix.conf  &&  sudo systemctl restart adsbmix"
