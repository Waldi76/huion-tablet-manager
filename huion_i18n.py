# SPDX-License-Identifier: GPL-3.0-only
import gettext, os, json, pwd
from pathlib import Path
ROOT = (Path.home()/'.config' if Path(__file__).parent == Path('/opt/huion-tablet-manager') else Path(os.environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config'))))/'huion-tablet-manager'
if os.environ.get("HUION_CONFIG_UID"):
    ROOT=Path(pwd.getpwuid(int(os.environ["HUION_CONFIG_UID"])).pw_dir)/".config/huion-tablet-manager"
def preference():
    try:
        from huion_safe_config import read_text
        v=json.loads(read_text(ROOT/'language.json')).get('language','auto')
        return v if v in ('auto','pl','en') else 'auto'
    except (OSError, ValueError, AttributeError): return 'auto'
def language():
    v=preference()
    if v!='auto': return v
    return 'pl' if (os.environ.get('LC_ALL') or os.environ.get('LC_MESSAGES') or os.environ.get('LANG') or '').lower().startswith('pl') else 'en'
def set_language(v):
    if v not in ('auto','pl','en'): raise ValueError(v)
    ROOT.mkdir(parents=True,exist_ok=True)
    from huion_strip_common import save
    save(ROOT/'language.json',{'language':v})
_catalog=gettext.NullTranslations()
if language()=='en':
    with Path(__file__).with_name('huion-en.mo').open('rb') as f: _catalog=gettext.GNUTranslations(f)
def _(message):
    return _catalog.gettext(message) if message else message

def current_translate(message):
    if not message: return message
    if language()=="en":
        with Path(__file__).with_name("huion-en.mo").open("rb") as f: return gettext.GNUTranslations(f).gettext(message)
    return message
