#!/bin/sh
# adsbmix — désinstallation (installation faite avec install.sh)
#           uninstall (installation made with install.sh)
# Usage :  sudo sh uninstall.sh            garde / keeps /etc/adsbmix.conf
#          sudo sh uninstall.sh --purge    supprime aussi / also removes config + user
set -e

if [ "$(id -u)" -ne 0 ]; then
    echo "À lancer avec sudo / run with sudo :  sudo sh uninstall.sh" >&2
    exit 1
fi
if dpkg -s adsbmix >/dev/null 2>&1; then
    echo "Installé par paquet .deb / installed from .deb :  sudo apt remove adsbmix   (ou / or: sudo apt purge adsbmix)" >&2
    exit 1
fi

systemctl stop adsbmix 2>/dev/null || true
systemctl disable adsbmix 2>/dev/null || true
rm -f /etc/systemd/system/adsbmix.service
systemctl daemon-reload
rm -rf /opt/adsbmix /usr/local/share/doc/adsbmix
rm -f /usr/local/bin/adsbmix

if [ "$1" = "--purge" ]; then
    rm -f /etc/adsbmix.conf
    userdel adsbmix 2>/dev/null || true
    echo "adsbmix supprimé, configuration comprise / removed, including configuration."
else
    echo "adsbmix supprimé / removed. Configuration conservée / kept : /etc/adsbmix.conf"
fi
