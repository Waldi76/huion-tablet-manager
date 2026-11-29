# SPDX-License-Identifier: GPL-3.0-only
"""Unprivileged session coordinator; no GTK or Libadwaita imports."""
import os, sys, socket, subprocess, signal, select, time, fcntl, json
from pathlib import Path
from datetime import datetime
from gi.repository import Gio, GLib
from huion_profiles_common import profile_buttons, validate_buttons, save, validate_profile_db
from huion_strip_common import load, validate_config, global_layer, MODES
BASE='/org/gnome/desktop/peripherals/'
ROOT=Path.home()/'.config'/'huion-tablet-manager'
SCRIPT=Path(__file__).with_name('huion-tablet-manager.py')
if SCRIPT.parent!=Path('/opt/huion-tablet-manager'):ROOT=Path(os.environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config')))/'huion-tablet-manager'
def setting(suffix,path):
    schema=Gio.SettingsSchemaSource.get_default().lookup('org.gnome.desktop.peripherals.tablet'+suffix,True)
    if not schema:raise RuntimeError('Brak schematu GNOME')
    return Gio.Settings.new_full(schema,None,path)
def backup():
    (ROOT/('backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.ini')).write_bytes(subprocess.check_output(['dconf','dump',BASE]))
def execute(msg):
    if msg in ('@strips','@strip-mode'):
        target=ROOT/('global-strips.json' if global_layer(ROOT)=='' else 'strips.json');cfg=load(target)
        if msg=='@strips':cfg['enabled']=not cfg['enabled']
        else:
            modes=[k for k in MODES if k not in ('none','custom','opacity','rotate','workspaces','profiles')];cfg['mode']=modes[(modes.index(cfg['mode'])+1)%len(modes)] if cfg['mode'] in modes else modes[0]
        save(target,cfg);return
    if msg=='@monitor':
        t=setting('',BASE+'tablets/256c:006e/');bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        state=bus.call_sync('org.gnome.Mutter.DisplayConfig','/org/gnome/Mutter/DisplayConfig','org.gnome.Mutter.DisplayConfig','GetCurrentState',None,None,Gio.DBusCallFlags.NONE,2000,None).unpack()
        active={tuple(m) for logical in state[2] for m in logical[5]};values=[['','','']]+[[v,m,s,c] for c,v,m,s in sorted(active)];current=t.get_strv('output');i=next((i for i,v in enumerate(values) if v==current or (len(current)==3 and v[:3]==current)),-1)
        backup();t.set_strv('output',values[(i+1)%len(values)]);return
    path=ROOT/'profiles.json'
    if not path.exists():return
    db=validate_profile_db(json.loads(path.read_text()));ids=sorted(db['profiles'],key=lambda k:db['profiles'][k]['name'].casefold())
    if msg in ('next','previous') and ids:
        i=ids.index(db['active']) if db.get('active') in ids else (-1 if msg=='next' else 0);msg=ids[(i+(1 if msg=='next' else -1))%len(ids)]
    if msg not in db['profiles'] or msg==db.get('active'):return
    data=db['profiles'][msg]['data'];cfg=validate_config(data['strips']);buttons=profile_buttons(data)
    fields=[('tablet',setting('',BASE+'tablets/256c:006e/'),['output','mapping','keep-aspect','left-handed','area']),('pen',setting('.stylus',BASE+'stylus/default-256c:006e/'),['pressure-curve','pressure-range','button-action','button-keybinding','secondary-button-action','secondary-button-keybinding','tertiary-button-action','tertiary-button-keybinding'])]
    fields += [(ch,setting('.pad-button',BASE+'tablets/256c:006e/button'+ch+'/'),['action','keybinding']) for ch in 'ABCDEFGHIJKLMNOP']
    changes=[]
    for name,obj,keys in fields:
        for key in keys:
            if key not in obj.props.settings_schema.list_keys():continue
            old=obj.get_value(key);new=GLib.Variant(old.get_type_string(),data['gnome'][name][key])
            if not obj.props.settings_schema.get_key(key).range_check(new):raise ValueError(key)
            if not old.equal(new):
                if not obj.is_writable(key):raise ValueError(key)
                changes.append((obj,key,old,new))
    sp=ROOT/'strips.json';bp=ROOT/'buttons.json';before=load(sp);oldbuttons=validate_buttons(json.loads(bp.read_text()) if bp.exists() else {});done=[];backup()
    try:
        for obj,key,old,new in changes:
            if not obj.set_value(key,new):raise ValueError(key)
            done.append((obj,key,old))
        Gio.Settings.sync();save(sp,cfg);save(bp,buttons);db['active']=msg;save(path,db)
    except Exception:
        for obj,key,old in reversed(done):obj.set_value(key,old)
        Gio.Settings.sync();save(sp,before);save(bp,oldbuttons);raise
    subprocess.Popen(['notify-send','Huion Tablet Manager',__import__('huion_i18n').current_translate('Aktywowano profil: ')+db['profiles'][msg]['name']]) if __import__('shutil').which('notify-send') else None

def send(path,msg):
    with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as s:s.sendto(msg.encode('ascii'),str(path))
def main():
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True);path=ROOT/'profile-request.sock';gui=ROOT/'gui-request.sock';lock=open(ROOT/'session.lock','a');background=any(x.startswith('--background') for x in sys.argv[1:])
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        if not background:
            for _ in range(50):
                try:send(path,'open');break
                except OSError:time.sleep(.1)
        return
    for p in (path,gui,ROOT/'help-visible.sock'):p.unlink(missing_ok=True)
    sock=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);sock.bind(str(path));os.chmod(path,0o600);child=None;running=True
    def stop(*_):
        nonlocal running
        running=False
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    if '--background' in sys.argv and SCRIPT.parent==Path('/opt/huion-tablet-manager'):
        for kind in ('buttons','strips'):subprocess.Popen(['/usr/bin/systemctl','start',f'huion-{kind}-{os.getuid()}.service'])
    def dispatch(msg):
        nonlocal child
        if msg=='quit':stop();return
        if child is not None and child.poll() is None:
            for _ in range(100):
                if child.poll() is not None:break
                try:send(gui,msg);return
                except OSError:time.sleep(.02)
            if child.poll() is None:raise RuntimeError('GUI nie odpowiada')
        if msg in ('open','help','list'):
            gui.unlink(missing_ok=True);child=subprocess.Popen([sys.executable,str(SCRIPT),'--gui',msg]);return
        execute(msg)
    try:
        if not background:dispatch('open')
        while running:
            if child is not None and child.poll() is not None:
                child=None;gui.unlink(missing_ok=True);(ROOT/'help-visible.sock').unlink(missing_ok=True)
            if select.select([sock],[],[],.25)[0]:
                try:dispatch(sock.recv(256).decode('ascii'))
                except Exception as e:print('Huion:',e,file=sys.stderr,flush=True)
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:child.wait(3)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        sock.close()
        for p in (path,gui,ROOT/'help-visible.sock'):p.unlink(missing_ok=True)
