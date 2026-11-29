#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
from huion_i18n import _ as tr
"""Experimental independent pad backend; no keyboard grabs or system changes."""
from huion_safe_config import read_text, user_stat, exists, send_user
import json, sys, time, select, socket
from huion_profiles_common import management, ACTIONS
from pathlib import Path
from collections import deque
from evdev import InputDevice, UInput, list_devices, ecodes as E
from huion_strip_common import parse_shortcut

CODES=dict(zip(list(range(256,266))+list(range(304,310)), 'ABCDEFGHIJKLMNOP'))
GROUPS={'Shift':{E.KEY_LEFTSHIFT,E.KEY_RIGHTSHIFT},'Ctrl':{E.KEY_LEFTCTRL,E.KEY_RIGHTCTRL},'Alt':{E.KEY_LEFTALT},'Super':{E.KEY_LEFTMETA,E.KEY_RIGHTMETA},'AltGr':{E.KEY_RIGHTALT}}
MODS=set().union(*GROUPS.values())
LAYERS={'','Shift','Ctrl','Alt','Shift+Ctrl','Shift+Alt','Ctrl+Alt','Shift+Ctrl+Alt'}
KEYS=sorted({v for k,v in E.ecodes.items() if k.startswith('KEY_') and isinstance(v,int) and 0<v<256})

def read_config(path):
    data=json.loads(read_text(path))
    if not isinstance(data,dict) or set(data)-LAYERS:raise ValueError('Nieprawidłowe warstwy')
    out={}
    for layer, mapping in data.items():
        if not isinstance(mapping,dict):raise ValueError('Nieprawidłowa warstwa')
        for button, shortcut in mapping.items():
            if button not in CODES.values() or not isinstance(shortcut,str):raise ValueError(tr('Nieprawidłowy przycisk'))
            if shortcut:out[layer,button]=shortcut if shortcut in ACTIONS else parse_shortcut(shortcut)
    return out

def discover():
    pads=[]; keyboards=[]
    for path in list_devices():
        try:
            d=InputDevice(path)
            keys=d.capabilities().get(E.EV_KEY,[])
            if d.name=='Tablet Monitor Pad' and d.info.vendor==0x256c and d.info.product==0x006e:pads.append(d)
            elif E.KEY_A in keys and E.KEY_LEFTSHIFT in keys and not d.name.startswith('Huion '):keyboards.append(d)
            else:d.close()
        except OSError:continue
    return pads,keyboards

def active(keyboards):
    result=set()
    for d in keyboards:result.update(d.active_keys())
    return result & MODS

def groups(keys):return {name for name,codes in GROUPS.items() if keys & codes}
def layer(keys):return '+'.join(n for n in ('Shift','Ctrl','Alt') if n in groups(keys))
def compatible(keys,shortcut):return groups(keys)<=groups(set(shortcut[:-1]))
def emit(ui,shortcut,held):
    pressed=[]
    try:
        for key in shortcut:
            if key in MODS and groups({key}) & groups(held):continue
            ui.write(E.EV_KEY,key,1);pressed.append(key)
        ui.syn()
    finally:
        for key in reversed(pressed):ui.write(E.EV_KEY,key,0)
        ui.syn()

