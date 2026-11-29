#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
import sys
if __name__ == "__main__" and "--gui" not in sys.argv:
    from huion_session import main
    main()
    sys.exit(0)
from huion_i18n import _ as tr, preference, set_language
import gi, json, string, subprocess, uuid, socket, os, threading, signal
from huion_diagnostics import report
from huion_profiles_common import *
from huion_strip_common import effective, migrate_global, global_layer, swap_layers, put_layer
from pathlib import Path
from datetime import datetime
from os import environ

gi.require_version('Gtk','4.0'); gi.require_version('Adw','1')
from gi.repository import Gtk, Adw, Gio, GLib, Gdk
VERSION='1.0.0'
CREATED='28.11.2026'
AUTHOR='Waldemar Hawro (it-sensei.pl)'
BASE='/org/gnome/desktop/peripherals/'
TABLET=BASE+'tablets/256c:006e/'
PEN=BASE+'stylus/default-256c:006e/'
PREFIX='org.gnome.desktop.peripherals.tablet'
ROOT=(Path.home()/'.config' if Path(__file__).resolve()==Path('/opt/huion-tablet-manager/huion-tablet-manager.py') else Path(environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config'))))/'huion-tablet-manager'
LABELS={'none':tr('Określone przez program'),'help':tr('Pokaż przypisania przycisków'),'switch-monitor':tr('Zmień przypisanie do monitora'),'keybinding':tr('Skrót klawiaturowy'),'default':tr('Domyślne'),'middle':tr('Środkowy przycisk myszy'),'right':tr('Prawy przycisk myszy'),'back':tr('Wstecz'),'forward':tr('Dalej'),'absolute':tr('Tryb pióra'),'relative':tr('Tryb myszy')}
class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id='pl.local.HuionTabletManager',flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.background=False; self.settings=[]; self.backed=False; self.win=None; self.exiting=False
    def hide_main(self,*_):
        if self.exiting:return False
        self.win.set_visible(False)
        self.maybe_exit()
        return True
    def maybe_exit(self):
        def check():
            if not self.exiting and not (self.win and self.win.get_visible()) and not getattr(self,'quick_window',None) and not getattr(self,'assignment_window',None):
                self.exiting=True;self.quit()
            return False
        GLib.idle_add(check)
    def quit_manager(self,*_):
        if not self.exiting:
            try:
                with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as client:client.sendto(b'quit',str(ROOT/'profile-request.sock'))
            except OSError:pass
        self.exiting=True
        for name in ('assignment_window','quick_window'):
            w=getattr(self,name,None)
            if w is not None:w.close()
        self.quit()
    def on_terminate(self):
        self.exiting=True;self.quit_manager()
        return GLib.SOURCE_REMOVE
    def do_shutdown(self):
        if getattr(self,'request_watch',0):
            GLib.source_remove(self.request_watch);self.request_watch=0
        if hasattr(self,'request_socket'):
            self.request_socket.close()
            (ROOT/'gui-request.sock').unlink(missing_ok=True)
        Adw.Application.do_shutdown(self)
    def visible_timer(self,seconds,callback):
        # UI-only refreshes are unnecessary while the main window is hidden.
        def tick():
            if self.win.get_visible():callback()
            return True
        self.win.connect('notify::visible',lambda *_: callback() if self.win.get_visible() else None)
        return GLib.timeout_add_seconds(seconds,tick)
    def settings_for(self,suffix,path):
        schema=Gio.SettingsSchemaSource.get_default().lookup(PREFIX+suffix,True)
        if not schema: return None
        s=Gio.Settings.new_full(schema,None,path); self.settings.append(s); return s
    def backup(self):
        if self.backed:return
        ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
        target=ROOT/('backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.ini')
        data=subprocess.check_output(['dconf','dump',BASE],text=True)
        target.write_text(data); self.backed=True
    def write(self,s,key,value):
        try:
            self.backup()
            if not s.set_value(key,value):raise ValueError(tr('GNOME odrzucił wartość'))
            return True
        except Exception as e:
            self.toast.add_toast(Adw.Toast.new(str(e)));return False
    def valid(self,s,k):return s is not None and k in s.props.settings_schema.list_keys()
    def group(self,page,title,description=''):
        g=Adw.PreferencesGroup(title=title,description=description);page.add(g);return g
    def page(self,name,icon):
        p=Adw.PreferencesPage(title=name,icon_name=icon);self.stack.add_titled(p,name,name);self.stack.get_page(p).set_icon_name(icon);return p
    def switch(self,g,s,k,title,description=''):
        if not self.valid(s,k):return
        r=Adw.SwitchRow(title=title,subtitle=description,active=s.get_boolean(k));g.add(r)
        r.set_sensitive(s.is_writable(k))
        r.connect('notify::active',lambda *_: self.write(s,k,GLib.Variant('b',r.get_active())) if r.get_active()!=s.get_boolean(k) else None)
        s.connect('changed::'+k,lambda *_:r.set_active(s.get_boolean(k)))
    def combo(self,g,s,k,title,description=''):
        if not self.valid(s,k):return None
        kind,vals=s.props.settings_schema.get_key(k).get_range().unpack()
        if kind!='enum':return None
        r=Adw.ComboRow(title=title,subtitle=description,model=Gtk.StringList.new([LABELS.get(v,v) for v in vals]));g.add(r)
        def sync(*_):
            v=s.get_string(k)
            if v in vals:r.set_selected(vals.index(v))
        sync();r.set_sensitive(s.is_writable(k))
        r.connect('notify::selected',lambda *_:self.write(s,k,GLib.Variant('s',vals[r.get_selected()])) if r.get_selected()<len(vals) and vals[r.get_selected()]!=s.get_string(k) else None)
        s.connect('changed::'+k,sync);return r
    def shortcut(self,g,s,k,action):
        if not self.valid(s,k):return
        r=Adw.ActionRow(title=tr('Skrót klawiaturowy'));g.add(r)
        b=Gtk.Button(valign=Gtk.Align.CENTER);r.add_suffix(b)
        def sync(*_):
            b.set_label(s.get_string(k) or tr('Ustaw skrót'));r.set_visible(s.get_string(action)=='keybinding')
        sync();s.connect('changed::'+k,sync);s.connect('changed::'+action,sync)
        def capture(*_):
            d=Gtk.Window(title=tr('Ustaw skrót klawiaturowy'),transient_for=b.get_root(),modal=True,default_width=420,default_height=220)
            box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16)
            for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(20)
            d.set_child(box)
            box.append(Gtk.Label(label=tr('Naciśnij kombinację klawiszy, następnie OK.'),wrap=True))
            pending=[s.get_string(k)]
            preview=Gtk.Label(label=pending[0] or tr('Brak skrótu'));preview.add_css_class('title-2');box.append(preview)
            buttons=Gtk.Box(spacing=8,halign=Gtk.Align.END);box.append(buttons)
            cancel=Gtk.Button(label=tr('Anuluj'));ok=Gtk.Button(label='OK');ok.add_css_class('suggested-action');buttons.append(cancel);buttons.append(ok)
            ok.set_sensitive(bool(pending[0]))
            cancel.connect('clicked',lambda *_:d.close())
            def apply(*_):
                if self.write(s,k,GLib.Variant('s',pending[0])):d.close()
            ok.connect('clicked',apply)
            c=Gtk.EventControllerKey();c.set_propagation_phase(Gtk.PropagationPhase.CAPTURE);d.add_controller(c)
            def key(_,keyval,keycode,state):
                if keyval==Gdk.KEY_Escape:d.close();return True
                if Gdk.keyval_name(keyval) in ('Control_L','Control_R','Shift_L','Shift_R','Alt_L','Alt_R','Super_L','Super_R','Meta_L','Meta_R'):return True
                mask=state & Gtk.accelerator_get_default_mod_mask()
                if not Gtk.accelerator_valid(keyval,mask) and not Gdk.keyval_to_unicode(keyval):return True
                pending[0]=Gtk.accelerator_name(keyval,mask)
                preview.set_label(Gtk.accelerator_get_label(keyval,mask));ok.set_sensitive(True);return True
            c.connect('key-pressed',key);d.present()
        b.connect('clicked',capture)
    def monitors(self,g,s):
        if not self.valid(s,'output'):return
        row=Adw.ComboRow(title=tr('Monitor'));g.add(row);busy=False;values=[]
        def refresh(*_):
            nonlocal busy,values
            busy=True
            try:
                bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
                state=bus.call_sync('org.gnome.Mutter.DisplayConfig','/org/gnome/Mutter/DisplayConfig','org.gnome.Mutter.DisplayConfig','GetCurrentState',None,None,Gio.DBusCallFlags.NONE,2000,None).unpack()
                active={tuple(m) for logical in state[2] for m in logical[5]}
                values=[['','','']];names=[tr('Wszystkie monitory / domyślnie')]
                for spec,modes,props in state[1]:
                    if tuple(spec) not in active:continue
                    connector,vendor,model,serial=spec;values.append([vendor,model,serial,connector]);names.append(f'{model} ({connector})')
                current=s.get_strv('output');idx=next((i for i,v in enumerate(values) if v==current or (len(current)==3 and v[:3]==current)),None)
                if idx is None:idx=len(values);values.append(current);names.append(tr('Aktualne przypisanie (niedostępne)'))
                row.set_model(Gtk.StringList.new(names));row.set_selected(idx);row.set_sensitive(s.is_writable('output'));row.set_subtitle(tr('Ekran, na którym pióro steruje kursorem.'))
            except Exception as e:row.set_sensitive(False);row.set_subtitle(tr('Nie można odczytać monitorów Mutter'))
            finally:busy=False
        refresh();s.connect('changed::output',refresh)
        def changed(*_):
            i=row.get_selected()
            if not busy and i<len(values) and values[i]!=s.get_strv('output'):self.write(s,'output',GLib.Variant('as',values[i]))
        row.connect('notify::selected',changed)
        b=Gtk.Button(label=tr('Odśwież monitory'),valign=Gtk.Align.CENTER);b.connect('clicked',refresh);r=Adw.ActionRow(title=tr('Wykrywanie ekranów'));r.add_suffix(b);g.add(r)
        own=Gtk.Button(label=tr('Przypisz'),valign=Gtk.Align.CENTER); rr=Adw.ActionRow(title=tr('Własny ekran tabletu'),subtitle=tr('Wybierz ekran Kamvas Pro 20'));rr.add_suffix(own);g.add(rr)
        def assign(*_):
            matches=[v for v in values if len(v)==4 and v[0]=='HAT' and v[1]=='Kamvas Pro 20']
            if len(matches)==1:self.write(s,'output',GLib.Variant('as',matches[0]))
            else:self.toast.add_toast(Adw.Toast.new(tr('Nie znaleziono jednoznacznie ekranu Kamvas.')))
        own.connect('clicked',assign)
    def pressure(self,g,s):
        if not self.valid(s,'pressure-curve'):return
        area=Gtk.DrawingArea(content_width=420,content_height=240,hexpand=True)
        g.add(area)
        values=list(s.get_value('pressure-curve').unpack())
        if len(values)!=4:values=[0,0,100,100]
        dragging=[None]; origin=[0,0]; busy=[False]; spins=[]
        def geometry(w,h):return 38,12,max(1,w-54),max(1,h-42)
        def draw(widget,cr,w,h):
            x,y,ww,hh=geometry(w,h)
            def pt(a,b):return x+ww*a/100,y+hh*(1-b/100)
            cr.set_source_rgba(.5,.5,.5,.22)
            for i in range(5):
                xx=x+ww*i/4; yy=y+hh*i/4
                cr.move_to(xx,y);cr.line_to(xx,y+hh);cr.move_to(x,yy);cr.line_to(x+ww,yy)
            cr.stroke();cr.set_source_rgb(.5,.5,.5);cr.set_dash([4,4]);cr.move_to(*pt(0,0));cr.line_to(*pt(100,100));cr.stroke();cr.set_dash([])
            cr.set_source_rgb(.18,.55,.85);cr.set_line_width(3);cr.move_to(*pt(0,0));cr.curve_to(*pt(*values[:2]),*pt(*values[2:]),*pt(100,100));cr.stroke()
            cr.set_line_width(1)
            for endpoint,i in [((0,0),0),((100,100),2)]:
                cr.move_to(*pt(*endpoint));cr.line_to(*pt(*values[i:i+2]));cr.stroke();cr.arc(*pt(*values[i:i+2]),7,0,6.283);cr.fill()
            cr.set_source_rgb(.5,.5,.5);cr.set_font_size(12);cr.move_to(x,y+hh+20);cr.show_text(tr('Nacisk fizyczny →'));cr.move_to(2,y+10);cr.show_text('100');cr.move_to(18,y+hh);cr.show_text('0')
        area.set_draw_func(draw)
        def sync(*_):
            if dragging[0] is not None:return
            values[:]=s.get_value('pressure-curve').unpack();busy[0]=True
            for spin,v in zip(spins,values):spin.set_value(v)
            busy[0]=False;area.queue_draw()
        def commit():
            self.write(s,'pressure-curve',GLib.Variant('ai',values));sync()
        def begin(_,x,y):
            gx,gy,w,h=geometry(area.get_width(),area.get_height());origin[:]=[x,y]
            distances=[(x-(gx+w*values[i]/100))**2+(y-(gy+h*(1-values[i+1]/100)))**2 for i in (0,2)]
            dragging[0]=(0 if distances[0]<=distances[1] else 2) if min(distances)<400 else None
        def update(_,dx,dy):
            i=dragging[0]
            if i is None:return
            x,y,w,h=geometry(area.get_width(),area.get_height())
            values[i]=max(0,min(100,round((origin[0]+dx-x)*100/w)))
            values[i+1]=max(0,min(100,round((1-(origin[1]+dy-y)/h)*100)))
            area.queue_draw()
        def end(*_):
            if dragging[0] is not None:dragging[0]=None;commit()
        gesture=Gtk.GestureDrag();gesture.connect('drag-begin',begin);gesture.connect('drag-update',update);gesture.connect('drag-end',end);area.add_controller(gesture)
        for i,title in enumerate((tr('Punkt 1 — X'),tr('Punkt 1 — Y'),tr('Punkt 2 — X'),tr('Punkt 2 — Y'))):
            spin=Adw.SpinRow.new_with_range(0,100,1);spin.set_title(title);spin.set_value(values[i]);g.add(spin);spins.append(spin)
            def changed(*_,i=i,spin=spin):
                if not busy[0]:values[i]=int(spin.get_value());commit()
            spin.connect('notify::value',changed)
        s.connect('changed::pressure-curve',sync)
        reset=Gtk.Button(label=tr('Przywróć liniową krzywą'),halign=Gtk.Align.END);g.add(reset)
        def restore(*_):values[:]=[0,0,100,100];commit()
        reset.connect('clicked',restore)
    def pen_test(self,page):
        g=self.group(page,tr('Test pióra'),tr('Rysuj piórem. Wskaźnik pokazuje nacisk przekazany aplikacji przez GNOME.'))
        area=Gtk.DrawingArea(content_width=420,content_height=220,hexpand=True);g.add(area)
        bar=Gtk.LevelBar(min_value=0,max_value=1);g.add(bar)
        label=Gtk.Label(label=tr('Nacisk: 0%'));g.add(label)
        strokes=[];active=[None]
        def draw(_,cr,w,h):
            cr.set_source_rgb(.97,.97,.97);cr.paint();cr.set_source_rgb(.12,.16,.22);cr.set_line_cap(1)
            for stroke in strokes:
                for i,(x,y,p) in enumerate(stroke):
                    cr.set_line_width(1+12*p)
                    if i:cr.move_to(*stroke[i-1][:2]);cr.line_to(x,y);cr.stroke()
                    else:cr.arc(x,y,(1+12*p)/2,0,6.283);cr.fill()
        area.set_draw_func(draw)
        stylus=Gtk.GestureStylus();area.add_controller(stylus)
        def point(controller,x,y):
            ok,p=controller.get_axis(Gdk.AxisUse.PRESSURE);p=max(0,min(1,p)) if ok else 0
            bar.set_value(p);label.set_label(f'Nacisk: {p:.0%}' if ok else tr('Brak danych nacisku'))
            if active[0] is not None:active[0].append((x,y,p));area.queue_draw()
        def down(c,x,y):
            active[0]=[];strokes.append(active[0]);point(c,x,y)
        def up(*_):active[0]=None;bar.set_value(0);label.set_label(tr('Nacisk: 0%'))
        stylus.connect('down',down);stylus.connect('motion',point);stylus.connect('up',up)
        clear=Gtk.Button(label=tr('Wyczyść pole'),halign=Gtk.Align.END);g.add(clear)
        def wipe(*_):strokes.clear();active[0]=None;area.queue_draw()
        clear.connect('clicked',wipe)
    def capture_strip(self,entry,button,validate):
        d=Gtk.Window(title=tr('Ustaw skrót klawiaturowy'),transient_for=button.get_root(),modal=True,default_width=440,default_height=220)
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12);d.set_child(box)
        for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(20)
        box.append(Gtk.Label(label=tr('Naciśnij skrót, następnie kliknij OK.'),wrap=True))
        pending=[entry.get_text()];preview=Gtk.Label(label=pending[0]);box.append(preview)
        buttons=Gtk.Box(spacing=8,halign=Gtk.Align.END);box.append(buttons)
        cancel=Gtk.Button(label=tr('Anuluj'));ok=Gtk.Button(label='OK');buttons.append(cancel);buttons.append(ok);ok.set_sensitive(False)
        cancel.connect('clicked',lambda *_:d.close())
        def apply(*_):entry.set_text(pending[0]);d.close()
        ok.connect('clicked',apply)
        c=Gtk.EventControllerKey();c.set_propagation_phase(Gtk.PropagationPhase.CAPTURE);d.add_controller(c)
        def key(_,keyval,keycode,state):
            if keyval==Gdk.KEY_Escape:d.close();return True
            mask=state & Gtk.accelerator_get_default_mod_mask()
            name=Gdk.keyval_name(Gdk.keyval_to_lower(keyval)) or ''
            name={'bracketleft':'LEFTBRACE','bracketright':'RIGHTBRACE'}.get(name,name)
            prefix=''.join('<'+n+'>' for flag,n in [(Gdk.ModifierType.CONTROL_MASK,'Control'),(Gdk.ModifierType.SHIFT_MASK,'Shift'),(Gdk.ModifierType.ALT_MASK,'Alt'),(Gdk.ModifierType.SUPER_MASK,'Super')] if mask & flag)
            candidate=prefix+name
            try:validate(candidate)
            except ValueError:preview.set_label(tr('Nieobsługiwany klawisz'));ok.set_sensitive(False);return True
            pending[0]=candidate;preview.set_label(Gtk.accelerator_get_label(keyval,mask));ok.set_sensitive(True);return True
        c.connect('key-pressed',key);d.present()
    def help_window(self,*_):
        w=Adw.Window(title=tr('Instrukcja obsługi'),transient_for=self.win,default_width=820,default_height=720)
        v=Adw.ToolbarView();v.add_top_bar(Adw.HeaderBar());page=Adw.PreferencesPage();v.set_content(page);w.set_content(v)
        sections=[('1. Pierwsze uruchomienie', 'Huion Tablet Manager służy do konfiguracji Kamvas Pro 20 (GT1901) w GNOME. Podłącz przewód obrazu oraz USB. Panel uruchamiaj jako zwykły użytkownik, bez sudo. Sterownik DIGImend i oryginalne ustawienia GNOME pozostają bez zmian. Backendami można zarządzać w zakładce Tablet, w sekcji Obsługa urządzenia.'), ('2. Tablet — wybór monitora', 'Tablet ekranowy jest jednocześnie monitorem i urządzeniem wskazującym. Wybór monitora określa, gdzie pióro steruje kursorem, a nie gdzie komputer wyświetla obraz.\n\n• Własny ekran tabletu: najlepszy wybór do pisania i rysowania bezpośrednio na ekranie Kamvas. Kliknij Przypisz.\n• Inny monitor: pozwala używać Kamvas jak zwykłego tabletu graficznego, patrząc na drugi ekran.\n• Wszystkie monitory: obszar tabletu może odpowiadać całemu pulpitowi. Przy dwóch ekranach obok siebie utrudnia to precyzyjne pisanie.\n\nPrzy powielaniu obrazu różnica może być niewidoczna. Po zmianie połączeń kliknij Odśwież monitory.'), ('3. Mapowanie', 'Opcje dodatkowe znajdziesz pod Pokaż więcej ustawień.\n\nTryb pióra (bezwzględny): dotknięcie lewego górnego rogu tabletu przenosi kursor do lewego górnego rogu przypisanego ekranu. Po podniesieniu pióra i przyłożeniu go w innym miejscu kursor przeskakuje do nowej pozycji. To naturalny tryb pisania i rysowania na ekranie.\n\nTryb myszy (względny): liczy się kierunek i odległość ruchu, a nie miejsce przyłożenia pióra. Można podnieść pióro, przesunąć je i kontynuować ruch kursora, jak myszą. Przydatne przede wszystkim na tabletach bez ekranu. Działanie tego trybu na GT1901 nie zostało potwierdzone.\n\nZalecenie dla Kamvas: tryb pióra.'), ('4. Proporcje i orientacja', 'Zachowaj proporcje: zapobiega różnej skali ruchu w poziomie i pionie, gdy proporcje tabletu i przypisanego ekranu są inne. Bez tej opcji okrąg może stać się elipsą. Z opcją część powierzchni tabletu może pozostać niewykorzystana. Przy ekranie Kamvas 16:9 i mapowaniu na jego własny ekran zwykle nie trzeba jej włączać.\n\nTryb leworęczny: służy do zmiany orientacji współrzędnych, zwykle przy fizycznym obróceniu tabletu o 180°. Nie zamienia automatycznie funkcji wszystkich przycisków. Na ekranowym Kamvas zwykle pozostaw go wyłączony. Obsługa tej opcji zależy od GNOME i sterownika; nie została potwierdzona na GT1901.'), ('5. Pióro — krzywa nacisku', 'Oś pozioma wykresu oznacza nacisk wejściowy, a pionowa nacisk przekazywany aplikacji. Przekątna oznacza reakcję liniową: np. 50% wejścia odpowiada 50% wyjścia.\n\nKrzywa powyżej przekątnej daje mocniejszą reakcję przy lekkim nacisku — przydatne do pisania bez mocnego dociskania pióra. Krzywa poniżej przekątnej daje delikatniejszą reakcję — przydatne do cienkich linii i precyzyjnego rysowania.\n\nPrzeciągnij dwa punkty kontrolne lub wpisz ich współrzędne 0–100. Punkty sterują kształtem krzywej, nie są punktami pomiarowymi. Zmiany zapisują się w GNOME; przeciąganie zatwierdza się po puszczeniu punktu. Przywrócenie krzywej liniowej usuwa indywidualną korektę.\n\nW polu testowym narysuj kilka linii, stopniowo zwiększając nacisk. Obserwuj grubość i wskaźnik procentowy. Pole pokazuje nacisk dostarczony przez GNOME, nie surowy odczyt sprzętu. Inne aplikacje mogą dodatkowo stosować własną charakterystykę pędzla.'), ('6. Pióro — przyciski', 'Dwa boczne przyciski pióra można przypisać do funkcji myszy, nawigacji, przełączania monitora lub własnego skrótu, zależnie od opcji udostępnionych przez GNOME. Prawy przycisk myszy otwiera menu kontekstowe, środkowy bywa używany do przesuwania płótna. Wstecz i Dalej przydają się w przeglądarce.\n\nWybierz Własny skrót, otwórz przechwytywanie, naciśnij kombinację i zatwierdź OK. Anuluj pozostawia poprzedni skrót. Zmiana samej funkcji jest stosowana od razu.'), ('7. Przyciski tabletu', 'Schemat odpowiada fizycznemu układowi: A–H po lewej, I–P po prawej, od góry do dołu. Kliknij wybrany przycisk i ustaw funkcję. W trybie natywnym Określone przez program pozostawia obsługę aplikacji; Pomoc GNOME pokazuje pomoc systemową; Przełącz monitor zmienia ekran mapowania; Własny skrót wykonuje kombinację klawiszy.\n\nPrzykłady: Ctrl+Z — cofnięcie, Ctrl+S — zapis, Ctrl+C — kopiowanie, Ctrl+V — wklejanie, Escape — wyjście z trybu lub anulowanie. Działanie zależy od aktywnej aplikacji. Zmiana funkcji jest natychmiastowa; przechwycony skrót zatwierdź OK. OK w oknie przycisku zamyka okno, nie cofa wcześniejszych zmian.'), ('8. Paski — uruchomienie i ustawienia', 'Oba paski wysyłają identyczne raporty HID, dlatego mają wspólną konfigurację. Nie można obecnie przypisać osobnej funkcji każdemu z nich.\n\nUruchom backend w zakładce Tablet. Alternatywnie w osobnym terminalu (przykład dla plików w Pobrane):\n\nsudo python3 ~/Pobrane/huion-strip-backend.py "${XDG_CONFIG_HOME:-$HOME/.config}/huion-tablet-manager/strips.json"\n\nPozostaw terminal otwarty. Ctrl+C kończy obsługę. Proces automatycznie wykrywa ponowne podłączenie USB.\n\nObsługa pasków — włącza lub wyłącza generowanie działań. Odwróć kierunek — zamienia reakcję na ruch w przeciwnych kierunkach. Czułość 1–5 — liczba kroków generowanych przy zmianie położenia palca; większa wartość oznacza szybszą reakcję, nie większą dokładność czujnika. Kliknij Zastosuj, aby zapisać zmiany. Przywróć domyślne od razu zapisuje ustawienia fabryczne programu.'), ('9. Paski — gotowe funkcje', '• Przewijanie pionowe: dokumenty, strony WWW, listy.\n• Przewijanie poziome: szerokie arkusze Calc, osie czasu.\n• Powiększanie / pomniejszanie: wysyła Ctrl+kółko myszy; działa w programach obsługujących ten gest.\n• Rozmiar pędzla: wysyła klawisze [ i ]; przydatne np. w programach graficznych z takim przypisaniem.\n• Głośność: reguluje dźwięk systemowy.\n• Przełączanie kart: Ctrl+Tab i Ctrl+Shift+Tab, np. w przeglądarce.\n• Brak działania: paski nie wykonują żadnej funkcji.\n• Własne skróty: pozwalają przypisać dowolne obsługiwane kombinacje do obu kierunków ruchu.'), ('10. Paski — własne skróty w praktyce', 'Wybierz Własne skróty, kliknij Przechwyć przy każdym kierunku, naciśnij kombinację i zatwierdź OK. Następnie kliknij Zastosuj. Kierunek dodatni i ujemny odpowiadają przeciwnym ruchom palca; w razie potrzeby użyj Odwróć kierunek.\n\nPrzykładowe pary skrótów (dodatni / ujemny):\n• Ctrl+Z / Ctrl+Shift+Z — cofanie i ponawianie zapisów, np. na cyfrowej tablicy.\n• Page Up / Page Down — poprzedni i następny slajd w pokazie prezentacji lub przewijanie stron.\n• Ctrl+Page Up / Ctrl+Page Down — przełączanie arkuszy Calc.\n• Lewo / Prawo — przesuwanie pozycji filmu w odtwarzaczach obsługujących te klawisze.\n• Super+Page Up / Super+Page Down — przełączanie obszarów roboczych GNOME, jeśli tak skonfigurowano system.\n• Własne klawisze programu graficznego — zmiana krycia pędzla, obrót płótna lub zmiana klatki animacji.\n\nSkróty zależą od aktywnej aplikacji i jej konfiguracji. Sprawdź je najpierw na klawiaturze. Program obecnie powtarza skrót podczas przesuwania palca, dlatego do cofania operacji lub zmiany slajdów zacznij od czułości 1 i krótkich ruchów. Tryb pojedynczy wykonuje jedną czynność na gest. Profile automatyczne dla poszczególnych aplikacji również nie są jeszcze dostępne.'), ('11. Rozwiązywanie problemów i kopie ustawień', 'Jeżeli tablet nie reaguje, sprawdź USB, najlepiej bezpośredni port USB 3.0, oraz komunikat o podłączeniu. Jeżeli kursor trafia na inny ekran, odśwież monitory i przypisz własny ekran. Jeśli paski nie działają, sprawdź, czy proces obsługi jest uruchomiony, czy obsługa jest włączona i czy kliknięto Zastosuj.\n\nPrzed pierwszą zmianą ustawień GNOME w każdej sesji panel zapisuje kopię dconf w katalogu wskazanym w Informacjach. Konfiguracja pasków znajduje się osobno w strips.json. Kopia dconf nie obejmuje tego pliku. Automatyczne przywracanie kopii nie jest jeszcze dostępne. Oryginalne panele GNOME pozostają dostępne i współdzielą ustawienia tabletu z tym programem.')]
        sections.append(('12. Rozszerzone funkcje przycisków', 'Wybierz funkcję z listy. Skrót klawiaturowy odsłania pole przechwytywania. Kliknięcia myszy są krótkimi kliknięciami po zwolnieniu modyfikatorów, nie przeciąganiem. Wstecz i Dalej wysyłają boczne przyciski myszy. Zmiana monitora przechodzi kolejno przez aktywne ekrany i wszystkie monitory. Zmiana trybu pasków przełącza gotowe tryby, bez własnych skrótów i trybu Brak działania. Funkcje monitora i pasków wymagają działającego panelu w tle. Określone przez program jest dostępne tylko w trybie natywnym. W podglądzie kliknij Zmień przypisania, aby otworzyć zakładkę Przyciski na aktualnie wyświetlanej warstwie.'))
        sections.append(("13. Profile ustawień", 'Profile ustawień pozwalają zapisać bieżącą konfigurację tabletu, pióra, przycisków i zapisanych pasków. Najpierw kliknij Zastosuj w zakładce Paski, następnie w zakładce Tablet rozwiń Zarządzaj zapisanymi profilami i wybierz Utwórz w wierszu Zapisz jako nowy profil. Podaj nazwę, np. GIMP lub LibreOffice. Zapisz w wierszu Zmień ustawienia aktywnego profilu aktualizuje aktywny profil, a nie pozycję wybraną na liście. Zmień nazwę i Usuń dotyczą profilu wybranego na liście. Zastosuj profil wczytuje wybraną pozycję po potwierdzeniu; niezapisane zmiany zostaną zastąpione. Zmiana nazwy nie zmienia identyfikatora. Usunięcie profilu nie zmienia bieżących ustawień. Profile są lokalne, w profiles.json. Import i eksport dotyczą pojedynczego profilu JSON. Import nie aktywuje profilu. Gotowe szablony zachowują ustawienia monitora i pióra, zmieniają przyciski i paski; przed utworzeniem wybierz Podgląd, aby zobaczyć funkcje A–P, paski i źródło. Skróty zależą od wersji aplikacji i wymagają sprawdzenia praktycznego. Przyciski zapisu i zastosowania są nieaktywne, gdy nie mają nic do zmiany. Skróty przełączania profili są dostępne w warstwie zarządzania profilami.'))
        sections.append(('14. Warstwy pasków i zarządzanie profilami','Warstwa oznaczona jako globalna jest wspólna dla wszystkich profili. Ustaw w niej przełączanie profili, aby zawsze móc wrócić. Zamiana warstw obejmuje przyciski i paski. W podglądzie wybierz osobno konfigurację przycisków lub pasków. Firefox może inaczej interpretować przewijanie przy wciśniętym Shift; Calc obsługuje je poprawnie.'))
        for title,body in sections:
            g=self.group(page,tr(title));label=Gtk.Label(label=tr(body),wrap=True,xalign=0,selectable=True,max_width_chars=90);label.set_margin_top(8);label.set_margin_bottom(12);g.add(label)
            if title=='3. Mapowanie':
                diagram=Gtk.DrawingArea(content_width=460,content_height=150)
                def draw(widget,cr,width,height):
                    cr.scale(width/460,height/150);cr.set_line_width(2)
                    for x in (15,245):
                        cr.set_source_rgb(.35,.48,.65);cr.rectangle(x,28,195,95);cr.stroke()
                    cr.set_source_rgb(.2,.65,.5)
                    for x,y in ((55,52),(170,98),(285,52),(330,80)):
                        cr.arc(x,y,5,0,6.283);cr.fill()
                    cr.move_to(55,52);cr.line_to(170,98);cr.stroke();cr.move_to(285,52);cr.line_to(330,80);cr.stroke()
                    cr.set_source_rgb(.5,.5,.5);cr.set_font_size(13);cr.move_to(15,18);cr.show_text(tr('Bezwzględne: pozycja'));cr.move_to(245,18);cr.show_text(tr('Względne: przesunięcie'))
                diagram.set_draw_func(draw);g.add(diagram)
        w.present()
    def strips(self,page):
        from huion_strip_common import DEFAULTS, MODES, load, save, parse_shortcut, layer_config, CUSTOM_MODES
        cfg=load(ROOT/'strips.json')
        if not (ROOT/'strips.json').exists():save(ROOT/'strips.json',cfg)
        g=self.group(page,tr('Paski dotykowe'),tr('Oba paski mają wspólną konfigurację. Wybierz warstwę i zastosuj jej ustawienia przed zmianą warstwy.'))
        selector=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6);g.add(selector)
        selector.append(Gtk.Label(label=tr('Warstwa'),xalign=0));layerrow=Gtk.DropDown(hexpand=True);selector.append(layerrow);self.strip_layer=layerrow
        g=self.group(page,'');g.set_margin_top(12)
        def labels():
            i=layerrow.get_selected();layerrow.set_model(Gtk.StringList.new([(tr('Podstawowa') if not k else k)+(tr(' (globalna — profile)') if k==global_layer(ROOT) else '') for k in LAYERS]));layerrow.set_selected(i if i<8 else 0)
        self.strip_labels=labels;labels()
        enabled=Adw.SwitchRow(title=tr('Obsługa pasków'),active=cfg['enabled']);g.add(enabled)
        mode_labels=[tr(v) for v in MODES.values()]
        mode=Adw.ComboRow(title=tr('Funkcja'),model=Gtk.StringList.new(mode_labels),selected=list(MODES).index(cfg['mode']))
        # Reserve enough space for the longest localized function in the selected value.
        mode_factory=Gtk.SignalListItemFactory()
        def setup_mode_label(factory,item):
            label=Gtk.Label(xalign=0)
            width=max(label.create_pango_layout(value).get_pixel_size()[0] for value in mode_labels)
            label.set_size_request(width+8,-1)
            item.set_child(label)
        def bind_mode_label(factory,item):
            item.get_child().set_text(item.get_item().get_string())
        mode_factory.connect('setup',setup_mode_label)
        mode_factory.connect('bind',bind_mode_label)
        mode.set_factory(mode_factory)
        g.add(mode)
        reverse=Adw.SwitchRow(title=tr('Odwróć kierunek'),active=cfg['reverse']);g.add(reverse)
        sensitivity=Adw.SpinRow.new_with_range(1,5,1);sensitivity.set_title(tr('Czułość'));sensitivity.set_subtitle(tr('Liczba kroków na zmianę położenia palca'));sensitivity.set_value(cfg['sensitivity']);g.add(sensitivity)
        gesture=Adw.ComboRow(title=tr('Tryb gestu'),model=Gtk.StringList.new([tr('Ciągły'),tr('Pojedynczy')]));g.add(gesture)
        custom=self.group(page,tr('Własne skróty'),tr('Format GNOME, np. &lt;Control&gt;z lub &lt;Control&gt;&lt;Shift&gt;z. Skróty dotyczą obu pasków.'))
        entries=[]
        for k,title in [('up',tr('Kierunek dodatni')),('down',tr('Kierunek ujemny'))]:
            r=Adw.EntryRow(title=title);r.set_text(cfg[k]);custom.add(r);entries.append(r)
            capture=Gtk.Button(label=tr('Przechwyć'),valign=Gtk.Align.CENTER);r.add_suffix(capture);capture.connect('clicked',lambda b,r=r:self.capture_strip(r,b,parse_shortcut))
        def visibility(*_):custom.set_visible(list(MODES)[mode.get_selected()] in CUSTOM_MODES)
        mode.connect('notify::selected',visibility);visibility()
        def apply(*_):
            try:
                new=dict(enabled=enabled.get_active(),mode=list(MODES)[mode.get_selected()],reverse=reverse.get_active(),sensitivity=int(sensitivity.get_value()),up=entries[0].get_text(),down=entries[1].get_text())
                new['gesture']=('continuous','single')[gesture.get_selected()]
                if new['mode'] in CUSTOM_MODES:parse_shortcut(new['up']);parse_shortcut(new['down'])
                allcfg=load(ROOT/'strips.json');layer=LAYERS[layerrow.get_selected()]
                if layer==global_layer(ROOT):save(ROOT/'global-strips.json',new)
                else:save(ROOT/'strips.json',put_layer(allcfg,layer,new))
                self.toast.add_toast(Adw.Toast.new(tr('Zapisano ustawienia pasków')))
            except Exception as e:self.toast.add_toast(Adw.Toast.new(str(e)))
        actions=self.group(page,tr('Zapis ustawień'),tr('Proces obsługi odczytuje zmiany automatycznie.'))
        pathrow=Adw.ActionRow(title=tr('Plik konfiguracji'),subtitle=str(ROOT/'strips.json'));actions.add(pathrow)
        actionbar=Gtk.Box(spacing=8,halign=Gtk.Align.END,margin_top=12);actions.add(actionbar)
        reset=Gtk.Button(label=tr('Przywróć domyślne'));actionbar.append(reset)
        b=Gtk.Button(label=tr('Zastosuj'));b.add_css_class('suggested-action');b.connect('clicked',apply);actionbar.append(b)
        def restore(*_):
            enabled.set_active(DEFAULTS['enabled']);mode.set_selected(list(MODES).index(DEFAULTS['mode']));reverse.set_active(False);sensitivity.set_value(1);entries[0].set_text(DEFAULTS['up']);entries[1].set_text(DEFAULTS['down']);gesture.set_selected(0);apply()
        reset.connect('clicked',restore)
        def refresh(cfg):
            cfg=layer_config(effective(ROOT,cfg),LAYERS[layerrow.get_selected()]);gesture.set_selected(int(cfg['gesture']=='single'))
            enabled.set_active(cfg['enabled']);mode.set_selected(list(MODES).index(cfg['mode']));reverse.set_active(cfg['reverse']);sensitivity.set_value(cfg['sensitivity']);entries[0].set_text(cfg['up']);entries[1].set_text(cfg['down'])
        self.strip_refresh=refresh
        layerrow.connect('notify::selected',lambda *_:refresh(load(ROOT/'strips.json')))
        refresh(cfg)
    def profiles(self,page,t,p):
        from huion_strip_common import load, save, parse_shortcut, MODES, validate_config
        path=ROOT/'profiles.json'
        strips_path=ROOT/'strips.json'
        fields=[('tablet',t,['output','mapping','keep-aspect','left-handed','area']),('pen',p,['pressure-curve','pressure-range','button-action','button-keybinding','secondary-button-action','secondary-button-keybinding','tertiary-button-action','tertiary-button-keybinding'])]
        for ch in string.ascii_uppercase[:16]:
            fields.append((ch,self.settings_for('.pad-button',TABLET+'button'+ch+'/'),['action','keybinding']))
        fields=[(name,obj,[k for k in keys if self.valid(obj,k)]) for name,obj,keys in fields]
        def snapshot():
            return {'gnome':{name:{k:obj.get_value(k).unpack() for k in keys} for name,obj,keys in fields},'strips':load(strips_path),'buttons':self.read_buttons()}
        def normalize(v):return json.loads(json.dumps(v))
        def notify(msg):self.toast.add_toast(Adw.Toast.new(msg))
        try:
            db=json.loads(path.read_text()) if path.exists() else {'active':None,'profiles':{}}
            from huion_profiles_common import validate_profile_db
            db=validate_profile_db(db)
        except Exception as e:
            self.profile_db={'active':None,'profiles':{}}
            self.profile_activate=lambda *_:None
            self.profile_refresh=lambda *_:None
            self.profile_persist=lambda *_:None
            self.group(page,tr('Profile ustawień'),tr('Nie można odczytać profili. Plik pozostawiono bez zmian: ')+str(e));return
        for item in db['profiles'].values():
            item['data']['buttons']=profile_buttons(item['data']);item['data']['strips']=validate_config(item['data']['strips'])
        self.profile_db=db
        g=self.group(page,tr('Profile ustawień'),tr('Zapisuj całe zestawy ustawień pod własnymi nazwami. Zmiany GNOME działają od razu; paski zapisz przyciskiem Zastosuj przed zapisaniem profilu.'))
        status=Adw.ActionRow(title=tr('Aktywny profil'));g.add(status)
        row=Adw.ComboRow(title=tr('Wybierz profil'));g.add(row);ids=[]
        def selected():
            i=row.get_selected();return ids[i] if i<len(ids) else None
        controls={}
        def update(*_):
            active=db['profiles'].get(db.get('active'))
            status.set_subtitle((active['name']+(tr(' — niezapisane zmiany') if normalize(snapshot())!=active['data'] else tr(' — zapisany'))) if active else tr('Brak aktywnego profilu'))
            current=normalize(snapshot()); chosen=db['profiles'].get(selected())
            for key,enabled in [('apply',bool(chosen and (selected()!=db.get('active') or current!=chosen['data']))),('save',bool(active and current!=active['data'])),('rename',bool(chosen)),('delete',bool(chosen)),('export',bool(chosen))]:
                if key in controls:controls[key].set_sensitive(enabled)
            return True
        def refresh(preferred=None):
            ids[:]=sorted(db['profiles'],key=lambda k:db['profiles'][k]['name'].casefold())
            row.set_model(Gtk.StringList.new([db['profiles'][k]['name'] for k in ids]))
            if preferred in ids:row.set_selected(ids.index(preferred))
            update()
        def persist(new):
            save(path,new);db.clear();db.update(new)
        def copydb():return normalize(db)
        def ask_name(title,initial,callback):
            d=Gtk.Window(title=title,transient_for=self.win,modal=True,default_width=420)
            box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12)
            for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(20)
            d.set_child(box);entry=Gtk.Entry(text=initial,placeholder_text=tr('Nazwa profilu'));box.append(entry)
            bar=Gtk.Box(spacing=8,halign=Gtk.Align.END);box.append(bar)
            cancel=Gtk.Button(label=tr('Anuluj'));ok=Gtk.Button(label='OK');bar.append(cancel);bar.append(ok)
            cancel.connect('clicked',lambda *_:d.close())
            def accept(*_):
                try:
                    name=entry.get_text().strip()
                    if not name or len(name)>80:raise ValueError(tr('Podaj nazwę od 1 do 80 znaków'))
                    callback(name);d.close()
                except Exception as e:notify(str(e))
            ok.connect('clicked',accept);entry.connect('activate',accept);d.present()
        def confirm(title,body,callback):
            d=Adw.AlertDialog(heading=title,body=body)
            d.add_response('cancel',tr('Anuluj'));d.add_response('ok',tr('Potwierdź'));d.set_default_response('cancel');d.set_close_response('cancel')
            def response(_,r):
                if r=='ok':
                    try:callback()
                    except Exception as e:notify(str(e))
            d.connect('response',response);d.present(self.win)
        def unique(name,except_id=None):
            if any(k!=except_id and v['name'].casefold()==name.casefold() for k,v in db['profiles'].items()):raise ValueError(tr('Profil o tej nazwie już istnieje'))
        def create(name):
            unique(name);k=uuid.uuid4().hex;new=copydb();new['profiles'][k]={'name':name,'data':normalize(snapshot())};new['active']=k;persist(new);refresh(k);notify(tr('Zapisano profil: ')+name)
        def save_active(*_):
            k=db.get('active')
            if k not in db['profiles']:ask_name(tr('Zapisz nowy profil'),'',create);return
            new=copydb();new['profiles'][k]['data']=normalize(snapshot());persist(new);refresh(k);notify(tr('Zapisano aktywny profil'))
        def rename(*_):
            k=selected()
            if not k:return
            def change(name):
                unique(name,k);new=copydb();new['profiles'][k]['name']=name;persist(new);refresh(k)
            ask_name(tr('Zmień nazwę'),db['profiles'][k]['name'],change)
        def delete(*_):
            k=selected()
            if not k:return
            def remove():
                new=copydb();del new['profiles'][k]
                if new['active']==k:new['active']=None
                persist(new);refresh();notify(tr('Usunięto profil; bieżące ustawienia pozostają'))
            confirm(tr('Usunąć profil?'),db['profiles'][k]['name'],remove)
        def validate(data, writable=False):
            profile_buttons(data)
            changes=[]
            for name,obj,keys in fields:
                for key in keys:
                    old=obj.get_value(key);value=GLib.Variant(old.get_type_string(),data['gnome'][name][key])
                    if not obj.props.settings_schema.get_key(key).range_check(value):raise ValueError(tr('Nieprawidłowa wartość: ')+key)
                    if not old.equal(value):
                        if writable and not obj.is_writable(key):raise ValueError(tr('Ustawienie zablokowane: ')+key)
                        changes.append((obj,key,old,value))
            data['strips']=validate_config(data['strips'])
            return changes
        def activate(k):
            data=db['profiles'][k]['data'];before=normalize(snapshot());changes=validate(data,True);cfg=data['strips']
            self.backup();done=[]
            try:
                for obj,key,old,value in changes:
                    if not obj.set_value(key,value):raise ValueError(tr('GNOME odrzucił ')+key)
                    done.append((obj,key,old))
                Gio.Settings.sync();save(strips_path,cfg);self.write_buttons(profile_buttons(data))
                new=copydb();new['active']=k;persist(new)
            except Exception:
                for obj,key,old in reversed(done):obj.set_value(key,old)
                Gio.Settings.sync();save(strips_path,before['strips']);self.write_buttons(before['buttons']);raise
            self.strip_refresh(cfg);refresh(k);notify(tr('Aktywowano profil: ')+db['profiles'][k]['name'])
            notice=Gio.Notification.new('Huion Tablet Manager');notice.set_body(tr('Aktywowano profil: ')+db['profiles'][k]['name']);self.send_notification('active-profile',notice)
        def apply(*_):
            k=selected()
            if not k:return
            confirm(tr('Zastosować profil?'), tr('Bieżące niezapisane zmiany (także w formularzu pasków) zostaną zastąpione. Profil: ')+db['profiles'][k]['name'],lambda:activate(k))
        def add_saved(name,data):
            unique(name);validate(data);data['buttons']=profile_buttons(data);k=uuid.uuid4().hex;new=copydb();new['profiles'][k]={'name':name,'data':normalize(data)};persist(new);refresh(k);notify(tr('Dodano profil: ')+name+tr(' — wybierz Zastosuj profil'))
        def file_dialog(export=False):
            k=selected()
            if export and not k:return
            d=Gtk.FileChooserNative.new(tr('Eksport profilu') if export else tr('Import profilu'),self.win,Gtk.FileChooserAction.SAVE if export else Gtk.FileChooserAction.OPEN,tr('Zapisz') if export else tr('Otwórz'),tr('Anuluj'))
            f=Gtk.FileFilter();f.set_name(tr('Profile JSON'));f.add_pattern('*.json');d.add_filter(f)
            if export:d.set_current_name('huion-profile.json')
            def response(dialog,r):
                try:
                    if r!=Gtk.ResponseType.ACCEPT:return
                    filename=dialog.get_file().get_path()
                    if not filename:raise ValueError(tr('Wybierz plik lokalny'))
                    target=Path(filename)
                    if export:
                        item=db['profiles'][k];save(target,{'format':'huion-profile','version':1,'name':item['name'],'data':item['data']});notify(tr('Wyeksportowano profil'))
                    else:
                        if target.stat().st_size>1000000:raise ValueError(tr('Plik jest za duży'))
                        item=json.loads(target.read_text())
                        if item.get('format')!='huion-profile' or item.get('version')!=1:raise ValueError(tr('Nieobsługiwany format profilu'))
                        data=item['data'];validate(data);name=item['name']
                        if not isinstance(name,str):raise ValueError(tr('Nieprawidłowa nazwa'))
                        ask_name(tr('Importuj profil'),name[:80],lambda n:add_saved(n,data))
                except Exception as e:notify(str(e))
                finally:dialog.destroy()
            d.connect('response',response);d.show()
        templates={'Uniwersalny': ('vertical', [('<Control>z', tr('Cofnij')), ('', tr('Nieprzypisany')), ('<Control>s', tr('Zapisz')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], '', tr('Ogólny wzorzec'), '', '', tr('Skróty zależą od aplikacji; ponawianie pozostawiono wolne.')), 'GIMP': ('brush', [('<Control>z', tr('Cofnij')), ('<Control>y', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('p', tr('Pędzel')), ('<Shift>e', tr('Gumka')), ('n', tr('Ołówek')), ('o', tr('Pobierz kolor')), ('m', tr('Przesuń')), ('r', tr('Prostokątne zaznaczenie')), ('e', tr('Eliptyczne zaznaczenie')), ('f', tr('Odręczne zaznaczenie')), ('<Shift>b', tr('Wypełnij')), ('t', tr('Tekst')), ('x', tr('Zamień kolory')), ('d', tr('Kolory domyślne')), ('<Control><Shift>a', tr('Usuń zaznaczenie'))], 'https://docs.gimp.org/quickreference/gimp-keys-en.pdf', tr('Oficjalna karta skrótów (bez numeru wersji)'), '', '', tr('Paski [ / ] wymagają sprawdzenia w używanej wersji GIMP.')), 'Krita': ('brush', [('<Control>z', tr('Cofnij')), ('<Control><Shift>z', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('b', tr('Pędzel')), ('e', tr('Tryb gumki')), ('d', tr('Kolory domyślne')), ('x', tr('Zamień kolory')), ('i', tr('Zmniejsz krycie')), ('o', tr('Zwiększ krycie')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], 'https://docs.krita.org/en/user_manual/introduction_from_other_software/introduction_from_photoshop.html', tr('Dokumentacja online – wersja nieustalona'), '', '', tr('Skróty wyjściowe; sprawdź ustawienia Krita.')), 'Inkscape': ('zoom', [('<Control>z', tr('Cofnij')), ('<Control><Shift>z', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('F1', tr('Zaznaczanie')), ('F2', tr('Węzły')), ('F4', tr('Prostokąt')), ('F5', tr('Elipsa')), ('F6', tr('Ołówek')), ('F8', tr('Tekst')), ('F7', tr('Pobierz kolor')), ('3', tr('Powiększ zaznaczenie')), ('4', tr('Dopasuj rysunek')), ('5', tr('Dopasuj stronę')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], 'https://inkscape.org/doc/keys.html', tr('Wzorzec Inkscape 1.4'), '', '', tr('Sprawdź skróty i gest Ctrl+kółko w swojej wersji.')), 'LibreOffice Writer': ('vertical', [('<Control>z', tr('Cofnij')), ('<Control>y', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('<Control>b', tr('Pogrubienie')), ('<Control>i', tr('Kursywa')), ('<Control>u', tr('Podkreślenie')), ('<Control>f', tr('Znajdź')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], 'https://help.libreoffice.org/latest/en-US/text/swriter/04/01020000.html', tr('Pomoc online LibreOffice'), '', '', tr('Skróty domyślne mogą zależeć od konfiguracji systemu.')), 'LibreOffice Calc': ('custom', [('<Control>z', tr('Cofnij')), ('<Control>y', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('F2', tr('Edytuj komórkę')), ('<Control>f', tr('Znajdź')), ('<Control>Page_Up', tr('Poprzedni arkusz')), ('<Control>Page_Down', tr('Następny arkusz')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], 'https://help.libreoffice.org/latest/en-US/text/scalc/04/01020000.html', tr('Pomoc online LibreOffice'), '<Control>Page_Up', '<Control>Page_Down', tr('Skróty domyślne mogą zależeć od konfiguracji systemu.')), 'LibreOffice Impress': ('custom', [('<Control>z', tr('Cofnij')), ('<Control>y', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('F5', tr('Rozpocznij pokaz')), ('<Shift>F5', tr('Pokaz od bieżącego slajdu')), ('Escape', tr('Zakończ pokaz')), ('Page_Up', tr('Poprzedni efekt')), ('Page_Down', tr('Następny efekt')), ('b', tr('Czarny ekran w pokazie')), ('w', tr('Biały ekran w pokazie')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], 'https://help.libreoffice.org/latest/en-US/text/simpress/04/01020000.html', tr('Pomoc online LibreOffice'), '<Alt>Page_Up', '<Alt>Page_Down', tr('Paski i klawisze pokazu dotyczą aktywnego pokazu slajdów; krótkie gesty, czułość 1.')), 'Xournal++': ('vertical', [('<Control>z', tr('Cofnij')), ('<Control>y', tr('Ponów')), ('<Control>s', tr('Zapisz')), ('<Control><Shift>p', tr('Pióro')), ('<Control><Shift>e', tr('Gumka')), ('<Control><Shift>h', tr('Zakreślacz')), ('<Control><Shift>t', tr('Tekst')), ('<Control><Shift>o', tr('Zaznacz obiekt')), ('<Control>d', tr('Nowa strona')), ('<Control>Page_Up', tr('Poprzednia strona')), ('<Control>Page_Down', tr('Następna strona')), ('<Control>Home', tr('Pierwsza strona')), ('<Control>End', tr('Ostatnia strona')), ('<Control><Shift>a', tr('Przesuwanie')), ('F5', tr('Tryb prezentacji')), ('F11', tr('Pełny ekran'))], 'https://github.com/xournalpp/xournalpp/discussions/6182', tr('Lista społeczności z 7.01.2025 (wersja nieustalona)'), '', '', tr('Wymaga sprawdzenia praktycznego; przewijanie zamiast niepotwierdzonego gestu zoom.')), 'Tablica szkolna': ('vertical', [('<Control>z', tr('Cofnij')), ('', tr('Nieprzypisany')), ('<Control>s', tr('Zapisz')), ('<Control>c', tr('Kopiuj')), ('<Control>v', tr('Wklej')), ('<Control>x', tr('Wytnij'))], '', tr('Wzorzec ogólny'), '', '', tr('Nie jest przypisany do konkretnej aplikacji. Do odręcznych notatek wybierz Xournal++.'))}
        def template_create(*_):
            name=list(templates)[template_row.get_selected()];mode,items,source,version,up,down,note=templates[name];data=normalize(snapshot())
            for i,ch in enumerate(string.ascii_uppercase[:16]):
                shortcut=items[i][0] if i<len(items) else ''
                data['gnome'][ch].update(action='keybinding' if shortcut else 'none',keybinding=shortcut)
            data['buttons']=legacy(data)
            data['strips'].update(enabled=True,mode=mode,reverse=False,sensitivity=1,gesture='continuous',layers={})
            if mode=='custom':data['strips'].update(up=up,down=down)
            ask_name(tr('Utwórz profil z szablonu'),tr(name),lambda n:add_saved(n,data))
        def template_preview(*_):
            from huion_strip_common import MODES
            name=list(templates)[template_row.get_selected()];mode,items,source,version,up,down,note=templates[name]
            w=Adw.Window(title=tr('Podgląd: ')+tr(name),transient_for=self.win,modal=True,default_width=860,default_height=760)
            view=Adw.ToolbarView();view.add_top_bar(Adw.HeaderBar());pg=Adw.PreferencesPage();view.set_content(pg);w.set_content(view)
            g=self.group(pg,tr('Informacje'),version+' — '+note)
            if source:
                link=Gtk.LinkButton(uri=source,label=tr('Dokumentacja / źródło'));g.add(link)
            g=self.group(pg,tr('Przyciski A–P'),tr('Układ fizyczny tabletu — widok od przodu'))
            grid=Gtk.Grid(column_spacing=10,row_spacing=6);g.add(grid)
            screen=Gtk.Label(label='KAMVAS\nPRO 20');screen.add_css_class('title-1');screen.set_size_request(150,200);grid.attach(screen,2,0,2,9)
            for i,ch in enumerate(string.ascii_uppercase[:16]):
                key,label=items[i] if i<len(items) else ('',tr('Nieprzypisany'))
                shortcut=key.replace('<Control>','Ctrl+').replace('<Shift>','Shift+').replace('<Alt>','Alt+') or tr('Brak działania')
                box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2,hexpand=True)
                for value,style in ((label,'heading'),(shortcut,'dim-label')):
                    text=Gtk.Label(label=value,wrap=True,max_width_chars=23);text.add_css_class(style);box.append(text)
                frame=Gtk.Frame(child=box);box.set_margin_top(5);box.set_margin_bottom(5);box.set_margin_start(5);box.set_margin_end(5)
                r=i%8+(i%8>=4);grid.attach(frame,1 if i<8 else 4,r,1,1);grid.attach(Gtk.Label(label=ch),0 if i<8 else 5,r,1,1)
            for col in (1,4):grid.attach(Gtk.Label(label=tr('Pasek dotykowy')),col,4,1,1)
            g=self.group(pg,tr('Paski dotykowe'),tr(MODES[mode])+tr('; czułość 1'))
            if mode=='custom':g.add(Adw.ActionRow(title=tr('Dodatni / ujemny'),subtitle=up.replace('<','').replace('>','+')+' / '+down.replace('<','').replace('>','+')))
            w.present()
        def button(label,callback):
            b=Gtk.Button(label=label,valign=Gtk.Align.CENTER)
            def run(*_):
                try:callback()
                except Exception as e:notify(str(e))
            b.connect('clicked',run);return b
        apply_row=Adw.ActionRow(title=tr('Wczytywanie ustawień'))
        apply_button=button(tr('Zastosuj profil'),apply)
        controls['apply']=apply_button
        apply_button.add_css_class('suggested-action')
        apply_row.add_suffix(apply_button);g.add(apply_row)
        management=self.group(page,tr('Zarządzanie profilami'))
        extra=Adw.ExpanderRow(title=tr('Zarządzaj zapisanymi profilami'),subtitle=tr('Zapisywanie, zmiana nazwy i usuwanie'),expanded=False)
        management.add(extra)
        for title,subtitle,label,cb in [
            (tr('Zmień ustawienia aktywnego profilu'),tr('Zapisz bieżącą konfigurację w aktywnym profilu'),tr('Zapisz'),save_active),
            (tr('Zapisz jako nowy profil'),tr('Utwórz niezależny zestaw ustawień'),tr('Utwórz'),lambda:ask_name(tr('Nowy profil'),'',create)),
            (tr('Zmień nazwę profilu'),tr('Dotyczy profilu wybranego na liście'),tr('Zmień nazwę'),rename),
            (tr('Usuń profil'),tr('Dotyczy profilu wybranego na liście'),tr('Usuń'),delete)]:
            r=Adw.ActionRow(title=title,subtitle=subtitle)
            btn=button(label,cb)
            if cb is save_active:controls['save']=btn
            if cb is rename:controls['rename']=btn
            if cb is delete:controls['delete']=btn
            if cb is delete:btn.add_css_class('destructive-action')
            r.add_suffix(btn);extra.add_row(r)
        for title,label,callback in [(tr('Eksportuj wybrany profil'),tr('Eksportuj'),lambda:file_dialog(True)),(tr('Importuj profil z pliku'),tr('Importuj'),lambda:file_dialog(False))]:
            r=Adw.ActionRow(title=title);btn=button(label,callback);r.add_suffix(btn);extra.add_row(r)
            if label==tr('Eksportuj'):controls['export']=btn
        templates_row=Adw.ExpanderRow(title=tr('Gotowe szablony'),subtitle=tr('Utwórz własny profil na podstawie przykładu'),expanded=False);management.add(templates_row)
        template_row=Adw.ComboRow(title=tr('Szablon'),model=Gtk.StringList.new([tr(v) for v in templates]));templates_row.add_row(template_row)
        r=Adw.ActionRow(title=tr('Sprawdź przypisania'),subtitle=tr('Funkcje A–P, paski i źródło dokumentacji'));r.add_suffix(button(tr('Podgląd'),template_preview));templates_row.add_row(r)
        r=Adw.ActionRow(title=tr('Utwórz profil'),subtitle=tr('Zachowuje ustawienia monitora i pióra; zmienia przyciski i paski'));r.add_suffix(button(tr('Utwórz'),template_create));templates_row.add_row(r)
        row.connect('notify::selected',update)
        self.profile_persist=persist;self.profile_refresh=refresh;self.profile_activate=activate
        refresh(db.get('active'));self.visible_timer(1,update)
    def read_buttons(self):
        p=ROOT/'buttons.json'
        try:return validate_buttons(json.loads(p.read_text()) if p.exists() else {})
        except (OSError,ValueError,TypeError):return {}
    def write_buttons(self,data):
        save(ROOT/'buttons.json',validate_buttons(data))
        if hasattr(self,'buttons_refresh'):self.buttons_refresh()
    def quick_profiles(self):
        if getattr(self,'quick_window',None) is not None:
            self.quick_window.close();return
        if getattr(self,'assignment_window',None) is not None:
            self.assignment_window.close()
        db=self.profile_db
        d=Gtk.Window(title=tr('Wybierz profil'),application=self,default_width=440,default_height=400)
        d.set_modal(False)
        self.quick_window=d
        d.connect('close-request',lambda *_: (setattr(self,'quick_window',None),self.maybe_exit(),False)[2])
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12)
        for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(20)
        d.set_child(box)
        active=db['profiles'].get(db.get('active'))
        box.append(Gtk.Label(label=tr('Aktywny profil: ')+(active['name'] if active else tr('Brak')),xalign=0,wrap=True))
        box.append(Gtk.Label(label=tr('Wybierz profil, aby od razu zastosować jego ustawienia. Niezapisane zmiany zostaną zastąpione.'),xalign=0,wrap=True))
        scroll=Gtk.ScrolledWindow(vexpand=True);box.append(scroll)
        listing=Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE);listing.add_css_class('boxed-list');scroll.set_child(listing)
        ids=sorted(db['profiles'],key=lambda k:db['profiles'][k]['name'].casefold())
        selected=None
        for k in ids:
            r=Adw.ActionRow(title=GLib.markup_escape_text(db['profiles'][k]['name']),subtitle=tr('Aktywny profil') if k==db.get('active') else '',activatable=True)
            listing.append(r)
            if k==db.get('active'):selected=r
        if not ids:box.append(Gtk.Label(label=tr('Brak zapisanych profili. Utwórz profil w zakładce Tablet.'),wrap=True))
        error=Gtk.Label(wrap=True,xalign=0);box.append(error)
        actions=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=12);box.append(actions)
        configure=Gtk.Button(label=tr('Pokaż okno konfiguracji'),hexpand=True,halign=Gtk.Align.START);actions.append(configure)
        def open_configuration(*_):
            d.close()
            self.stack.set_visible_child_name('Tablet')
            self.win.present()
        configure.connect('clicked',open_configuration)
        cancel=Gtk.Button(label=tr('Anuluj'),halign=Gtk.Align.END);actions.append(cancel);cancel.connect('clicked',lambda *_:d.close())
        def choose(_,r):
            if r is None:return
            try:
                k=ids[r.get_index()]
                if k!=db.get('active'):self.profile_activate(k)
                d.close()
            except Exception as exc:error.set_label(str(exc))
        listing.set_activate_on_single_click(True);listing.connect('row-activated',choose)
        keys=Gtk.EventControllerKey();keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        def key(_,keyval,*args):
            if keyval==Gdk.KEY_Escape:d.close();return True
            if keyval in (Gdk.KEY_Return,Gdk.KEY_KP_Enter):
                if configure.has_focus() or cancel.has_focus():return False
                choose(listing,listing.get_selected_row());return True
            return False
        keys.connect('key-pressed',key);d.add_controller(keys)
        d.present()
        r=selected or listing.get_row_at_index(0)
        if r:listing.select_row(r);r.grab_focus()
    def show_assignments(self):
        from huion_strip_common import load, MODES, layer_config, CUSTOM_MODES
        if getattr(self,'assignment_window',None) is not None:
            self.assignment_window.close();return
        if getattr(self,'quick_window',None) is not None:
            self.quick_window.close()
        d=Gtk.Window(title=tr('Przypisania przycisków'),application=self,default_width=950,default_height=650)
        self.assignment_window=d
        path=ROOT/'help-visible.sock'
        if path.exists():path.unlink()
        endpoint=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);endpoint.bind(str(path));endpoint.setblocking(False);os.chmod(path,0o600)
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16)
        for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(24)
        d.set_child(box)
        heading=Gtk.Label();heading.add_css_class('title-1');box.append(heading)
        layerlabel=Gtk.Label();layerlabel.add_css_class('title-2');box.append(layerlabel)
        grid=Gtk.Grid(column_spacing=16,row_spacing=8,margin_top=12,halign=Gtk.Align.CENTER,vexpand=True);box.append(grid)
        screen=Gtk.Label(label='KAMVAS\nPRO 20');screen.add_css_class('title-1');screen.set_size_request(200,200);grid.attach(screen,2,0,1,9)
        cells={}
        for i,ch in enumerate(LETTERS):
            label=Gtk.Label(wrap=True,max_width_chars=25,width_chars=23);label.add_css_class('card');label.set_size_request(220,40)
            r=i%8+(i%8>=4);grid.attach(label,1 if i<8 else 3,r,1,1);grid.attach(Gtk.Label(label=ch),0 if i<8 else 4,r,1,1);cells[ch]=label
        strips=[]
        for col in (1,3):
            label=Gtk.Label(wrap=True,max_width_chars=25);label.add_css_class('dim-label');grid.attach(label,col,4,1,1);strips.append(label)
        box.append(Gtk.Label(label=tr('Przytrzymaj modyfikatory, aby zobaczyć inną warstwę. Esc — zamknij.')))
        actions=Gtk.Box(spacing=12);box.append(actions)
        change=Gtk.Button(label=tr('Zmień przypisania przycisków'),halign=Gtk.Align.START);actions.append(change)
        def configure(*_):
            selected=last_layer or ''
            d.close();self.button_view_mode.set_selected(1);self.button_layer.set_selected(LAYERS.index(selected));self.stack.set_visible_child_name(tr('Przyciski'));self.win.present()
        change.connect('clicked',configure)
        stripchange=Gtk.Button(label=tr('Zmień ustawienia pasków'),hexpand=True,halign=Gtk.Align.START);actions.append(stripchange)
        def configure_strips(*_):
            selected=last_layer or '';d.close();self.strip_layer.set_selected(LAYERS.index(selected));self.stack.set_visible_child_name(tr('Paski'));self.win.present()
        stripchange.connect('clicked',configure_strips)
        close=Gtk.Button(label=tr('Zamknij'),halign=Gtk.Align.END);actions.append(close);close.connect('clicked',lambda *_:d.close())
        names=[tr('Podstawowa'),'Shift','Ctrl',tr('Lewy Alt'),'Ctrl + Shift','Alt + Shift','Ctrl + Alt','Ctrl + Alt + Shift']
        def pretty(v):return v.replace('<Control>','Ctrl+').replace('<Shift>','Shift+').replace('<Alt>','Alt+').replace('<Super>','Super+')
        def refresh(layer):
            if layer not in LAYERS:return
            m=management(ROOT);special=layer==m['layer'];mapping=m['assignments'] if special else self.read_buttons().get(layer,{})
            active=self.profile_db['profiles'].get(self.profile_db.get('active'),{})
            heading.set_label(tr('Profil: ')+active.get('name',tr('Brak aktywnego profilu')))
            layerlabel.set_label(names[LAYERS.index(layer)]+(tr(' (zarządzanie profilami)') if special else ''))
            for ch,label in cells.items():
                v=mapping.get(ch,'');title=({'next':tr('Następny profil'),'previous':tr('Poprzedni profil'),'list':tr('Pokaż listę profili'),'help':tr('Pokaż przypisania przycisków')}.get(v,self.profile_db['profiles'].get(v,{}).get('name',tr('Brak działania'))) if special else tr(button_title(v)))
                label.set_label(title);label.set_opacity(1 if v else .45)
            cfg=layer_config(effective(ROOT,load(ROOT/'strips.json')),layer);desc=tr(MODES[cfg['mode']]) if cfg['enabled'] else tr('Wyłączony')
            if cfg['enabled'] and cfg['mode'] in CUSTOM_MODES:desc+=': '+pretty(cfg['up'])+' / '+pretty(cfg['down'])
            if cfg['enabled'] and cfg['reverse']:desc+=tr(' (odwrócony)')
            if cfg['enabled'] and cfg['gesture']=='single':desc+=tr(' (pojedynczy)')
            for label in strips:label.set_label(desc)
        keys=Gtk.EventControllerKey();keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        def pressed(_,keyval,*args):
            if keyval==Gdk.KEY_Escape:d.close();return True
            return False
        keys.connect('key-pressed',pressed);d.add_controller(keys)
        last_layer=None
        def tick():
            nonlocal last_layer
            if self.assignment_window is not d:return False
            latest=None
            try:
                for _ in range(32):
                    msg=endpoint.recv(64).decode('ascii',errors='ignore')
                    if msg.startswith('layer:') and msg[6:] in LAYERS:latest=msg[6:]
            except BlockingIOError:pass
            if latest is not None and latest!=last_layer:
                refresh(latest);last_layer=latest
            return True
        def cleanup(*_):
            self.assignment_window=None;endpoint.close();path.unlink(missing_ok=True);self.maybe_exit();return False
        d.connect('close-request',cleanup);GLib.timeout_add(40,tick);refresh('');d.present()

    def start_profile_listener(self):
        # Only fixed profile actions are accepted; no command execution.
        path=ROOT/'gui-request.sock'
        ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
        if path.exists():path.unlink()
        self.request_socket=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
        self.request_socket.bind(str(path));os.chmod(path,0o600);self.request_socket.setblocking(False)
        def poll():
            try:
                msg=self.request_socket.recv(256).decode('ascii')
                self.build_main()
                if msg=='open':self.win.present();return True
                db=self.profile_db;ids=sorted(db['profiles'],key=lambda k:db['profiles'][k]['name'].casefold())
                if msg=='help':self.show_assignments();return True
                if msg=='list':self.quick_profiles();return True
                if msg=='@monitor':
                    t=self.settings_for('',TABLET)
                    bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
                    state=bus.call_sync('org.gnome.Mutter.DisplayConfig','/org/gnome/Mutter/DisplayConfig','org.gnome.Mutter.DisplayConfig','GetCurrentState',None,None,Gio.DBusCallFlags.NONE,2000,None).unpack()
                    active={tuple(m) for logical in state[2] for m in logical[5]}
                    values=[['','','']]+[[v,m,s,c] for c,v,m,s in sorted(active)]
                    current=t.get_strv('output');i=next((i for i,v in enumerate(values) if v==current or (len(current)==3 and v[:3]==current)),-1)
                    self.write(t,'output',GLib.Variant('as',values[(i+1)%len(values)]));return True
                if msg in ('@strips','@strip-mode'):
                    from huion_strip_common import load, MODES
                    target=ROOT/('global-strips.json' if global_layer(ROOT)=='' else 'strips.json')
                    cfg=load(target)
                    if msg=='@strips':cfg['enabled']=not cfg['enabled']
                    else:
                        modes=[k for k in MODES if k not in ('none','custom','opacity','rotate','workspaces','profiles')];cfg['mode']=modes[(modes.index(cfg['mode'])+1)%len(modes)] if cfg['mode'] in modes else modes[0]
                    save(target,cfg);self.strip_refresh(load(ROOT/'strips.json'));return True
                if msg in ('next','previous') and ids:
                    i=ids.index(db['active']) if db.get('active') in ids else (-1 if msg=='next' else 0)
                    msg=ids[(i+(1 if msg=='next' else -1))%len(ids)]
                if msg in db['profiles'] and msg!=db.get('active'):self.profile_activate(msg)
            except BlockingIOError:pass
            except Exception as exc:
                if hasattr(self,'toast'):self.toast.add_toast(Adw.Toast.new(str(exc)))
                else:print(str(exc),file=sys.stderr)
            return True
        self.request_watch=GLib.io_add_watch(self.request_socket.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, lambda *_:poll())
    def extended_buttons(self,page):
        from huion_strip_common import parse_shortcut
        layers=LAYERS;names=[tr('Podstawowa'),'Shift','Ctrl',tr('Lewy Alt'),'Ctrl + Shift','Alt + Shift','Ctrl + Alt','Ctrl + Alt + Shift']
        g=self.group(page,tr('Rozszerzone przypisania'),tr('Kliknij przycisk na schemacie. Jedna warstwa służy do zarządzania profilami.'))
        layout=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6);g.add(layout)
        layercard=Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE);layercard.add_css_class('boxed-list');layout.append(layercard)
        layerline=Adw.ActionRow(title=tr('Warstwa przycisków'),activatable=False);layercard.append(layerline)
        row=Gtk.DropDown(valign=Gtk.Align.CENTER);layerline.add_suffix(row);self.button_layer=row
        count=Adw.ActionRow(activatable=False);layercard.append(count)
        swapcard=Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE,margin_top=6);swapcard.add_css_class('boxed-list');layout.append(swapcard)
        swaprow=Adw.ActionRow(title=tr('Zamień warstwy'),activatable=False);swapcard.append(swaprow)
        swapbutton=Gtk.Button(label=tr('Zamień'),valign=Gtk.Align.CENTER);swaprow.add_suffix(swapbutton)
        grid=Gtk.Grid(column_spacing=12,row_spacing=6,margin_top=24);layout.append(grid)
        screen=Gtk.Label(label='KAMVAS\nPRO 20');screen.add_css_class('title-1');screen.set_size_request(220,200);grid.attach(screen,2,0,2,9)
        buttons={}
        def labels():
            i=row.get_selected();row.set_model(Gtk.StringList.new([n+(tr(' (zarządzanie profilami)') if k==management(ROOT)['layer'] else '') for k,n in zip(layers,names)]));row.set_selected(i if i<8 else 0)
        def title(value):
            return {'next':tr('Następny profil'),'previous':tr('Poprzedni profil'),'list':tr('Pokaż listę profili'),'help':tr('Pokaż przypisania przycisków')}.get(value,self.profile_db['profiles'].get(value,{}).get('name',tr('Brak działania')))
        def refresh(*_):
            if row.get_selected()>=8:return
            layer=layers[row.get_selected()];m=management(ROOT);data=self.read_buttons();special=layer==m['layer'];mapping=m['assignments'] if special else data.get(layer,{})
            count.set_title(tr('Zaprogramowane funkcje')+': '+tr('{count}/16 w warstwie').format(count=sum(bool(v) for v in mapping.values())))
            for ch,b in buttons.items():
                v=mapping.get(ch,'');b.set_label(title(v) if special else tr(button_title(v)))
        def exchange(*_):
            a=layers[row.get_selected()];d=Gtk.Window(title=tr('Zamień warstwy'),transient_for=self.win,modal=True,default_width=560);box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12);d.set_child(box)
            for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(20)
            def layer_name(k):
                return names[layers.index(k)]+(tr(' (zarządzanie profilami)') if k==management(ROOT)['layer'] else '')
            box.append(Gtk.Label(label=tr('Wybrana warstwa:'),xalign=0))
            source=Gtk.Label(label=layer_name(a),xalign=0,wrap=True);source.add_css_class('heading');box.append(source)
            box.append(Gtk.Label(label=tr('Zamień z warstwą:'),xalign=0))
            choices=[k for k in layers if k!=a];combo=Gtk.DropDown.new_from_strings([layer_name(k) for k in choices]);box.append(combo)
            actions=Gtk.Box(spacing=8,halign=Gtk.Align.END);box.append(actions)
            cancel=Gtk.Button(label=tr('Anuluj'));cancel.connect('clicked',lambda *_:d.close());actions.append(cancel)
            ok=Gtk.Button(label=tr('Zamień'));ok.add_css_class('suggested-action');actions.append(ok)
            def commit(*_):
                try:
                    b=choices[combo.get_selected()];old=self.read_buttons();m=management(ROOT);db=json.loads(json.dumps(self.profile_db));new=json.loads(json.dumps(db));nm=json.loads(json.dumps(m))
                    from huion_strip_common import load
                    oldstrips=load(ROOT/'strips.json')
                    for item in new['profiles'].values():
                        item['data']['buttons']=swap(profile_buttons(item['data']),a,b)
                        item['data']['strips']=swap_layers(item['data']['strips'],a,b)
                    if m['layer']==a:nm['layer']=b
                    elif m['layer']==b:nm['layer']=a
                    save(ROOT/('backup-layers-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json'),{'profiles':db,'buttons':old,'management':m,'strips':oldstrips,'global_strips':load(ROOT/'global-strips.json')})
                    try:
                        self.profile_persist(new);self.write_buttons(swap(old,a,b));save(ROOT/'strips.json',swap_layers(oldstrips,a,b));save(ROOT/'profile-layer.json',nm)
                    except Exception:
                        self.profile_persist(db);self.write_buttons(old);save(ROOT/'strips.json',oldstrips);save(ROOT/'profile-layer.json',m);raise
                    labels();self.strip_labels();self.strip_refresh(load(ROOT/'strips.json'));row.set_selected(layers.index(b));refresh();self.profile_refresh(new.get('active'));d.close()
                except Exception as exc:self.toast.add_toast(Adw.Toast.new(str(exc)))
            ok.connect('clicked',commit);d.present()
        swapbutton.connect('clicked',exchange)
        def edit(_,ch):
            layer=layers[row.get_selected()];m=management(ROOT);special=layer==m['layer'];data=self.read_buttons()
            d=Gtk.Window(title=tr('Przycisk ')+ch+' — '+names[row.get_selected()],transient_for=self.win,modal=True,default_width=540,default_height=320)
            box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12);d.set_child(box)
            for side in ('top','bottom','start','end'):getattr(box,'set_margin_'+side)(20)
            if special:
                ids=['','previous','next','list','help']+sorted(self.profile_db['profiles'],key=lambda k:title(k).casefold());choice=Gtk.DropDown.new_from_strings([title(k) for k in ids]);v=m['assignments'].get(ch,'');choice.set_selected(ids.index(v) if v in ids else 0);box.append(choice)
            else:
                current=data.get(layer,{}).get(ch,'');ids=['','shortcut']+list(ACTIONS)
                box.append(Gtk.Label(label=tr('Funkcja przycisku'),xalign=0))
                choice=Gtk.DropDown.new_from_strings([tr('Brak działania'),tr('Skrót klawiaturowy')]+[tr(v) for v in ACTIONS.values()]);box.append(choice)
                choice.set_selected(ids.index(current) if current in ids else 1)
                fields=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8);box.append(fields)
                entry=Gtk.Entry(text=current if current not in ACTIONS else '');fields.append(entry)
                capture=Gtk.Button(label=tr('Przechwyć skrót'));fields.append(capture);capture.connect('clicked',lambda *_:self.capture_strip(entry,capture,parse_shortcut))
                def visibility(*_):fields.set_visible(choice.get_selected()==1)
                choice.connect('notify::selected',visibility);visibility()
            error=Gtk.Label(wrap=True);box.append(error);actions=Gtk.Box(spacing=8,halign=Gtk.Align.END);box.append(actions)
            cancel=Gtk.Button(label=tr('Anuluj'));ok=Gtk.Button(label='OK');actions.append(cancel);actions.append(ok);cancel.connect('clicked',lambda *_:d.close())
            def commit(*_):
                try:
                    if special:
                        m['assignments'][ch]=ids[choice.get_selected()];save(ROOT/'profile-layer.json',m)
                    else:
                        value=ids[choice.get_selected()]
                        if value=='shortcut':
                            value=entry.get_text().strip();parse_shortcut(value)
                        data.setdefault(layer,{})[ch]=value;self.write_buttons(data)
                    refresh();d.close()
                except Exception as exc:error.set_label(str(exc))
            ok.connect('clicked',commit);d.present()
        for i,ch in enumerate(LETTERS):
            b=Gtk.Button(hexpand=True);buttons[ch]=b;r=i%8+(i%8>=4);grid.attach(b,1 if i<8 else 4,r,1,1);grid.attach(Gtk.Label(label=ch),0 if i<8 else 5,r,1,1);b.connect('clicked',edit,ch)
        for col in (1,4):grid.attach(Gtk.Label(label=tr('Pasek dotykowy')),col,4,1,1)
        labels();row.connect('notify::selected',refresh);self.buttons_refresh=refresh;refresh();self.visible_timer(1,refresh)
        return g

    def backend_controls(self,page):
        installed=Path(__file__).resolve()==Path('/opt/huion-tablet-manager/huion-tablet-manager.py')
        g=self.group(page,tr('Obsługa urządzenia'),tr('Zainstalowane usługi systemowe. Zamknięcie panelu nie zatrzymuje obsługi.') if installed else tr('Uruchamianie wymaga autoryzacji administratora. Zamknięcie panelu nie zatrzymuje obsługi.'))
        for title,kind,script,config,device in (
            (tr('Backend przycisków'),'buttons','huion-button-backend.py','buttons.json','Huion Button Keyboard'),
            (tr('Backend pasków dotykowych'),'strips','huion-strip-backend.py','strips.json','Huion Strip Mouse')):
            row=Adw.ActionRow(title=title);button=Gtk.Button(label=tr('Uruchom'),valign=Gtk.Align.CENTER);row.add_suffix(button);g.add(row)
            unit=f'huion-{kind}-{os.getuid()}.service';state={'busy':False,'owned':False,'external':False}
            def refresh(row=row,button=button,unit=unit,state=state,device=device):
                if state['busy']:return True
                try:
                    result=subprocess.run(['/usr/bin/systemctl','show',unit,'--property=ActiveState','--value'],capture_output=True,text=True,timeout=1)
                    status=result.stdout.strip()
                    state['owned']=status in ('active','activating','deactivating','reloading')
                    running=False
                    for node in Path('/sys/class/input').glob('input*/name'):
                        try:
                            if node.read_text().strip()==device:running=True;break
                        except OSError:pass
                    state['external']=running and not state['owned']
                    row.set_subtitle(tr('Uruchomiony z panelu') if state['owned'] else tr('Uruchomiony poza panelem — zatrzymaj w terminalu') if running else tr('Nieuruchomiony'))
                    button.set_label(tr('Zatrzymaj') if state['owned'] else tr('Uruchom'));button.set_sensitive(not state['external'])
                except (OSError,subprocess.TimeoutExpired):row.set_subtitle(tr('Nie można sprawdzić stanu usługi'));button.set_sensitive(False)
                return True
            def toggle(*_,row=row,button=button,unit=unit,state=state,script=script,config=config,refresh=refresh):
                refresh()
                if state['busy'] or state['external']:return
                try:
                    if state['owned']:
                        args=['/usr/bin/systemctl','stop',unit] if installed else ['/usr/bin/pkexec','/usr/bin/systemctl','stop',unit]
                    else:
                        source=Path(__file__).resolve().parent/script
                        if not source.is_file():raise ValueError(tr('Brak pliku ')+script)
                        target=ROOT/config
                        if not target.exists():
                            if config=='buttons.json':save(target,{})
                            else:raise ValueError(tr('Brak konfiguracji pasków'))
                        args=['/usr/bin/systemctl','start',unit] if installed else ['/usr/bin/pkexec','/usr/bin/systemd-run','--collect','--unit='+unit,'--property=Type=exec','--property=KillSignal=SIGINT','--','/usr/bin/python3','-u',str(source),str(target.resolve())]
                    proc=Gio.Subprocess.new(args,Gio.SubprocessFlags.STDOUT_PIPE|Gio.SubprocessFlags.STDERR_PIPE)
                    state['busy']=True;button.set_sensitive(False);row.set_subtitle(tr('Oczekiwanie na autoryzację lub zakończenie operacji…'))
                    def finished(proc,result):
                        state['busy']=False
                        try:
                            _,out,err=proc.communicate_utf8_finish(result)
                            if not proc.get_successful():raise RuntimeError((err or out or tr('Operacja anulowana')).strip())
                        except Exception as exc:self.toast.add_toast(Adw.Toast.new(str(exc)))
                        refresh()
                    proc.communicate_utf8_async(None,None,finished)
                except Exception as exc:self.toast.add_toast(Adw.Toast.new(str(exc)));refresh()
            button.connect('clicked',toggle);refresh();self.visible_timer(2,refresh)
    def diagnostics(self,page):
        g=self.group(page,tr('Diagnostyka urządzenia'),tr('Raport tylko do odczytu. Nie zmienia ustawień ani sterowników.'))
        row=Adw.ActionRow(title=tr('Raport diagnostyczny'),subtitle=tr('Odśwież po podłączeniu tabletu lub zmianie stanu backendów.'))
        refresh=Gtk.Button(label=tr('Odśwież'),valign=Gtk.Align.CENTER);row.add_suffix(refresh);g.add(row)
        box=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=8,halign=Gtk.Align.END,margin_top=12,margin_bottom=12)
        copy=Gtk.Button(label=tr('Kopiuj raport'));export=Gtk.Button(label=tr('Zapisz raport'));box.append(copy);box.append(export);g.add(box)
        view=Gtk.TextView(editable=False,cursor_visible=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR,left_margin=12,right_margin=12,top_margin=12,bottom_margin=12)
        scroll=Gtk.ScrolledWindow(min_content_height=350,child=view);g.add(scroll)
        data={'text':''}
        def done(value):
            data['text']=value;view.get_buffer().set_text(value);refresh.set_sensitive(True);copy.set_sensitive(True);export.set_sensitive(True);return False
        def collect(*_):
            refresh.set_sensitive(False);copy.set_sensitive(False);export.set_sensitive(False);view.get_buffer().set_text(tr('Zbieranie informacji…'))
            gtk='.'.join(str(x) for x in (Gtk.get_major_version(),Gtk.get_minor_version(),Gtk.get_micro_version()))
            adw='.'.join(str(x) for x in (Adw.get_major_version(),Adw.get_minor_version(),Adw.get_micro_version()))
            display=Gdk.Display.get_default()
            display_type=display.__gtype__.name.lower() if display else ''
            session_type='wayland' if 'wayland' in display_type else 'x11' if 'x11' in display_type else None
            def worker():
                try:value=report(VERSION,gtk,adw,session_type)
                except Exception as exc:value=tr('Nie udało się zebrać raportu: ')+str(exc)
                GLib.idle_add(done,value)
            threading.Thread(target=worker,daemon=True).start()
        def clipboard(*_):
            self.win.get_clipboard().set(data['text']);self.toast.add_toast(Adw.Toast.new(tr('Raport skopiowany')))
        def save_report(*_):
            dialog=Gtk.FileDialog(title=tr('Zapisz raport diagnostyczny'),initial_name='Huion-raport.txt');snapshot=data['text']
            def finished(d,result):
                try:
                    f=d.save_finish(result);f.replace_contents(snapshot.encode('utf-8'),None,False,Gio.FileCreateFlags.NONE,None);self.toast.add_toast(Adw.Toast.new(tr('Raport zapisany')))
                except GLib.Error as exc:
                    if not exc.matches(Gtk.DialogError.quark(),Gtk.DialogError.DISMISSED):self.toast.add_toast(Adw.Toast.new(str(exc)))
            dialog.save(self.win,None,finished)
        refresh.connect('clicked',collect);copy.connect('clicked',clipboard);export.connect('clicked',save_report)
        copy.set_sensitive(False);export.set_sensitive(False);view.get_buffer().set_text(tr('Kliknij Odśwież, aby zebrać informacje.'))
    def do_command_line(self, command):
        args=command.get_arguments()[1:]
        if len(args)!=2 or args[0]!='--gui' or args[1] not in ('open','help','list'):return 2
        self.initial_request=args[1];self.activate();return 0
    def do_activate(self):
        if self.win is not None:self.win.present();return
        self.hold()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT,signal.SIGTERM,self.on_terminate)
        Gtk.Window.set_default_icon_name('pl.local.HuionTabletManager')
        action=Gio.SimpleAction.new('quit',None);action.connect('activate',self.quit_manager);self.add_action(action)
        self.set_accels_for_action('app.quit',['<Control>q'])
        self.build_main()
        self.start_profile_listener()
        if self.initial_request=='help':self.show_assignments()
        elif self.initial_request=='list':self.quick_profiles()
        else:self.win.present()
    def build_main(self):
        if self.win is not None:return
        self.win=Adw.ApplicationWindow(application=self,title='Huion Tablet Manager '+VERSION,default_width=820,default_height=680)
        self.win.connect('close-request',self.hide_main)
        view=Adw.ToolbarView();header=Adw.HeaderBar();view.add_top_bar(header)
        menu=Gio.Menu();menu.append(tr('Zakończ program'),'app.quit')
        menu_button=Gtk.MenuButton(icon_name='open-menu-symbolic',menu_model=menu,tooltip_text=tr('Menu programu'));header.pack_end(menu_button)
        self.stack=Adw.ViewStack();switcher=Adw.ViewSwitcher(stack=self.stack,policy=Adw.ViewSwitcherPolicy.WIDE);header.set_title_widget(switcher)
        self.toast=Adw.ToastOverlay(child=self.stack);view.set_content(self.toast);self.win.set_content(view)
        banner=Adw.Banner(title=tr("Tablet odłączony — podłącz kabel USB"),revealed=False);view.add_top_bar(banner)
        t=self.settings_for('',TABLET);p=self.settings_for('.stylus',PEN)
        page=self.page('Tablet','input-tablet-symbolic');self.profiles(page,t,p);self.backend_controls(page);g=self.group(page,'Huion KAMVAS Pro 20','GT1901 · 256c:006e')
        self.monitors(g,t)
        profile=Adw.ActionRow(title=tr('Profil sprzętowy'));g.add(profile)
        def check_usb():
            detected=False
            for dev in Path('/sys/bus/usb/devices').glob('*'):
                try:
                    if (dev/'idVendor').read_text().strip()=='256c' and (dev/'idProduct').read_text().strip()=='006e':detected=True;break
                except OSError:pass
            banner.set_revealed(not detected)
            profile.set_subtitle(tr('Kamvas GT1901 — podłączony') if detected else tr('Kamvas GT1901 — odłączony'))
            return True
        check_usb();self.visible_timer(1,check_usb)
        detected=not banner.get_revealed()
        extra=Adw.ExpanderRow(title=tr('Pokaż więcej ustawień'),subtitle=tr('Opcje rzadziej używane w tablecie ekranowym'),expanded=not detected);g.add(extra)
        class Rows:
            def add(self,row):extra.add_row(row)
        a=Rows()
        self.combo(a,t,'mapping',tr('Tryb mapowania'),tr('Położenie bezwzględne lub ruch względny; obsługa zależy od sterownika.'))
        self.switch(a,t,'keep-aspect',tr('Zachowaj proporcje'),tr('Ogranicza zniekształcenia przy różnych proporcjach powierzchni i ekranu.'))
        self.switch(a,t,'left-handed',tr('Tryb leworęczny'),tr('Zmienia orientację współrzędnych, jeśli sprzęt i GNOME to obsługują.'))
        page=self.page(tr('Pióro'),'input-tablet-symbolic');g=self.group(page,tr('Nacisk'),tr('Przeciągnij punkty kontrolne lub wpisz wartości 0–100.'));self.pressure(g,p);self.pen_test(page)
        for action,key,title in [('button-action','button-keybinding',tr('Pierwszy przycisk')),('secondary-button-action','secondary-button-keybinding',tr('Drugi przycisk'))]:
            g=self.group(page,title);self.combo(g,p,action,tr('Funkcja'));self.shortcut(g,p,key,action)
        page=self.page(tr('Przyciski'),'input-keyboard-symbolic');modegroup=self.group(page,tr('Konfiguracja przycisków'));mode=Adw.ComboRow(title=tr('Widok ustawień'),model=Gtk.StringList.new([tr('Natywny (GNOME)'),tr('Rozszerzony (8 warstw)')]));modegroup.add(mode);self.button_view_mode=mode;g=self.group(page,tr('Układ przycisków'),tr('Wybierz przycisk na schemacie, aby zmienić jego funkcję.'))
        grid=Gtk.Grid(column_spacing=12,row_spacing=6,column_homogeneous=False);g.add(grid)
        screen=Gtk.Label(label='KAMVAS\nPRO 20');screen.add_css_class('title-1');screen.set_size_request(220,200);grid.attach(screen,2,0,2,9)
        for i,ch in enumerate(string.ascii_uppercase[:16]):
            s=self.settings_for('.pad-button',TABLET+'button'+ch+'/');b=Gtk.Button(label=tr('Brak działania'),hexpand=True); row=(i%8)+(i%8>=4); grid.attach(b,1 if i<8 else 4,row,1,1); grid.attach(Gtk.Label(label=ch),0 if i<8 else 5,row,1,1)
            if not self.valid(s,'action'):b.set_sensitive(False);continue
            def sync(*_,s=s,b=b,ch=ch):
                a=s.get_string('action');b.set_label((s.get_string('keybinding') or tr('Ustaw skrót')) if a=='keybinding' and self.valid(s,'keybinding') else LABELS.get(a,a))
            sync();s.connect('changed::action',sync)
            if self.valid(s,'keybinding'):s.connect('changed::keybinding',sync)
            def edit(*_,s=s,ch=ch):
                d=Adw.Window(title=tr('Przycisk ')+ch,transient_for=self.win,modal=True,default_width=660,default_height=600);v=Adw.ToolbarView();v.add_top_bar(Adw.HeaderBar());pg=Adw.PreferencesPage();v.set_content(pg);d.set_content(v);gr=self.group(pg,tr('Przycisk ')+ch);self.combo(gr,s,'action',tr('Funkcja'));self.shortcut(gr,s,'keybinding','action');done=Gtk.Button(label='OK',halign=Gtk.Align.END);done.add_css_class('suggested-action');done.connect('clicked',lambda *_:d.close());gr.add(Adw.ActionRow(title=tr('Zmiany funkcji są stosowane na bieżąco'),activatable=False));gr.add(done);d.present()
            b.connect('clicked',edit)
        for col in (1,4):grid.attach(Gtk.Label(label=tr('Pasek dotykowy')),col,4,1,1)
        extended=self.extended_buttons(page)
        def view_mode(*_):
            g.set_visible(mode.get_selected()==0)
            if extended:extended.set_visible(mode.get_selected()==1)
        status=Adw.ActionRow(title=tr('Aktualna obsługa przycisków'));modegroup.add(status)
        mode.set_selected(1)
        def check_backend():
            # The virtual input device exists only while the backend is running.
            running=False
            for node in Path('/sys/class/input').glob('input*/name'):
                try:
                    if node.read_text().strip()=='Huion Button Keyboard':running=True;break
                except OSError:pass
            status.set_subtitle((tr('Rozszerzona — tablet odłączony') if banner.get_revealed() else tr('Backend rozszerzony uruchomiony')) if running else tr('GNOME — backend rozszerzony nie jest uruchomiony'))
            if running:mode.set_selected(1)
            mode.set_sensitive(not running)
            return True
        mode.connect('notify::selected',view_mode);view_mode();check_backend();self.visible_timer(1,check_backend)
        try:migrate_global(ROOT)
        except (OSError,ValueError,TypeError):pass
        self.strips(self.page(tr('Paski'),'preferences-system-symbolic'))
        self.diagnostics(self.page(tr('Diagnostyka'),'utilities-system-monitor-symbolic'))
        page=self.page(tr('Informacje'),'dialog-information-symbolic');g=self.group(page,'Huion Tablet Manager');logo=Gtk.Image.new_from_icon_name('pl.local.HuionTabletManager');logo.set_pixel_size(48);logo.set_margin_bottom(12);g.add(logo);author=Adw.ActionRow(title=tr('Autor, koncepcja i testy'),subtitle=AUTHOR);author.add_suffix(Gtk.LinkButton(uri='https://it-sensei.pl',label='it-sensei.pl',valign=Gtk.Align.CENTER));g.add(author);g.add(Adw.ActionRow(title=tr('Współpraca przy implementacji'),subtitle='ChatGPT (OpenAI)'));g.add(Adw.ActionRow(title=tr('Wersja'),subtitle=VERSION));g.add(Adw.ActionRow(title=tr('Data utworzenia'),subtitle=CREATED));helpbutton=Gtk.Button(label=tr('Instrukcja obsługi'),valign=Gtk.Align.CENTER);helpbutton.connect('clicked',self.help_window);hr=Adw.ActionRow(title=tr('Pomoc'),subtitle=tr('Opisy funkcji i przykłady'));hr.add_suffix(helpbutton);g.add(hr);g=self.group(page,tr('Bezpieczeństwo'),tr('Przed pierwszą zmianą w każdej sesji zapisywana jest kopia dconf.'));g.add(Adw.ActionRow(title=tr('Katalog kopii'),subtitle=str(ROOT)));g.add(Adw.ActionRow(title=tr('Oryginalne panele GNOME'),subtitle=tr('Pozostają bez zmian.')))
        languages=['auto','pl','en']
        lang=Adw.ComboRow(title='Język / Language',subtitle='Zmiana po zamknięciu wszystkich okien / Takes effect after closing all windows',model=Gtk.StringList.new(['Automatyczny / Automatic','Polski','English']),selected=languages.index(preference()));g.add(lang)
        lang.connect('notify::selected',lambda row,*args:set_language(languages[row.get_selected()]))
        try:m=management(ROOT,strict=True);save(ROOT/'profile-layer.json',m)
        except (OSError,ValueError,TypeError):pass
        g.add(Adw.ActionRow(title=tr('Praca w tle'),subtitle=tr('Zamknięcie ostatniego okna zwalnia proces graficzny. Menu → Zakończ program kończy panel, ale nie osobno uruchomione backendy.')))
        if not (ROOT/'buttons.json').exists():save(ROOT/'buttons.json',{})
App().run(sys.argv)
