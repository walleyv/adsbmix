#!/bin/sh
# adsbmix — uninstall (for an installation made with install.sh)
# Usage:  sudo sh uninstall.sh            keeps /etc/adsbmix.conf
#         sudo sh uninstall.sh --purge    also removes the configuration and the user
set -e

if [ "$(id -u)" -ne 0 ]; then
    echo "Run with sudo:  sudo sh uninstall.sh" >&2
    exit 1
fi
if dpkg -s adsbmix >/dev/null 2>&1; then
    echo "Installed from the .deb package:  sudo apt remove adsbmix   (or: sudo apt purge adsbmix)" >&2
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
    echo "adsbmix removed, including its configuration."
else
    echo "adsbmix removed. Configuration kept: /etc/adsbmix.conf"
fi
