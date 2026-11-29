#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
from huion_i18n import _ as tr
import sys,time,select,os,socket
from huion_safe_config import user_stat, exists, send_user, read_text, user_credentials
import json
from collections import deque
from pathlib import Path
from evdev import UInput,InputDevice,list_devices,ecodes as E
from huion_strip_common import load,parse_shortcut,layer_config,CUSTOM_MODES,effective,validate_config
if len(sys.argv)!=2:raise SystemExit(tr('Podaj ścieżkę konfiguracji JSON'))
path=Path(sys.argv[1]).expanduser(); keys=list({v for k,v in E.ecodes.items() if k.startswith('KEY_') and isinstance(v,int) and 0<v<256})
print(tr('Plik konfiguracji:'),path,flush=True)
previous=None
cached_config=None
cached_signature=None
next_check=0.0
CONFIG_FILES=(path,path.parent/'global-strips.json',path.parent/'profile-layer.json')
def signature():
    result=[]
    with user_credentials():
        for p in CONFIG_FILES:
            try:
                st=p.lstat();result.append((st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
            except OSError:result.append(None)
    return tuple(result)
def config():
    global previous,cached_config,cached_signature,next_check
    now=time.monotonic()
    if cached_config is not None and now<next_check:return cached_config
    next_check=now+.25
    sig=signature()
    if cached_config is not None and sig==cached_signature:return cached_config
    if not exists(path):
        c=load(path);c['enabled']=False;c['layers']={}
        message=tr('Brak pliku konfiguracji — paski wyłączone')
    else:
        try:c=effective(path.parent,validate_config(json.loads(read_text(path))))
        except (OSError,ValueError,TypeError):c=load(path);c['enabled']=False;c['layers']={}
        message=tr('Ustawienia: ')+str(c)
    if message!=previous:
        print(message,flush=True);previous=message
    cached_config=c;cached_signature=sig
    return c

def find():
    groups={}
    for p in sorted(Path('/sys/class/hidraw').glob('hidraw*')):
        try:
            info=dict(line.split('=',1) for line in (p/'device/uevent').read_text().splitlines() if '=' in line)
            if info.get('HID_ID','').upper()!='0003:0000256C:0000006E':continue
            phys=info.get('HID_PHYS','')
            parent,_,interface=phys.rpartition('/')
            if interface in ('input0','input1'):
                groups.setdefault(parent,{})[interface]='/dev/'+p.name
        except OSError:pass
    for group in groups.values():
        if not all(k in group for k in ('input0','input1')):continue
        opened=[]
        try:
            for k in ('input0','input1'):
                opened.append(os.open(group[k],os.O_RDONLY|os.O_NONBLOCK))
            return dict(zip(opened,(group['input0'],group['input1'])))
        except OSError:
            for fd in opened:os.close(fd)
    return None

def chord(ui,ks):
    pressed=[]
    try:
        for k in ks:ui.write(E.EV_KEY,k,1);pressed.append(k)
        ui.syn()
    finally:
        for k in reversed(pressed):ui.write(E.EV_KEY,k,0)
        ui.syn()
def wheel(ui,code,n):ui.write(E.EV_REL,code,n);ui.syn()
GROUPS={'Shift':{E.KEY_LEFTSHIFT,E.KEY_RIGHTSHIFT},'Ctrl':{E.KEY_LEFTCTRL,E.KEY_RIGHTCTRL},'Alt':{E.KEY_LEFTALT},'AltGr':{E.KEY_RIGHTALT},'Super':{E.KEY_LEFTMETA,E.KEY_RIGHTMETA}}
def keyboards():
    result=[]
    for path in list_devices():
        try:
            d=InputDevice(path);k=d.capabilities().get(E.EV_KEY,[])
            if E.KEY_A in k and E.KEY_LEFTSHIFT in k and not d.name.startswith('Huion '):result.append(d)
            else:d.close()
        except OSError:pass
    return result
def held(devices):
    keys=set()
    for d in devices:keys.update(d.active_keys())
    return {n for n,k in GROUPS.items() if keys & k}
def required(ks):return {n for n,k in GROUPS.items() if set(ks[:-1]) & k}
def action(mouse,keyboard,c,n,mods,pending):
    if not c['enabled'] or not n:return
    n*=(-1 if c['reverse'] else 1)
    n=(1 if n>0 else -1) if c['gesture']=='single' or c['mode']=='profiles' else n*c['sensitivity']
    m=c['mode']
    if m=='none':return
    if m=='profiles':
        try:
            send_user(path.parent/'profile-request.sock',b'next' if n>0 else b'previous')
        except OSError:pass
        return
    if m in ('vertical','horizontal','zoom'):
        need={'Ctrl'} if m=='zoom' else set()
        job=('wheel',m,n)
    else:
        ks={'brush':[E.KEY_RIGHTBRACE if n>0 else E.KEY_LEFTBRACE],'volume':[E.KEY_VOLUMEUP if n>0 else E.KEY_VOLUMEDOWN],'brightness':[E.KEY_BRIGHTNESSUP if n>0 else E.KEY_BRIGHTNESSDOWN],'tabs':[E.KEY_LEFTCTRL]+([] if n>0 else [E.KEY_LEFTSHIFT])+[E.KEY_TAB],'undo':[E.KEY_LEFTCTRL]+([E.KEY_LEFTSHIFT] if n>0 else [])+[E.KEY_Z],'pages':[E.KEY_PAGEUP if n>0 else E.KEY_PAGEDOWN]}.get(m)
        if m in CUSTOM_MODES:ks=parse_shortcut(c['up' if n>0 else 'down'])
        if not ks:return
        need=required(ks);job=('keys',ks,min(abs(n),35))
    # Scroll events and dedicated multimedia keys are emitted immediately.
    # Applications may still interpret physically held modifiers.
    if m in ('vertical','horizontal','zoom','volume','brightness') or mods<=need:execute(mouse,keyboard,job,mods)
    elif len(pending)<16:pending.append((time.monotonic()+5,job))
def execute(mouse,keyboard,job,mods):
    kind,value,n=job
    if kind=='wheel':
        if value=='zoom' and 'Ctrl' not in mods:
            keyboard.write(E.EV_KEY,E.KEY_LEFTCTRL,1);keyboard.syn()
            try:wheel(mouse,E.REL_WHEEL,n)
            finally:keyboard.write(E.EV_KEY,E.KEY_LEFTCTRL,0);keyboard.syn()
        else:wheel(mouse,E.REL_HWHEEL if value=='horizontal' else E.REL_WHEEL,n)
    else:
        ks=[k for k in value[:-1] if not any(k in GROUPS[m] for m in mods)]+value[-1:]
        for _ in range(n):chord(keyboard,ks)
try:
    with UInput({E.EV_KEY:[E.BTN_LEFT],E.EV_REL:[E.REL_X,E.REL_Y,E.REL_WHEEL,E.REL_HWHEEL]},name='Huion Strip Mouse') as mouse, UInput({E.EV_KEY:keys},name='Huion Strip Keyboard') as keyboard:
        while True:
            config()
            device=find()
            if device is None:time.sleep(1);continue
            fd=next(iter(device))
            print(tr('Podłączono HID:'), ', '.join(device.values()),flush=True);last=None;gesture=None;done=False;pending=deque();devices=keyboards();scan=time.monotonic();oldcfg=None;released=None
            try:
                while True:
                    c=config()
                    now=time.monotonic()
                    if c!=oldcfg:pending.clear();gesture=None;last=None;oldcfg=c
                    if now-scan>2:
                        fresh=keyboards()
                        if {d.path for d in fresh}!={d.path for d in devices}:pending.clear();gesture=None;last=None
                        for d in devices:d.close()
                        devices=fresh;scan=now
                    if pending:
                        try:mods=held(devices)
                        except OSError:mods={'AltGr'};pending.clear()
                        if mods:released=None
                        elif released is None:released=now
                        while pending and pending[0][0]<now:pending.popleft()
                        if pending and released is not None and now-released>=.05:
                            execute(mouse,keyboard,pending.popleft()[1],set())
                    else:released=None
                    ready=select.select(list(device),[],[],.04 if pending else .25)[0]
                    c=config()
                    if c!=oldcfg:pending.clear();gesture=None;last=None;oldcfg=c
                    for current in ready:
                        try:data=os.read(current,256)
                        except BlockingIOError:continue
                        if not data:raise OSError('Koniec strumienia HID')
                        if current!=fd:continue
                        if len(data)<6 or data[:4]!=bytes.fromhex('f8 f0 01 01'):continue
                        if data[4]==0:last=None;gesture=None;done=False;continue
                        if data[4]!=15 or data[5]>7:continue
                        pos=data[5]
                        if last==pos:continue
                        try:mods=held(devices)
                        except OSError:mods={'AltGr'};pending.clear()
                        if last is None:
                            layer='+'.join(m for m in ('Shift','Ctrl','Alt') if m in mods)
                            gesture=layer_config(c,layer) if not mods & {'AltGr','Super'} and devices else None
                            done=False
                        elif gesture and last!=pos and not done and not mods & {'AltGr','Super'}:
                            try:action(mouse,keyboard,gesture,last-pos,mods,pending)
                            except ValueError as err:print(err,flush=True)
                            done=gesture['gesture']=='single' or gesture['mode']=='profiles'
                        last=pos
            except OSError as err:print(tr('Błąd HID:'),err,flush=True)
            finally:
                for d in devices:d.close()
                for current in device:os.close(current)
                print(tr('Odłączono tablet'),flush=True)
            time.sleep(0.5)
except KeyboardInterrupt:pass
