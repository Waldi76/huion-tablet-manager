#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
set -Eeuo pipefail
msg(){ case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in pl*) printf "%s\n" "$1";; *) printf "%s\n" "$2";; esac; }
[[ $EUID == 0 && ${SUDO_UID:-} =~ ^[1-9][0-9]*$ ]] || { msg 'Uruchom: sudo bash install.sh' 'Run: sudo bash install.sh'; exit 1; }
uid=$SUDO_UID
src=$(cd -- "$(dirname -- "$0")" && pwd)
root=/opt/huion-tablet-manager
if [[ ! -e $root ]]; then exec bash "$src/install-files.sh"; fi
[[ -f $root/owner-uid && $(cat "$root/owner-uid") == "$uid" ]] || { msg 'Nieznana instalacja lub inny właściciel.' 'Unknown installation or different owner.'; exit 1; }
home=$(getent passwd "$uid" | cut -d: -f6)
[[ $home == /* && -d $home ]] || exit 1
# Validate payload and dependencies before stopping anything.
for f in "$src"/*.py; do /usr/bin/python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$f"; done
apt-get install -y python3-gi python3-evdev gir1.2-gtk-4.0 gir1.2-adw-1 polkitd pkexec dconf-cli
backup=$(mktemp -d /var/tmp/huion-upgrade.XXXXXXXX)
paths=("$root" "/etc/systemd/system/huion-buttons-$uid.service" "/etc/systemd/system/huion-strips-$uid.service" /etc/polkit-1/rules.d/49-huion-tablet-manager.rules /usr/local/share/applications/pl.local.HuionTabletManager.desktop /usr/local/share/icons/hicolor/scalable/apps/pl.local.HuionTabletManager.svg)
for p in "${paths[@]}"; do if [[ -e $p ]]; then cp -a --parents "$p" "$backup"; fi; done
autostart="$home/.config/autostart/pl.local.HuionTabletManager.desktop"
# Read and restore the user file only as its owner, never through root paths.
if sudo -u "#$uid" test -f "$autostart"; then
 sudo -u "#$uid" /usr/bin/python3 -c 'import os,sys,stat; fd=os.open(sys.argv[1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK); f=os.fdopen(fd,"rb"); assert stat.S_ISREG(os.fstat(fd).st_mode); data=f.read(65537); assert len(data)<=65536; sys.stdout.buffer.write(data)' "$autostart" > "$backup/autostart.saved"
fi
active=(); for k in buttons strips; do if systemctl is-active --quiet "huion-$k-$uid.service"; then active+=("huion-$k-$uid.service"); fi; done
panel_running(){
 sudo -u "#$uid" /usr/bin/python3 - "$root/huion-tablet-manager.py" <<'PYCHECK'
import os,sys
from pathlib import Path
for p in Path('/proc').iterdir():
    if not p.name.isdigit(): continue
    try:
        if p.stat().st_uid != os.getuid(): continue
        a=(p/'cmdline').read_bytes().split(b'\0')
        if len(a)>=2 and os.path.basename(a[0]) in (b'python3',b'python3.14',b'python3.13',b'python3.12') and a[1]==os.fsencode(sys.argv[1]): sys.exit(0)
    except OSError: continue
sys.exit(1)
PYCHECK
}
panel_was_running=0
if panel_running; then panel_was_running=1; fi
launch(){
 [[ -S /run/user/$uid/bus ]] || return 1
 sudo -u "#$uid" env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" bash -c 'nohup /usr/bin/python3 /opt/huion-tablet-manager/huion-tablet-manager.py --background-no-services </dev/null >/dev/null 2>&1 &' || return 1
 for ((i=0;i<30;i++)); do
   if panel_running; then return 0; fi
   sleep .1
 done
 return 1
}
restore_services(){ local failed=0 unit; for unit in "${active[@]}"; do systemctl start "$unit" && systemctl is-active --quiet "$unit" || failed=1; done; return "$failed"; }
rollback(){
 local rc=$? failed=0 p k
 trap - ERR; set +e
 msg "Aktualizacja nieudana. Przywracanie plików z $backup" "Update failed. Restoring files from $backup"
 for k in buttons strips; do systemctl stop "huion-$k-$uid.service" || failed=1; done
 if (( failed == 0 )); then
   for p in "${paths[@]}"; do
     rm -rf -- "$p" || { failed=1; continue; }
     if [[ -e $backup$p ]]; then cp -a "$backup$p" "$p" || failed=1; fi
   done
   if [[ -f $backup/autostart.saved ]]; then
     sudo -u "#$uid" /usr/bin/python3 -c 'import os,sys,tempfile; from pathlib import Path; p=Path(sys.argv[1]); f=tempfile.NamedTemporaryFile(dir=p.parent,delete=False); f.write(sys.stdin.buffer.read()); f.close(); os.replace(f.name,p)' "$autostart" < "$backup/autostart.saved" || failed=1
   else sudo -u "#$uid" rm -f -- "$autostart" || failed=1; fi
   systemctl daemon-reload || failed=1
   if (( failed == 0 )); then restore_services || failed=1; fi
 fi
 if (( failed )); then
   msg "Niepełne przywrócenie. Zachowano kopię: $backup" "Incomplete rollback. Backup retained: $backup"
 elif (( panel_was_running )); then
   if launch; then msg 'Przywrócono również proces menedżera sesji.' 'Session manager process restored.'; else msg 'Uruchom poprzedni panel z menu aplikacji.' 'Open the previous panel from the application menu.'; fi
 fi
 exit "$rc"
}
trap rollback ERR
msg 'Wykryto instalację. Aktualizacja do 1.0.0; profile pozostają bez zmian.' 'Existing installation detected. Updating to 1.0.0; profiles are preserved.'
for k in buttons strips; do systemctl stop "huion-$k-$uid.service"; done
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
bash "$src/install-files.sh" --dependencies-checked
restore_services
trap - ERR
# Refresh launcher metadata where available.
if command -v update-desktop-database >/dev/null; then update-desktop-database /usr/local/share/applications || true; fi
if command -v gtk-update-icon-cache >/dev/null; then gtk-update-icon-cache -f -t /usr/local/share/icons/hicolor || true; fi
launch || msg 'Uruchom panel z menu aplikacji.' 'Open the panel from the application menu.'
msg "Aktualizacja zakończona. Kopia poprzednich plików: $backup" "Update complete. Previous files backed up at: $backup"
