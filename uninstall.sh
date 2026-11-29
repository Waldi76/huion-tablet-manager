#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
msg(){ case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in pl*) printf "%s\n" "$1";; *) printf "%s\n" "$2";; esac; }
[[ $EUID == 0 && ${SUDO_UID:-} =~ ^[1-9][0-9]*$ ]] || { msg 'Uruchom przez sudo ze zwykłego konta.' 'Run with sudo from a regular account.'; exit 1; }
uid=$SUDO_UID
root=/opt/huion-tablet-manager
[[ -f $root/owner-uid && $(cat "$root/owner-uid") == "$uid" ]] || { msg 'Brak instalacji dla tego użytkownika.' 'No installation for this user.'; exit 1; }
home=$(getent passwd "$uid" | cut -d: -f6)
[[ -n $home && $home == /* ]] || { msg 'Nie znaleziono katalogu domowego.' 'Home directory not found.'; exit 1; }
# Remove autostart first; signal only this user's installed panel, as that user.
sudo -u "#$uid" rm -f "$home/.config/autostart/pl.local.HuionTabletManager.desktop"
sudo -u "#$uid" /usr/bin/python3 - "$root/huion-tablet-manager.py" <<'PYQUIT'
import os, sys, signal, time
from pathlib import Path
script = os.fsencode(sys.argv[1])
def panels():
    for p in Path('/proc').iterdir():
        if not p.name.isdigit(): continue
        try:
            if p.stat().st_uid != os.getuid(): continue
            args = (p/'cmdline').read_bytes().split(b'\0')
            if len(args) >= 2 and os.path.basename(args[0]) in (b'python3', b'python3.14', b'python3.13', b'python3.12') and args[1] == script:
                yield int(p.name)
        except OSError: continue
for pid in list(panels()):
    try: os.kill(pid, signal.SIGTERM)
    except ProcessLookupError: pass
for _ in range(50):
    if not list(panels()): break
    time.sleep(.1)
else:
    for pid in list(panels()):
        try: os.kill(pid, signal.SIGKILL)
        except ProcessLookupError: pass
    for _ in range(20):
        if not list(panels()): break
        time.sleep(.1)
    else: sys.exit('Nie udało się zakończyć panelu.' if os.environ.get('LC_ALL',os.environ.get('LC_MESSAGES',os.environ.get('LANG',''))).startswith('pl') else 'Could not stop the panel.')
print('Panel zakończony.' if os.environ.get('LC_ALL',os.environ.get('LC_MESSAGES',os.environ.get('LANG',''))).startswith('pl') else 'Panel stopped.')
PYQUIT
for k in buttons strips; do systemctl stop "huion-$k-$uid.service"; rm -f "/etc/systemd/system/huion-$k-$uid.service"; done
rm -f /etc/polkit-1/rules.d/49-huion-tablet-manager.rules /usr/local/share/applications/pl.local.HuionTabletManager.desktop /usr/local/share/icons/hicolor/scalable/apps/pl.local.HuionTabletManager.svg
sudo -u "#$uid" /usr/bin/python3 - "$home/.config/huion-tablet-manager" <<'PYCLEAN'
import sys, stat
from pathlib import Path
for name in ('profile-request.sock', 'help-visible.sock', 'gui-request.sock'):
    p = Path(sys.argv[1])/name
    try:
        if stat.S_ISSOCK(p.lstat().st_mode): p.unlink()
    except FileNotFoundError: pass
PYCLEAN
rm -rf -- "$root"
systemctl daemon-reload
msg 'Odinstalowano. Profile i ustawienia użytkownika pozostawiono.' 'Uninstalled. User profiles and settings were preserved.'