def run(path):
    try:config=read_config(path)
    except (OSError,ValueError,TypeError):config={}
    try:st=user_stat(path);signature=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    except OSError:signature=None
    print(tr('Konfiguracja testowa:'),path,flush=True)
    print(tr('Nieprzypisane przyciski nie działają w tym trybie. Ctrl+C kończy.'),flush=True)
    with UInput({E.EV_KEY:KEYS},name='Huion Button Keyboard') as ui, UInput({E.EV_KEY:[E.BTN_LEFT,E.BTN_MIDDLE,E.BTN_RIGHT,E.BTN_SIDE,E.BTN_EXTRA],E.EV_REL:[E.REL_X,E.REL_Y]},name='Huion Button Mouse') as mouse:
        time.sleep(2)
        while True:
            pads,keyboards=discover()
            if len(pads)!=1 or not keyboards:
                for d in pads+keyboards:d.close()
                time.sleep(1);continue
            pad=pads[0];pending=deque();down=set();last_scan=time.monotonic();last_help=0;help_path=path.parent/'help-visible.sock'
            try:
                pad.grab();print(tr('Przechwycono:'),pad.path,flush=True)
                while True:
                    now=time.monotonic()
                    if now-last_scan>1:
                        try:
                            st=user_stat(path);sig=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
                            if sig!=signature:
                                config=read_config(path);signature=sig;pending.clear();print(tr('Wczytano nowe przypisania'),flush=True)
                        except (OSError,ValueError,TypeError) as exc:
                            config={};pending.clear();signature=None;print(tr('Konfiguracja niedostępna:'),exc,flush=True)
                        # Reopen keyboard set on changes; cancel pending on topology change.
                        pp,kk=discover()
                        changed={d.path for d in kk}!={d.path for d in keyboards}
                        for d in pp:d.close()
                        if changed:
                            for d in keyboards:d.close()
                            keyboards=kk;pending.clear()
                        else:
                            for d in kk:d.close()
                        last_scan=now
                    help_visible=exists(help_path)
                    if now-last_help>=0.05:
                        last_help=now
                        if help_visible:
                            try:
                                send_user(help_path,('layer:'+layer(active(keyboards))).encode('ascii'))
                            except OSError:pass
                    ready=select.select([pad.fd],[],[],0.03 if pending or help_visible else 0.25)[0]
                    if ready:
                        for event in pad.read():
                            if event.type==E.EV_SYN and event.code==E.SYN_DROPPED:
                                raise OSError('Utrata synchronizacji')
                            if event.type!=E.EV_KEY or event.code not in CODES:continue
                            if event.value==0:down.discard(event.code);continue
                            if event.value!=1 or event.code in down:continue
                            down.add(event.code)
                            held=active(keyboards);g=groups(held)
                            if g & {'AltGr','Super'}:continue
                            name=layer(held);button=CODES[event.code];shortcut=config.get((name,button))
                            print((name+'+' if name else '')+button,flush=True)
                            try:m=management(path.parent,strict=True)
                            except (OSError,ValueError,TypeError):pending.clear();continue
                            help_action=(m['assignments'].get(button)=='help' if name==m['layer'] else shortcut=='@help')
                            list_action=name==m['layer'] and m['assignments'].get(button)=='list'
                            if help_action or list_action or exists(path.parent/'help-visible.sock'):
                                pending.clear()
                                if help_action or list_action:
                                    try:
                                        send_user(path.parent/'profile-request.sock',b'help' if help_action else b'list')
                                    except OSError:print(tr('Otwórz Huion Tablet Manager'),flush=True)
                                else:
                                    # Verify the window endpoint is alive, not a stale socket.
                                    try:
                                        send_user(path.parent/'help-visible.sock',b'ping')
                                    except OSError:pass
                                    else:continue
                                if help_action or list_action:continue
                            if name==m['layer']:
                                pending.clear()
                                action=m['assignments'].get(button)
                                if action:
                                    try:
                                        send_user(path.parent/'profile-request.sock',action.encode('ascii'))
                                        print(tr('Żądanie zmiany profilu'),flush=True)
                                    except OSError:print(tr('Otwórz Huion Tablet Manager'),flush=True)
                                continue
                            if not shortcut:continue
                            if isinstance(shortcut,str) and shortcut in ('@monitor','@strips','@strip-mode'):
                                try:
                                    send_user(path.parent/'profile-request.sock',shortcut.encode('ascii'))
                                except OSError:print(tr('Otwórz Huion Tablet Manager'),flush=True)
                                continue
                            if len(pending)<16:pending.append((time.monotonic(),shortcut))
                            else:print(tr('Kolejka pełna — pominięto'),flush=True)
                    while pending and time.monotonic()-pending[0][0]>5:pending.popleft();print(tr('Anulowano przeterminowany skrót'),flush=True)
                    if pending and exists(path.parent/'help-visible.sock'):pending.clear()
                    if pending:
                        held=active(keyboards)
                        if (not held if isinstance(pending[0][1],str) else compatible(held,pending[0][1])):
                            # Allow compositor to process physical modifier release.
                            time.sleep(.06);held=active(keyboards)
                            if (not held if isinstance(pending[0][1],str) else compatible(held,pending[0][1])):
                                _,shortcut=pending.popleft()
                                if isinstance(shortcut,str):
                                    code={'@left':E.BTN_LEFT,'@middle':E.BTN_MIDDLE,'@right':E.BTN_RIGHT,'@double':E.BTN_LEFT,'@back':E.BTN_SIDE,'@forward':E.BTN_EXTRA}[shortcut]
                                    for i in range(2 if shortcut=='@double' else 1):
                                        if i:time.sleep(.08)
                                        mouse.write(E.EV_KEY,code,1);mouse.syn();time.sleep(.025);mouse.write(E.EV_KEY,code,0);mouse.syn()
                                else:emit(ui,shortcut,held)
                                print(tr('Wykonano przypisanie'),flush=True)
            except OSError as exc:print(tr('Ponowne wykrywanie:'),exc,flush=True)
            finally:
                pending.clear();pad.close()
                for d in keyboards:d.close()
                print(tr('Zwolniono panel'),flush=True)
            time.sleep(.5)

if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('Podaj plik JSON z przypisaniami')
    try:run(Path(sys.argv[1]))
    except KeyboardInterrupt:pass
    except (ValueError,OSError) as exc:raise SystemExit(str(exc))
