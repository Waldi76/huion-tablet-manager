# SPDX-License-Identifier: GPL-3.0-only
from huion_i18n import _ as tr
from huion_safe_config import read_text, exists
import json, copy, re
from pathlib import Path
from huion_strip_common import save, parse_shortcut
LAYERS=['','Shift','Ctrl','Alt','Shift+Ctrl','Shift+Alt','Ctrl+Alt','Shift+Ctrl+Alt']
LETTERS='ABCDEFGHIJKLMNOP'
ACTIONS={'@help':'Pokaż przypisania przycisków','@monitor':'Zmień przypisanie do monitora','@left':'Lewy przycisk myszy','@middle':'Środkowy przycisk myszy','@right':'Prawy przycisk myszy','@double':'Podwójne kliknięcie','@back':'Wstecz','@forward':'Dalej','@strips':'Włącz/wyłącz paski dotykowe','@strip-mode':'Zmień tryb pasków dotykowych'}
def button_title(v):
    return ACTIONS.get(v,v.replace('<Control>','Ctrl+').replace('<Shift>','Shift+').replace('<Alt>','Alt+').replace('<Super>','Super+') or 'Brak działania')
def validate_buttons(data):
    if not isinstance(data,dict) or set(data)-set(LAYERS):raise ValueError(tr('Nieprawidłowe warstwy'))
    for mapping in data.values():
        if not isinstance(mapping,dict):raise ValueError(tr('Nieprawidłowa warstwa'))
        for ch,value in mapping.items():
            if ch not in LETTERS or len(ch)!=1 or not isinstance(value,str):raise ValueError(tr('Nieprawidłowe przypisanie'))
            if value and value not in ACTIONS:parse_shortcut(value)
    return data
def legacy(data):
    return {'':{ch:data['gnome'][ch]['keybinding'] for ch in LETTERS if data['gnome'].get(ch,{}).get('action')=='keybinding'}}
def profile_buttons(data):
    return validate_buttons(data['buttons'] if 'buttons' in data else legacy(data))
def management(root, strict=False):
    try:return _management(root)
    except (OSError,ValueError,TypeError):
        if strict:raise
        return {'layer':'Shift+Ctrl','assignments':{}}
def _management(root):
    p=root/'profile-layer.json'
    d=json.loads(read_text(p)) if exists(p) else {'layer':'Shift+Ctrl','assignments':{'N':'previous','O':'next','P':'list'}}
    if not isinstance(d,dict) or d.get('layer') not in LAYERS or not isinstance(d.get('assignments'),dict):raise ValueError(tr('Nieprawidłowa warstwa profili'))
    for ch,v in d['assignments'].items():
        if len(ch)!=1 or ch not in LETTERS or not isinstance(v,str) or (v not in ('','next','previous','list','help') and not re.fullmatch(r'[0-9a-f]{32}',v)):
            raise ValueError(tr('Nieprawidłowa warstwa profili'))
    d['assignments'].setdefault('P','list')
    d['assignments'].setdefault('M','help')
    return d
def swap(data,a,b):
    d=copy.deepcopy(data); x=d.pop(a,{});y=d.pop(b,{})
    if x:d[b]=x
    if y:d[a]=y
    return d

def validate_profile_db(db):
    if not isinstance(db,dict) or not isinstance(db.get('profiles'),dict):raise ValueError('Invalid profile database')
    profiles=db['profiles'];active=db.get('active')
    if active is not None and (not isinstance(active,str) or active not in profiles):raise ValueError('Invalid active profile')
    for k,item in profiles.items():
        if not re.fullmatch(r'[0-9a-f]{32}',k) or not isinstance(item,dict) or not isinstance(item.get('name'),str) or not 1<=len(item['name'])<=80 or not isinstance(item.get('data'),dict):raise ValueError('Invalid profile')
        data=item['data']
        if not isinstance(data.get('gnome'),dict) or any(not isinstance(data['gnome'].get(n),dict) for n in ['tablet','pen',*LETTERS]):raise ValueError('Invalid GNOME settings')
        from huion_strip_common import validate_config
        data['buttons']=profile_buttons(data);data['strips']=validate_config(data.get('strips'))
    return db
