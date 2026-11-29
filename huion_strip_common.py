# SPDX-License-Identifier: GPL-3.0-only
from huion_i18n import _ as tr
from huion_safe_config import read_text, exists
import json, re, os, tempfile
from evdev import ecodes as E
MODES={'none':'Brak działania','vertical':'Przewijanie pionowe','horizontal':'Przewijanie poziome','zoom':'Powiększanie / pomniejszanie','brush':'Rozmiar pędzla ([ / ])','volume':'Głośność','tabs':'Przełączanie kart','custom':'Własne skróty'}
DEFAULTS=dict(enabled=True,mode='vertical',reverse=False,sensitivity=1,up='<Control>z',down='<Control><Shift>z')
LAYERS=['','Shift','Ctrl','Alt','Shift+Ctrl','Shift+Alt','Ctrl+Alt','Shift+Ctrl+Alt']
MODES.update(brightness='Jasność ekranu',undo='Cofnij / ponów',opacity='Krycie pędzla (własne skróty)',rotate='Obrót płótna (własne skróty)',pages='Poprzednia / następna strona',workspaces='Przestrzenie robocze (własne skróty)',profiles='Poprzedni / następny profil')
CUSTOM_MODES={'custom','opacity','rotate','workspaces'}
DEFAULTS['gesture']='continuous'
def validate_config(d):
    if not isinstance(d,dict):raise ValueError(tr('Nieprawidłowa konfiguracja pasków'))
    def one(v):
        if not isinstance(v,dict):raise ValueError(tr('Nieprawidłowa warstwa pasków'))
        r={**DEFAULTS,**{k:v[k] for k in DEFAULTS if k in v}}
        if r['mode'] not in MODES or r['gesture'] not in ('continuous','single') or type(r['sensitivity']) is not int or not 1<=r['sensitivity']<=5 or any(type(r[k]) is not bool for k in ('enabled','reverse')):raise ValueError(tr('Nieprawidłowe ustawienia pasków'))
        if any(not isinstance(r[k],str) or len(r[k])>200 for k in ('up','down')):raise ValueError(tr('Nieprawidłowe skróty'))
        if r['mode'] in CUSTOM_MODES:
            for k in ('up','down'):parse_shortcut(r[k])
        return r
    layers=d.get('layers',{})
    if not isinstance(layers,dict) or set(layers)-set(LAYERS[1:]):raise ValueError(tr('Nieprawidłowe warstwy pasków'))
    return {**one(d),'layers':{k:one(v) for k,v in layers.items()}}
def layer_config(d,layer):
    return {k:d[k] for k in DEFAULTS} if not layer else d.get('layers',{}).get(layer,dict(DEFAULTS,enabled=False,mode='none'))
def load(path):
    try:return validate_config(json.loads(read_text(path)))
    except FileNotFoundError:return validate_config(DEFAULTS)
    except (OSError,ValueError,TypeError):return validate_config(dict(DEFAULTS,enabled=False))
def save(path,d):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
        json.dump(d,f);name=f.name
    os.replace(name,path)
def parse_shortcut(s):
    mods={'Control':E.KEY_LEFTCTRL,'Ctrl':E.KEY_LEFTCTRL,'Shift':E.KEY_LEFTSHIFT,'Alt':E.KEY_LEFTALT,'Super':E.KEY_LEFTMETA}
    parts=re.fullmatch(r'((?:<[A-Za-z]+>)*)([A-Za-z0-9_]+)',s)
    if not parts:raise ValueError(tr('Nieobsługiwany format skrótu'))
    names=re.findall(r'<(.*?)>',parts[1]);key=parts[2].upper();key={'RETURN':'ENTER','ESCAPE':'ESC','PAGE_UP':'PAGEUP','PAGE_DOWN':'PAGEDOWN'}.get(key,key)
    if any(n not in mods for n in names) or not re.fullmatch(r'[A-Z0-9]|F(?:[1-9]|1[0-2])|TAB|SPACE|ENTER|ESC|LEFT|RIGHT|UP|DOWN|PAGEUP|PAGEDOWN|HOME|END|BACKSPACE|DELETE|LEFTBRACE|RIGHTBRACE',key):raise ValueError(tr('Nieobsługiwany klawisz lub modyfikator'))
    return list(dict.fromkeys(mods[n] for n in names))+[getattr(E,'KEY_'+key)]

def put_layer(d,layer,value):
    d=validate_config(d)
    if layer:d['layers'][layer]=dict(value)
    else:d.update(value)
    return d

def swap_layers(d,a,b):
    x,y=layer_config(d,a),layer_config(d,b)
    return put_layer(put_layer(d,a,y),b,x)

def global_layer(root):
    from huion_profiles_common import management
    return management(root)['layer']

def effective(root,d):
    from huion_profiles_common import management
    management(root,strict=True)
    p=root/'global-strips.json'
    if not exists(p):return d
    return put_layer(d,global_layer(root),layer_config(load(p),''))

def migrate_global(root):
    p=root/'global-strips.json'
    if p.exists():return
    d=load(root/'strips.json');v=layer_config(d,global_layer(root))
    save(p,v)
