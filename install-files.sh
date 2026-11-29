#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
msg(){ case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in pl*) printf "%s\n" "$1";; *) printf "%s\n" "$2";; esac; }
if (( EUID != 0 )) || [[ ! ${SUDO_UID:-} =~ ^[1-9][0-9]*$ ]]; then msg 'Uruchom: sudo bash install.sh (ze zwykłego konta).' 'Run: sudo bash install.sh (from a regular account).'; exit 1; fi
uid=$SUDO_UID
username=$(getent passwd "$uid" | cut -d: -f1)
[[ $username =~ ^[a-zA-Z0-9_.-]+$ ]] || { msg "Nieobsługiwana nazwa użytkownika" "Unsupported username"; exit 1; }
src=$(cd -- "$(dirname -- "$0")" && pwd)
root=/opt/huion-tablet-manager
if [[ -e $root/owner-uid && $(cat "$root/owner-uid") != "$uid" ]]; then msg 'Instalacja należy do innego użytkownika.' 'Installation belongs to another user.'; exit 1; fi
for k in buttons strips; do
 if systemctl is-active --quiet "huion-$k-$uid.service"; then msg 'Zatrzymaj oba backendy w panelu przed instalacją.' 'Stop both backends in the panel before installation.'; exit 1; fi
done
if grep -hEx 'Huion (Button Keyboard|Strip Mouse|Touch Strip Control|Touch Strip Scroll)' /sys/class/input/input*/name 2>/dev/null; then msg 'Wykryto działający backend. Zatrzymaj go przed instalacją.' 'A running backend was detected. Stop it before installation.'; exit 1; fi
if [[ ${1:-} != --dependencies-checked ]]; then
 apt-get install -y python3-gi python3-evdev gir1.2-gtk-4.0 gir1.2-adw-1 polkitd pkexec dconf-cli
fi
install -d -m 755 "$root" /etc/xdg/autostart /usr/local/share/applications /usr/local/share/icons/hicolor/scalable/apps /etc/polkit-1/rules.d
for f in huion-tablet-manager.py huion-button-backend.py huion-strip-backend.py huion_safe_config.py huion_profiles_common.py huion_strip_common.py huion_diagnostics.py huion_session.py huion_i18n.py huion-en.mo huion-en.po backend-launch.py Instrukcja-obslugi.txt User-guide.txt uninstall.sh; do install -o root -g root -m 644 "$src/$f" "$root/$f"; done
install -o root -g root -m 644 "$src/LICENSE" "$src/README.md" "$src/README.pl.md" "$src/CHANGELOG.md" "$src/SECURITY.md" "$src/CONTRIBUTING.md" "$root/"
printf '%s\n' "$uid" > "$root/owner-uid"
for k in buttons strips; do
cat > "/etc/systemd/system/huion-$k-$uid.service" <<EOF
[Unit]
Description=Huion Tablet Manager ($k, UID $uid)
BindsTo=user@$uid.service
After=user@$uid.service
[Service]
Type=exec
ExecStart=/usr/bin/python3 -E -s $root/backend-launch.py $uid $k
WorkingDirectory=$root
KillSignal=SIGINT
Restart=on-failure
RestartSec=3
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX
UMask=0077
EOF
done
cat > /etc/polkit-1/rules.d/49-huion-tablet-manager.rules <<EOF
polkit.addRule(function(action, subject) {
    if (action.id == 'org.freedesktop.systemd1.manage-units' && subject.local && subject.active && subject.user == '$username' &&
        (action.lookup('unit') == 'huion-buttons-$uid.service' || action.lookup('unit') == 'huion-strips-$uid.service') &&
        (action.lookup('verb') == 'start' || action.lookup('verb') == 'stop')) return polkit.Result.YES;
});
EOF
install -m 644 "$src/huion-tablet-manager.desktop" /usr/local/share/applications/pl.local.HuionTabletManager.desktop
install -m 644 "$src/huion-tablet-manager.svg" /usr/local/share/icons/hicolor/scalable/apps/pl.local.HuionTabletManager.svg
# Only the installing user gets autostart; write as that user.
home=$(getent passwd "$uid" | cut -d: -f6)
sudo -u "#$uid" mkdir -p "$home/.config/autostart"
sudo -u "#$uid" /usr/bin/python3 -c 'import os,sys,tempfile; from pathlib import Path; p=Path(sys.argv[1]); f=tempfile.NamedTemporaryFile(dir=p.parent,delete=False); f.write(sys.stdin.buffer.read()); f.close(); os.replace(f.name,p)' "$home/.config/autostart/pl.local.HuionTabletManager.desktop" < "$src/autostart.desktop"
systemctl daemon-reload
msg 'Zainstalowano. Uruchom Huion Tablet Manager z menu aplikacji. Autostart zadziała po ponownym zalogowaniu.' 'Installed. Open Huion Tablet Manager from the application menu. Autostart takes effect after signing in again.'
