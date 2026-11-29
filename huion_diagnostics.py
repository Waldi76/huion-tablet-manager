# SPDX-License-Identifier: GPL-3.0-only
"""Read-only diagnostic report. No serial numbers, paths to home or user settings."""
from huion_i18n import _ as tr
import os
import platform
import subprocess
from pathlib import Path


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ''


def command(*args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=3)
        return p.stdout.strip() if p.returncode == 0 else tr('Niedostępne')
    except (OSError, subprocess.TimeoutExpired):
        return tr('Niedostępne')


def report(version, gtk, adw, session_type=None):
    lines = [tr('Huion Tablet Manager — raport diagnostyczny'), tr('Wersja: ')+version, '', tr('SYSTEM')]
    try:
        distro = platform.freedesktop_os_release().get('PRETTY_NAME', 'Linux')
    except OSError:
        distro = 'Linux'
    lines += [distro, tr('Jądro: ')+platform.release(), tr('Architektura: ')+platform.machine(),
              tr('Sesja: ')+(session_type or os.environ.get('XDG_SESSION_TYPE') or ('wayland' if os.environ.get('WAYLAND_DISPLAY') else 'x11' if os.environ.get('DISPLAY') else tr('nieznana'))), 'GTK: '+gtk, 'Libadwaita: '+adw,
              'libinput: '+command('libinput','--version'), '', 'TABLET USB']
    devices = []
    for p in sorted(Path('/sys/bus/usb/devices').glob('*')):
        if read(p/'idVendor') != '256c': continue
        devices.append(p)
        lines.append(f"256c:{read(p/'idProduct')} — {read(p/'product') or tr('Nieznany model')}")
        lines.append(tr('  Zasilanie: ')+(read(p/'power/control') or tr('nieznane'))+tr('; stan: ')+(read(p/'power/runtime_status') or tr('nieznany')))
    if not devices: lines.append(tr('Nie wykryto urządzenia USB Huion.'))
    lines += ['', tr('INTERFEJSY HID')]
    count=0
    for p in sorted(Path('/sys/class/hidraw').glob('hidraw*')):
        info=dict(x.split('=',1) for x in read(p/'device/uevent').splitlines() if '=' in x)
        if ':0000256C:' not in info.get('HID_ID','').upper(): continue
        count+=1
        lines.append(f"{p.name}: {info.get('HID_ID','')} — {tr('sterownik')}: {info.get('DRIVER',tr('nieznany'))}")
    if not count: lines.append(tr('Brak interfejsów HID Huion.'))
    lines += ['', tr('URZĄDZENIA WEJŚCIOWE')]
    names=[]
    for p in sorted(Path('/sys/class/input').glob('event*')):
        name=read(p/'device/name'); vendor=read(p/'device/id/vendor').lower()
        if vendor=='256c' or name.startswith('Huion '):
            names.append(name); lines.append(f'{p.name}: {name}')
    if not names: lines.append(tr('Brak wykrytych urządzeń wejściowych Huion.'))
    lines += ['', tr('BACKENDY')]
    for kind, label, name in [('buttons',tr('Przyciski'),'Huion Button Keyboard'),('strips',tr('Paski'),'Huion Strip Mouse')]:
        state=command('systemctl','show',f'huion-{kind}-{os.getuid()}.service','--property=ActiveState','--value')
        lines.append(label+tr(": usługa ")+(state or tr("nieznana"))+tr("; urządzenie wirtualne: ")+(tr("tak") if name in names else tr("nie")))
    lines += ['', tr('STEROWNIK'), 'hid_uclogic: '+(tr('załadowany') if Path('/sys/module/hid_uclogic').exists() else tr('nie wykryto modułu')),
              tr('Wersja modułu: ')+(read('/sys/module/hid_uclogic/version') or tr('nieudostępniona')),
              '', tr('Raport nie zawiera numerów seryjnych, konfiguracji skrótów ani danych profili.')]
    return '\n'.join(lines)+'\n'
