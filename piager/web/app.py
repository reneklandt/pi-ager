# -*- coding: utf-8 -*-
"""
Weboberflaeche des Pi-Agers (Flask).

  python3 -m piager.web.app [--host 0.0.0.0] [--port 8080]      (Entwicklung)
  gunicorn -w 1 --threads 8 -b 0.0.0.0:80 'piager.web.app:erzeugen()'      (Betrieb, siehe piager/system)

Liest den Zustand aus /run/pi-ager/zustand.json, schickt Befehle ueber /run/pi-ager/befehle und
schreibt Einstellungen nur ueber settings.store (atomar, geprueft).
"""
import csv
import functools
import io
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request, send_file,
                   send_from_directory, session, url_for)

from . import auth, changelog, datenbank, sprache, webcam
from ..core import austausch, benachrichtigung, meldungslog, mithermometer, schrankkalibrierung, systemlast, verlauf
from ..settings import schema, store
from ..werkzeuge import online

GERAETE = (('kuehlen', 'Kühlung'), ('heizung', 'Heizung'), ('befeuchter', 'Befeuchter'),
           ('entfeuchter', 'Entfeuchter'), ('abluft', 'Abluft'), ('umluft', 'Umluft'), ('licht', 'Licht'),
           ('uv', 'UV'))
MELDUNGEN = {'sensor': 'Sensor', 'netz': 'Netz', 'akku': 'USV-Akku', 'tuer': 'Tür', 'temp_max': 'Temperatur hoch',
             'temp_min': 'Temperatur tief', 'befeuchter': 'Befeuchter', 'zu_feucht': 'Feuchte hoch', 'feuchte_pendelt': 'Feuchte pendelt',
             'abtauen': 'Abtauen', 'reifetabelle': 'Reifetabelle', 'reifetabelle_ende': 'Reifetabelle fertig',
             'tabelle_abweichung': 'Abweichung Reifetabelle', 'schalter': 'Schalter', 'wartung': 'Wartung',
             'kalibrierung': 'Kalibrierung', 'kuehler_an': 'Kühlung (Strom)', 'kuehler_aus': 'Kompressor (Strom)',
             'schaltzustand': 'Schaltzustand',
             'notbetrieb': 'Notbetrieb', 'sensor_aussen': 'Außensensor', 'fehler': 'Fehler', 'speicher': 'Speicher',
             'betrieb': 'Betrieb', 'einstellungen': 'Einstellungen', 'relaistest': 'Relaistest',
             'handbetrieb': 'Handbetrieb', 'waage': 'Waage'}
# Bedienelemente auf den Einstellungsseiten, die die Suche zusätzlich zu den Feldern findet: (seite, sprung, text)
WERKZEUGE = (('betrieb', '', 'Regelung starten'), ('betrieb', '', 'Regelung stoppen'),
             ('betrieb', '', 'Reifetabelle starten'), ('licht', '', 'Licht und UV schalten'),
             ('kalibrierung', '#kalibrierung', 'Schrank kalibrieren'),
             ('kalibrierung', '#max-feuchte', 'Maximale Feuchte messen'),
             ('kalibrierung', '#gelerntes', 'Gelerntes zurücksetzen'),
             ('sensoren', '#bluetooth', 'MiThermometer suchen, flashen und einstellen'),
             ('waagen', '#waagen-bedienen', 'Anzeige, Tara und Kalibrieren'),
             ('webcam', '#kameras', 'Webcam suchen'), ('display', '#display', 'Nextion-Display: Firmware übertragen'),
             ('sicherung', '#nas', 'Jetzt auf NAS sichern'),
             ('sicherung', '#entschluesseln', 'Verschlüsselte Sicherung entschlüsseln'),
             ('benachrichtigung', '#testnachricht', 'Testnachricht'), ('wlan', '#wlan', 'WLAN-Einrichtung'))

SEITEN = (('uebersicht', 'Übersicht'), ('diagramme', 'Diagramme'), ('reifetabellen', 'Reifetabellen'),
          ('einstellungen', 'Einstellungen'), ('system', 'System'))


def _version():
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'VERSION')) as f:
            return f.read().strip()
    except OSError:
        return 'Entwicklung'


VERSION = _version()
PROTOKOLL_DIENSTE = (('piager-regelung', 'Regelung'), ('piager-web', 'Weboberfläche'), ('piager-mi', 'MiThermometer'),
                     ('piager-update', 'Update'))
PROTOKOLL_DIENSTE = dict(PROTOKOLL_DIENSTE)
PROTOKOLL_QUELLEN = dict([('meldungen', 'Meldungen'), ('relais', 'Relais (Schaltvorgänge)')] + list(PROTOKOLL_DIENSTE.items()))
PROTOKOLL_SPANNEN = (('1h', 'Letzte Stunde', 3600), ('24h', 'Letzte 24 Stunden', 86400),
                     ('7t', 'Letzte 7 Tage', 7 * 86400), ('30t', 'Letzte 30 Tage', 30 * 86400),
                     ('alles', 'Alles', None), ('eigen', 'Eigener Zeitraum', None))
PROTOKOLL_ZEILEN_MAX = 2000
DB_ZEILEN_SEITE = 50


def store_var():
    return os.environ.get('PIAGER_VAR', '/var/lib/pi-ager')


def journal(dienst, zeilen, von=None, bis=None):
    """letzte Zeilen aus dem systemd-Journal (Weboberflaeche ist dafuer in der Gruppe systemd-journal),
    optional nur im Zeitraum [von, bis] (Unix-Sekunden)"""
    if not shutil.which('journalctl'):
        return _logdatei(dienst, zeilen, von, bis)
    befehl = ['journalctl', '-u', dienst, '-n', str(zeilen), '--no-pager', '-o', 'short-iso']
    if von is not None:
        befehl += ['--since', f'@{int(von)}']
    if bis is not None:
        befehl += ['--until', f'@{int(bis)}']
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=15)
        return (r.stdout or r.stderr or 'leer').strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return f'Protokoll nicht lesbar: {e}'


def _logdatei(dienst, zeilen, von, bis):
    """ohne systemd (Emulator, Container): Logdatei <var>/<dienst>.log, die der Dienst dann selbst schreibt"""
    p = os.path.join(store_var(), dienst + '.log')
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            alle = f.read().splitlines()
    except OSError:
        return 'Auf diesem Gerät gibt es kein Systemprotokoll (journalctl) für diesen Dienst.'
    if von is not None or bis is not None:
        aus = []
        for z in alle:
            try:
                t = time.mktime(time.strptime(z[:19], '%Y-%m-%d %H:%M:%S'))
            except ValueError:
                if aus:
                    aus.append(z)              # Folgezeile (Traceback) zur vorigen Meldung
                continue
            if (von is None or t >= von) and (bis is None or t <= bis):
                aus.append(z)
        alle = aus
    return '\n'.join(alle[-zeilen:]) or 'leer'


def taupunkt(t, rh):
    """Taupunkt in °C (Magnus), None ohne Messwert"""
    if t is None or not rh:
        return None
    g = math.log(rh / 100.0) + 17.62 * t / (243.12 + t)
    return 243.12 * g / (17.62 - g)


def abs_feuchte(t, rh):
    """absolute Feuchte in g/m³ (Magnus), None ohne Messwert"""
    if t is None or rh is None:
        return None
    return 216.7 * (rh / 100.0 * 6.1078 * math.exp(17.62 * t / (243.12 + t))) / (273.15 + t)


def schaltprotokoll_text(eintraege):
    """Schaltvorgaenge als Text im Aufbau der logfile.txt des Original-Pi-Agers:
    je Relaiswechsel ein Block mit Soll/Ist, Taupunkt, aussen und allen Relais, geaenderte mit *"""
    def z(x, n=1, e=''):
        return '–' if x is None else f'{x:.{n}f}'.replace('.', ',') + e
    breite = max(len(n) for _, n in GERAETE)
    bloecke = []
    for e in eintraege:
        zeilen = ['****************', time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['zeit'])),
                  f"Temperatur Soll {z(e['soll_t'], 1, ' °C')}, Ist {z(e['t'], 1, ' °C')}",
                  f"Feuchte    Soll {z(e['soll_rh'], 0, ' %')}, Ist {z(e['rh'], 0, ' %')}",
                  f"Taupunkt {z(taupunkt(e['t'], e['rh']), 1, ' °C')}, absolute Feuchte "
                  f"{z(abs_feuchte(e['t'], e['rh']), 1, ' g/m³')}", '--',
                  f"Außen {z(e['t_aussen'], 1, ' °C')}, {z(e['rh_aussen'], 0, ' %')}", '--', 'Relaiszustände:']
        for g, name in GERAETE:
            zeilen.append(f"  {name:<{breite}}  {'ein' if e['relais'].get(g) else 'aus'}"
                          f"{'  *' if g in e['geaendert'] else ''}")
        bloecke.append('\n'.join(zeilen))
    return '\n'.join(bloecke) + ('\n' if bloecke else 'Keine Schaltvorgänge in diesem Zeitraum.\n')


def protokoll_zeitraum(args, jetzt):
    """(von, bis, spanne, von_text, bis_text) aus den Formularfeldern, Zeiten in Unix-Sekunden.
    Eigener Zeitraum kommt als datetime-local (JJJJ-MM-TTThh:mm); leere Felder = offen."""
    spanne = args.get('spanne', '24h')
    sekunden = {k: s for k, _, s in PROTOKOLL_SPANNEN}
    if spanne not in sekunden:
        spanne = '24h'
    fmt = '%Y-%m-%dT%H:%M'
    if spanne != 'eigen':
        von = jetzt - sekunden[spanne] if sekunden[spanne] else None
        von_t = time.strftime(fmt, time.localtime(von if von is not None else jetzt - 86400))
        return von, None, spanne, von_t, time.strftime(fmt, time.localtime(jetzt))
    werte = {}
    for feld in ('von', 'bis'):
        t = args.get(feld, '').strip()
        try:
            werte[feld] = time.mktime(time.strptime(t[:16], fmt)) if t else None
        except ValueError:
            raise ValueError(f'Zeitangabe „{t}“ nicht lesbar.')
    von, bis = werte['von'], werte['bis']
    if bis is not None:
        bis += 59                                   # ganze Minute einschliessen
    if von is not None and bis is not None and von > bis:
        raise ValueError('„Von“ liegt nach „Bis“.')
    return von, bis, spanne, args.get('von', ''), args.get('bis', '')


def systeminfo():
    """wie im Original (Admin: Systemdetails) - Modell, Temperatur, Laufzeit, Speicher"""
    info = {}
    try:
        with open('/proc/device-tree/model') as f:
            info['modell'] = f.read().strip('\x00 \n')
    except OSError:
        info['modell'] = None
    try:
        with open('/sys/class/thermal/thermal_zone0/temp') as f:
            info['cpu_temp'] = round(int(f.read()) / 1000, 1)
    except (OSError, ValueError):
        info['cpu_temp'] = None
    try:
        with open('/proc/uptime') as f:
            s = float(f.read().split()[0])
        info['laufzeit'] = f'{int(s // 86400)} d {int(s % 86400 // 3600)} h'
    except (OSError, ValueError):
        info['laufzeit'] = None
    try:
        du = shutil.disk_usage(store_var() if os.path.isdir(store_var()) else '/')
        info['speicher'] = f'{du.free / 1e9:.1f} GB frei von {du.total / 1e9:.1f} GB'
    except OSError:
        info['speicher'] = None
    return info


def erzeugen():
    app = Flask(__name__)
    app.secret_key = auth.schluessel()
    # auch fuer importierte Makros (die den Template-Kontext nicht sehen)
    app.jinja_env.globals.update(EREIGNISSE=benachrichtigung.EREIGNISSE, SUMMER=benachrichtigung.SUMMER,
                                 KANAL_NAMEN=benachrichtigung.KANAL_NAMEN, KANAL_NAME=benachrichtigung.KANAL_NAME,
                                 OHNE_ZUSTAND=benachrichtigung.OHNE_ZUSTAND,
                                 wenn_ok=schema.bedingung_erfuellt, NAVIGATION=schema.NAVIGATION,
                                 GRUPPE=schema.SEITEN)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      PERMANENT_SESSION_LIFETIME=30 * 86400, MAX_CONTENT_LENGTH=32 * 1024 * 1024)

    if os.environ.get('PIAGER_PORT') and os.environ.get('PIAGER_HARDWARE') != 'sim':     # nur im echten Dienst
        webcam.auftraege_starten(os.path.join(store_var(), 'webcam.jpg'))   # neues Bild per MQTT
    systemlast.sammler()          # Messfaden fuer System → Gerät → Systemlast (misst alle 30 s)

    # ------------------------------------------------------------ Hilfen
    def angemeldet():
        return session.get('an') and session.get('v') == auth.sitzungs_version()

    def lesbar():
        return angemeldet() or store.laden()['system']['oeffentlich_lesen']

    def login_noetig(f):
        @functools.wraps(f)
        def w(*a, **k):
            if not auth.eingerichtet():
                return redirect(url_for('einrichten'))
            if not angemeldet():
                if request.method == 'GET':
                    return redirect(url_for('anmelden', weiter=request.full_path))
                abort(401)
            if request.method == 'POST':
                token = request.headers.get('X-CSRF') or request.form.get('csrf')
                if not auth.gleich(token, session.get('csrf')):
                    abort(403)
            return f(*a, **k)
        return w

    def lesen_noetig(f):
        @functools.wraps(f)
        def w(*a, **k):
            if not auth.eingerichtet():
                return redirect(url_for('einrichten'))
            if not lesbar():
                if request.path.startswith('/api/'):
                    abort(401)
                return redirect(url_for('anmelden', weiter=request.full_path))
            return f(*a, **k)
        return w

    @app.context_processor
    def global_werte():
        if 'csrf' not in session:
            session['csrf'] = secrets.token_hex(16)
        return {'angemeldet': angemeldet(), 'csrf': session['csrf'], 'SEITEN': SEITEN, 'GERAETE': GERAETE,
                'MELDUNGEN': MELDUNGEN, 'GRUPPEN': schema.GRUPPEN, 'MODI': dict(schema.MODI), 'VERSION': VERSION, 'VERSION_ANZEIGE': online.anzeige(VERSION),
                'LAYOUT': layout_waehlen(), 'LAYOUTS': schema.feld('system', 'layout').auswahl,
                'SPRACHE': sprache_waehlen(), 'SPRACHEN': sprache.SPRACHEN}

    def sprache_waehlen():
        """Sprache: Wahl auf diesem Geraet (Cookie) vor der Einstellung, 'auto' nach dem Browser"""
        if 'sprache' not in g:
            try:
                einst = store.laden()['system'].get('sprache', 'auto')
            except Exception:
                einst = 'auto'
            g.sprache = sprache.waehlen(request.cookies.get('sprache', ''), einst, request.accept_languages)
        return g.sprache

    def layout_waehlen():
        """Layout: Wahl auf diesem Geraet (Cookie) vor der Einstellung fuer alle"""
        erlaubt = [w for w, _ in schema.feld('system', 'layout').auswahl]
        eigen = request.cookies.get('layout', '')
        if eigen in erlaubt:
            return eigen
        try:
            return store.laden()['system'].get('layout', 'auto')
        except Exception:                 # Anmeldeseite/Einrichtung ohne gueltige Einstellungen
            return 'auto'

    @app.template_filter('zeit')
    def zeit_filter(sekunden):
        return time.strftime('%d.%m. %H:%M', time.localtime(sekunden))

    @app.template_filter('zeit_lang')
    def zeit_lang_filter(sekunden):
        return time.strftime('%d.%m.%Y %H:%M:%S', time.localtime(sekunden))

    def _zahl(x, stellen):
        return f'{x:.{stellen}f}'.replace('.', ',')

    app.add_template_filter(lambda x: _zahl(x, 1), 'zahl1')
    app.add_template_filter(lambda x: _zahl(x, 2), 'zahl2')
    app.add_template_filter(lambda x, n=1: '–' if x is None else _zahl(x, n), 'zahl')

    @app.template_filter('mittel')
    def mittel_filter(werte, stellen=2, einheit='', vorzeichen=''):
        """Mittelwert einer Messreihe fuer Tabellen, '–' wenn leer"""
        if not werte:
            return '–'
        m = sum(werte) / len(werte)
        if vorzeichen == 'auto':
            vorzeichen, m = ('+' if m > 0 else '−' if m < 0 else ''), abs(m)
        return vorzeichen + _zahl(m, stellen) + einheit

    @app.template_filter('startwerte')
    def startwerte_filter(sw):
        """uebernommene Startwerte der Kalibrierung lesbar, je Abstand aussen-soll (Stufe der Regelung)"""
        namen = {'kuehlen_aus': 'Kompressor aus', 'kuehlen_ein': 'Kompressor ein',
                 'heizen_aus': 'Heizung aus', 'heizen_ein': 'Heizung ein'}

        def zahl(st):
            try:
                return float(st)
            except ValueError:
                return -999.0

        teile = []
        for st in sorted((sw or {}).get('temperatur', {}), key=zahl, reverse=True):
            werte = sw['temperatur'][st]
            if st == 'ohne':
                kopf = 'ohne Außenfühler'
            else:
                d = int(zahl(st))
                kopf = 'außen wie innen' if d == 0 else f'außen {abs(d)} K {"wärmer" if d > 0 else "kälter"}'
            teile.append(kopf + ': ' + ', '.join(f'{namen.get(k, k)} {_zahl(v, 2)} °C' for k, v in sorted(werte.items())))
        text = '; '.join(teile)
        f = (sw or {}).get('feuchte', {})
        if f:
            fs = sorted(f.items(), key=lambda kv: zahl(kv[0].split('@')[-1]), reverse=True)
            text += (' · ' if text else '') + 'Befeuchter: ' + ', '.join(
                f'um {k.split("@")[-1]} °C {_zahl(v, 1)} %' for k, v in fs)
        return text

    JSON_TEXTFELDER = {'text', 'grund', 'phase_name', 'fehler', 'meldung', 'hinweis', 'status_text', 'titel_text'}

    def _json_texte(x, sp):
        if isinstance(x, dict):
            return {k: (sprache.zahl(sprache.text(v, sp), sp) if k in JSON_TEXTFELDER and isinstance(v, str)
                        else _json_texte(v, sp)) for k, v in x.items()}
        if isinstance(x, list):
            return [_json_texte(v, sp) for v in x]
        return x

    @app.after_request
    def uebersetzen(antwort):
        """Englisch: fertige Seiten und Textfelder in JSON-Antworten uebersetzen (siehe sprache.py)"""
        try:
            sp = sprache_waehlen()
        except Exception:
            return antwort
        if sp == 'de' or antwort.direct_passthrough or antwort.status_code in (301, 302, 303, 304):
            return antwort
        if antwort.mimetype == 'text/html':
            antwort.set_data(sprache.seite(antwort.get_data(as_text=True), sp))
        elif antwort.mimetype == 'application/json':
            try:
                antwort.set_data(json.dumps(_json_texte(json.loads(antwort.get_data(as_text=True)), sp),
                                            ensure_ascii=False))
            except ValueError:
                pass
        return antwort

    @app.route('/sprache.js')
    def sprache_js():
        sp = sprache_waehlen()
        inhalt = (f'window.SPRACHE = {json.dumps(sp)};\n'
                  f'window.TEXTE = {json.dumps(sprache.js_texte(sp), ensure_ascii=False)};\n')
        antwort = app.response_class(inhalt, mimetype='application/javascript')
        antwort.headers['Cache-Control'] = 'no-cache'
        antwort.headers['Vary'] = 'Cookie, Accept-Language'
        return antwort

    @app.after_request
    def sicherheit(antwort):
        antwort.headers['X-Frame-Options'] = 'DENY'
        antwort.headers['X-Content-Type-Options'] = 'nosniff'
        antwort.headers['Referrer-Policy'] = 'same-origin'
        antwort.headers['Content-Security-Policy'] = ("default-src 'self'; img-src 'self' data:; "
                                                      "style-src 'self'; script-src 'self'")
        return antwort

    # ------------------------------------------------------------ Anmeldung
    @app.route('/einrichten', methods=['GET', 'POST'])
    def einrichten():
        if auth.eingerichtet():
            return redirect(url_for('uebersicht'))
        if not auth.heimnetz(request.remote_addr):
            abort(403)
        fehler = ''
        if request.method == 'POST':
            p1, p2 = request.form.get('passwort', ''), request.form.get('passwort2', '')
            try:
                if p1 != p2:
                    raise ValueError('Die Passwörter stimmen nicht überein.')
                auth.passwort_setzen(p1)
                session.clear()
                session.update(an=True, v=auth.sitzungs_version(), csrf=secrets.token_hex(16))
                session.permanent = True
                return redirect(url_for('uebersicht'))
            except ValueError as e:
                fehler = str(e)
        return render_template('einrichten.html', fehler=fehler)

    @app.route('/anmelden', methods=['GET', 'POST'])
    def anmelden():
        if not auth.eingerichtet():
            return redirect(url_for('einrichten'))
        fehler = ''
        weiter = request.values.get('weiter', '/')
        if not weiter.startswith('/') or weiter.startswith('//'):
            weiter = '/'
        if request.method == 'POST':
            ok, fehler = auth.pruefen(request.form.get('passwort', ''), request.remote_addr)
            if ok:
                session.clear()
                session.update(an=True, v=auth.sitzungs_version(), csrf=secrets.token_hex(16))
                session.permanent = True
                return redirect(weiter)
        return render_template('anmelden.html', fehler=fehler, weiter=weiter)

    @app.route('/abmelden', methods=['POST'])
    def abmelden():
        session.clear()
        return redirect(url_for('uebersicht'))

    @app.route('/favicon.ico')
    def favicon():
        # Browser fragen /favicon.ico ohne Anmeldung ab; Logo des Pi-Ager
        return send_from_directory(os.path.join(app.static_folder, 'icon'), 'favicon.ico',
                                   mimetype='image/vnd.microsoft.icon', max_age=7 * 86400)

    # ------------------------------------------------------------ Anzeige
    @app.route('/')
    @lesen_noetig
    def uebersicht():
        e = store.laden()
        from ..core.sensoren import TYPEN
        namen = dict(TYPEN)
        return render_template('uebersicht.html', seite='uebersicht', e=e, tabellen=store.tabellen(),
                               sensor_innen=namen.get(e['sensoren']['innen'], e['sensoren']['innen']),
                               sensor_aussen=(namen.get(e['sensoren']['aussen'], e['sensoren']['aussen'])
                                              if e['sensoren']['aussen'] != 'aus' else None),
                               webcam_zeit=webcam.bild_zeit(os.path.join(store_var(), 'webcam.jpg')))

    @app.route('/ueber')
    @lesen_noetig
    def ueber():
        return render_template('ueber.html', seite='ueber', version=VERSION, anzeige=online.anzeige)

    @app.route('/ueber/versionen')
    @lesen_noetig
    def versionsgeschichte():
        sp = sprache_waehlen()
        return render_template('versionen.html', seite='ueber', version=VERSION, anzeige=online.anzeige,
                               inhalt=changelog.html(changelog.lesen(sp)))

    @app.route('/handy')
    def handy():                                         # fruehere eigene Handyseite: alte Lesezeichen
        return redirect(url_for('uebersicht'))

    @app.route('/diagramme')
    @lesen_noetig
    def diagramme():
        e = store.laden()
        return render_template('diagramme.html', seite='diagramme',
                               fuehler_an=any(0 < int(e['fuehler'][f'fleisch{i}']) < 18 for i in range(1, 5)),
                               waagen_an=e['waagen']['waage1_aktiv'] or e['waagen']['waage2_aktiv'])

    @app.route('/api/zustand')
    @lesen_noetig
    def api_zustand():
        z = austausch.zustand_lesen() or {}
        z['alter'] = round(time.time() - z['zeit'], 1) if z.get('zeit') and not z.get('simulation') else 0
        return jsonify(z)

    def _zeitfenster():
        """Zeitraum der Diagramme: ?stunden=… (0,25 h bis 400 Tage), optional ?bis=<Unixzeit> (Standard: jetzt)"""
        stunden = min(24 * 400, max(0.25, request.args.get('stunden', 24, type=float)))
        jetzt = (austausch.zustand_lesen() or {}).get('zeit') or time.time()
        bis = request.args.get('bis', type=float)
        bis = jetzt if not bis or bis > jetzt else max(bis, jetzt - 24 * 3600 * 800)
        return stunden, bis

    @app.route('/api/verlauf')
    @lesen_noetig
    def api_verlauf():
        stunden, bis = _zeitfenster()
        try:
            v = verlauf.Verlauf()
            daten = v.lesen(bis - stunden * 3600, bis, punkte=800)
            schaltungen = v.schaltungen(bis - stunden * 3600, bis)
        except Exception:          # Verlauf noch nicht angelegt
            daten, schaltungen = [], []
        return jsonify({'bis': bis, 'von': bis - stunden * 3600, 'stunden': stunden, 'daten': daten,
                        'schaltungen': schaltungen,
                        'geraete': [g for g, _ in GERAETE]})

    @app.route('/diagramme/csv')
    @lesen_noetig
    def verlauf_csv():
        stunden, bis = _zeitfenster()
        try:
            daten = verlauf.Verlauf().lesen(bis - stunden * 3600, bis, punkte=10 ** 9)
        except Exception:
            daten = []
        puffer = io.StringIO()
        w = csv.writer(puffer, delimiter=';')
        w.writerow(['Zeit', 'Temperatur °C', 'Feuchte %', 'Temperatur außen °C', 'Feuchte außen %', 'Soll °C',
                    'Soll %'] + [t for _, t in GERAETE] + [f'Fühler {i} °C' for i in range(1, 5)] +
                   ['Waage 1 g', 'Waage 2 g'])
        zahl = lambda x: '' if x is None else f'{x:.2f}'.replace('.', ',')
        for d in daten:
            m = d.get('relais') or 0
            w.writerow([time.strftime('%d.%m.%Y %H:%M:%S', time.localtime(d['zeit']))] +
                       [zahl(d.get(k)) for k in ('t', 'rh', 't_aussen', 'rh_aussen', 'soll_t', 'soll_rh')] +
                       [1 if m >> i & 1 else 0 for i in range(len(GERAETE))] +
                       [zahl(d.get(k)) for k in ('fleisch1', 'fleisch2', 'fleisch3', 'fleisch4', 'waage1', 'waage2')])
        return send_file(io.BytesIO(('\ufeff' + puffer.getvalue()).encode('utf-8')), mimetype='text/csv',
                         as_attachment=True, download_name=time.strftime('pi-ager-verlauf-%Y-%m-%d.csv'))

    # ------------------------------------------------------------ Aktionen
    @app.route('/aktion/<name>', methods=['POST'])
    @login_noetig
    def aktion(name):
        werte = request.get_json(silent=True) or {k: v for k, v in request.form.items() if k != 'csrf'}
        if name == 'sollwerte':
            try:
                store.aendern({'betrieb': {k: werte[k] for k in ('soll_temperatur', 'soll_feuchte', 'modus')
                                           if k in werte}})
            except store.Fehler as e:
                return jsonify({'ok': False, 'fehler': e.felder}), 400
            return jsonify({'ok': True})
        if name not in austausch.BEFEHLE:
            abort(404)
        try:
            austausch.befehl_senden(name, **werte)
        except (ValueError, TypeError):
            abort(400)
        if request.is_json:
            return jsonify({'ok': True})
        flash('Befehl gesendet.')
        return redirect(request.referrer or url_for('uebersicht'))

    # ------------------------------------------------------------ Einstellungen
    @app.route('/einstellungen')
    @login_noetig
    def einstellungen_start():
        """Startseite: Kacheln je Bereich und Suche über alle Felder"""
        e = store.laden()
        an = {'waagen': e['waagen'].get('waage1_aktiv') or e['waagen'].get('waage2_aktiv'),
              'mqtt': e['anbindung'].get('mqtt_aktiv'), 'webcam': e['anbindung'].get('webcam_aktiv'),
              'display': e['anbindung'].get('display_aktiv'), 'sicherung': e['sicherung'].get('nfs_aktiv')}
        return render_template('einstellungen_start.html', seite='einstellungen', an=an, WERKZEUGE=WERKZEUGE)

    @app.route('/einstellungen/<gruppe>', methods=['GET', 'POST'])
    @login_noetig
    def einstellungen(gruppe):
        if gruppe == 'anbindung':       # bis 1.7: MQTT, Webcam und Display auf einer Seite
            return redirect(url_for('einstellungen', gruppe='mqtt'))
        g = schema.SEITEN.get(gruppe)
        if g is None:
            abort(404)
        daten = g.daten or g.name       # Gruppe in settings.json
        fehler, eingabe = {}, None
        if request.method == 'POST':
            eingabe = {}
            for f in g.felder:
                if f.typ == 'bool':
                    eingabe[f.name] = f.name in request.form
                elif f.typ == 'kennlinie':
                    zeilen = []
                    for i in range(12):
                        z = {sp[0]: request.form.get(f'{f.name}__{i}__{sp[0]}', '').strip() for sp in f.spalten}
                        if all(v == '' for v in z.values()):
                            continue
                        zeilen.append(z)
                    eingabe[f.name] = zeilen
                elif f.typ == 'secret':
                    if request.form.get(f'{f.name}__loeschen'):
                        eingabe[f.name] = ''
                    elif request.form.get(f.name, '').strip():
                        eingabe[f.name] = request.form[f.name].strip()
                    # leer = gespeicherten Wert behalten (wird nie an den Browser geschickt)
                elif f.typ == 'ereignisse':
                    eingabe[f.name] = {art: {**{k: bool(request.form.get(f'{f.name}__{art}__{k}'))
                                               for k in benachrichtigung.KANAL_LISTE},
                                            'summer': request.form.get(f'{f.name}__{art}__summer', '')}
                                       for art, _, _ in benachrichtigung.EREIGNISSE}
                elif f.name in request.form:
                    eingabe[f.name] = request.form[f.name]
            try:
                vorher = store.laden()[daten]
                store.aendern({daten: eingabe})
                flash('Gespeichert. Der Regeldienst übernimmt die Werte sofort.')
                if g.name == 'wlan' and eingabe.get('land') and eingabe['land'] != vorher.get('land') \
                        and os.environ.get('PIAGER_HARDWARE') != 'sim':
                    try:
                        _wlan_auftrag('land', land=eingabe['land'])
                    except ValueError as e:
                        flash(f'Ländercode nicht gesetzt: {e}')
                return redirect(request.full_path.rstrip('?'))
            except store.Fehler as e:
                fehler = {k.split('.', 1)[1]: v for k, v in e.felder.items()}
        werte = store.laden()[daten]
        if eingabe:
            werte = dict(werte, **{k: v for k, v in eingabe.items() if schema.feld(daten, k).typ != 'secret'})
        alle = request.args.get('alle') == '1' or request.cookies.get('experte') == '1'
        return render_template('einstellungen.html', seite='einstellungen', g=g, werte=werte, fehler=fehler,
                               alle=alle, felder={f.name: f for f in g.felder}, zustand=austausch.zustand_lesen() or {}, tabellen=store.tabellen(),
                               **_werkzeug_kontext(g.name))

    def _wlan_auftrag(unter, **werte):
        from ..werkzeuge import wlan
        auftrag_ablegen('wlan', unter=unter, **werte)
        alt = wlan.ergebnis_lesen(_update_dir())
        wlan.ergebnis_schreiben(_update_dir(), **dict(alt, unter=unter, laeuft=True, ok=None,
                                                      text={'suchen': 'Suche Netze …', 'verbinden': 'Verbinde …',
                                                            'vergessen': 'Lösche …', 'land': 'Setze Ländercode …'}[unter]))

    @app.route('/wlan/<unter>', methods=['POST'])
    @login_noetig
    def wlan_auftrag(unter):
        from ..werkzeuge import wlan
        if unter not in ('suchen', 'verbinden', 'vergessen'):
            abort(404)
        w = request.get_json(silent=True) or {}
        werte = {k: str(w.get(k, ''))[:200] for k in ('ssid', 'kennwort', 'name') if w.get(k)}
        werte.update(sae=bool(w.get('sae')), versteckt=bool(w.get('versteckt')))
        if os.environ.get('PIAGER_HARDWARE') == 'sim':
            text = {'suchen': f'{len(wlan.SIM_NETZE)} Netze gefunden.', 'verbinden': f'Simulation: verbunden mit „{werte.get("ssid", "")}“.',
                    'vergessen': f'Simulation: „{werte.get("name", "")}“ vergessen.'}[unter]
            return jsonify({'ok': True, 'ergebnis': {'laeuft': False, 'ok': True, 'text': text, 'netze': wlan.SIM_NETZE,
                                                      'zustand': wlan.simulation(), 'zeit': time.time()}})
        try:
            _wlan_auftrag(unter, **werte)
        except ValueError as e:
            return jsonify({'ok': False, 'fehler': str(e)}), 400
        return jsonify({'ok': True})

    @app.route('/api/systemlast')
    @login_noetig
    def systemlast_api():
        """CPU, Arbeitsspeicher und Last im Verlauf (System → Gerät)"""
        s = systemlast.sammler()
        if s is None:
            return jsonify({'daten': [], 'aktuell': None})
        try:
            stunden = min(24.0, max(0.25, float(request.args.get('stunden', 6))))
        except ValueError:
            stunden = 6
        return jsonify(s.daten(stunden))

    @app.route('/api/prozesse')
    @login_noetig
    def prozesse_api():
        """Prozesse mit der meisten CPU-Last seit der letzten Abfrage"""
        s = systemlast.sammler()
        if s is None:
            return jsonify({'prozesse': []})
        return jsonify(s.top(min(30, max(1, request.args.get('anzahl', 10, type=int)))))

    @app.route('/api/wlan')
    @login_noetig
    def wlan_api():
        from ..werkzeuge import wlan
        if os.environ.get('PIAGER_HARDWARE') == 'sim':
            return jsonify({'zustand': wlan.simulation(), 'netze': [], 'laeuft': False})
        e = wlan.ergebnis_lesen(_update_dir()) if os.path.isdir(_update_dir()) else {}
        if not e.get('laeuft') and wlan.vorhanden():
            try:
                e['zustand'] = wlan.zustand()          # lesen geht ohne root
            except wlan.Fehler as f:
                e.setdefault('fehler_zustand', str(f))
        e['nmcli'] = wlan.vorhanden() or bool(e.get('zustand'))
        from ..werkzeuge import hotspot
        e['hotspot'] = hotspot.zustand_lesen()
        e['bereit'] = os.path.isdir(_update_dir()) and os.access(_update_dir(), os.W_OK)
        return jsonify(e)

    def _werkzeug_kontext(gruppe):
        """was die Werkzeug-Teile (Bluetooth, Waagen, Display) auf den Einstellungsseiten brauchen"""
        if gruppe not in ('sensoren', 'waagen', 'webcam', 'display', 'sicherung', 'kalibrierung'):
            return {}
        e = store.laden()
        k = {'e': e}
        if gruppe == 'sicherung':
            k.update(nfs=online.nfs_status_lesen(), verschl=_verschluesselung_zustand(), update_bereit=_update_bereit())
        if gruppe == 'sensoren':
            k['bluetooth'] = mithermometer.liste_lesen()
        if gruppe == 'kalibrierung':
            k.update(kal_temps=_kal_temperaturen(e), kal_datei=schrankkalibrierung.laden())
        if gruppe == 'display':
            from ..werkzeuge import update as upd
            k.update(display_typen=upd.DISPLAY_TYPEN, update_status=update_status(),
                     update_bereit=_update_bereit(), display_fw=bool(upd.eingebaute_firmware(e['anbindung'].get('display_typ'))))
        return k

    @app.route('/benachrichtigung/test/<kanal>', methods=['POST'])
    @login_noetig
    def benachrichtigung_test(kanal):
        if kanal not in benachrichtigung.KANAELE:
            abort(404)
        fehler = benachrichtigung.test_senden(store.laden()['benachrichtigung'], kanal)
        name = benachrichtigung.KANAL_NAME[kanal]
        flash(f'{name}: Testnachricht gesendet.' if fehler is None else f'{name}: nicht gesendet – {fehler}')
        return redirect(url_for('einstellungen', gruppe='benachrichtigung'))

    # ------------------------------------------------------------ Reifetabellen
    @app.route('/reifetabellen')
    @login_noetig
    def reifetabellen():
        liste = []
        for n in store.tabellen():
            try:
                t = store.tabelle_laden(n)
                liste.append({'name': n, 'schritte': len(t['schritte']),
                              'stunden': sum(s['stunden'] for s in t['schritte']),
                              'beschreibung': t.get('beschreibung', '')})
            except (OSError, ValueError, store.Fehler):
                liste.append({'name': n, 'fehler': True})
        return render_template('reifetabellen.html', seite='reifetabellen', liste=liste,
                               zustand=austausch.zustand_lesen() or {})

    @app.route('/reifetabellen/neu', methods=['GET', 'POST'])
    @app.route('/reifetabellen/<name>', methods=['GET', 'POST'])
    @login_noetig
    def reifetabelle(name=None):
        fehler = ''
        if request.method == 'POST':
            neuer_name = request.form.get('name', '').strip()
            try:
                daten = json.loads(request.form.get('daten', '{}'))
                if not store.NAME_MUSTER.match(neuer_name):
                    raise ValueError('Name: 1–40 Zeichen, Buchstaben, Ziffern, Leerzeichen, _ . ( ) -')
                store.tabelle_speichern(neuer_name, daten)
                if name and name != neuer_name:
                    store.tabelle_loeschen(name)
                flash(f'Reifetabelle „{neuer_name}“ gespeichert.')
                return redirect(url_for('reifetabelle', name=neuer_name))
            except store.Fehler as e:
                fehler = '; '.join(f'{k}: {v}' for k, v in e.felder.items())
            except ValueError as e:
                fehler = str(e)
        tabelle = {'beschreibung': '', 'schritte': [{'modus': 4, 'soll_temperatur': 12, 'soll_feuchte': 80,
                                                     'stunden': 24}]}
        if name:
            try:
                tabelle = store.tabelle_laden(name)
            except (OSError, ValueError):
                abort(404)
        return render_template('reifetabelle.html', seite='reifetabellen', name=name or '', tabelle=tabelle,
                               fehler=fehler)

    @app.route('/reifetabellen/<name>/loeschen', methods=['POST'])
    @login_noetig
    def reifetabelle_loeschen(name):
        store.tabelle_loeschen(name)
        flash(f'Reifetabelle „{name}“ gelöscht.')
        return redirect(url_for('reifetabellen'))

    # ------------------------------------------------------------ System
    def _kal_temperaturen(e):
        """Temperaturen, die eine neue Kalibrierung anfahren würde (Zusammenfassung über dem Startknopf)"""
        kp = e['kalibrierung']
        try:
            return schrankkalibrierung.stufen_lesen(
                schrankkalibrierung.stufen_aus_kennlinie(e['temperatur']['kennlinie'])
                if kp.get('temperaturen', 'kennlinie') == 'kennlinie' else kp.get('stufen', ''))
        except ValueError:
            return []

    def _update_bereit():
        return os.path.isdir(_update_dir()) and os.access(_update_dir(), os.W_OK)

    @app.route('/system')
    @login_noetig
    def system():
        return render_template('system.html', seite='system', unterseite='geraet', version=VERSION,
                               info=systeminfo(), update_bereit=_update_bereit(), anzeige=online.anzeige,
                               online=session.get('online_suche'))

    @app.route('/system/last')
    @login_noetig
    def system_last():
        return render_template('system_last.html', seite='system', unterseite='last')

    @app.route('/system/wartung')
    @login_noetig
    def system_wartung():
        return render_template('system_wartung.html', seite='system', unterseite='wartung',
                               zustand=austausch.zustand_lesen() or {})

    @app.route('/system/updates')
    @login_noetig
    def system_update():
        from ..werkzeuge import update as upd
        e = store.laden()
        return render_template('system_update.html', seite='system', unterseite='update', version=VERSION,
                               info=systeminfo(), update=upd.liste(), update_status=update_status(),
                               update_bereit=_update_bereit(), update_seite=e['system'].get('update_seite', ''),
                               e=e, online=session.get('online_suche'), anzeige=online.anzeige,
                               notiz_html=changelog.html)

    @app.route('/system/zugang')
    @login_noetig
    def system_zugang():
        return render_template('system_zugang.html', seite='system', unterseite='zugang')

    def kalibrierung_daten():
        """laufende Kalibrierung aus dem Zustand, sonst das letzte Ergebnis (Datei mit vollem Protokoll)"""
        sk = (austausch.zustand_lesen() or {}).get('schrankkalibrierung') or {}
        if sk.get('aktiv'):
            return {'status': 'unterbrochen' if sk.get('pausiert') else 'läuft', 'grund': sk.get('pause_grund', ''),
                    'start': sk.get('start'), 'ausloeser': sk.get('ausloeser', ''), 'hysterese': sk.get('hysterese'),
                    'stufen': sk.get('fertige', []), 'protokoll': sk.get('protokoll', [])}
        return schrankkalibrierung.laden() or sk.get('ergebnis')

    @app.route('/system/kalibrierung/bericht.<art>')
    @login_noetig
    def kalibrierung_bericht(art):
        daten = kalibrierung_daten()
        if not daten or art not in ('txt', 'csv'):
            abort(404)
        stempel = time.strftime('%Y-%m-%d', time.localtime(daten.get('start') or time.time()))
        if art == 'csv':
            inhalt, typ = '\ufeff' + schrankkalibrierung.bericht_csv(daten), 'text/csv'
        else:
            inhalt, typ = schrankkalibrierung.bericht_text(daten, VERSION), 'text/plain'
        return send_file(io.BytesIO(inhalt.encode('utf-8')), mimetype=typ + '; charset=utf-8', as_attachment=True,
                         download_name=f'pi-ager-kalibrierung-{stempel}.{art}')

    # ---- Update, Datensicherung, Neustart: ausgefuehrt von root ueber piager-update.path
    def _update_dir():
        return os.path.join(store_var(), 'update')

    def update_status():
        try:
            with open(os.path.join(_update_dir(), 'status.json'), encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def auftrag_ablegen(aktion, **extra):
        d = _update_dir()
        if not (os.path.isdir(d) and os.access(d, os.W_OK)):
            raise ValueError('Der Update-Dienst ist nicht eingerichtet (piager-update.path, siehe INSTALLATION.md).')
        if os.path.exists(os.path.join(d, 'auftrag.json')):
            raise ValueError('Es läuft bereits ein Auftrag.')
        tmp = os.path.join(d, '.auftrag.tmp')
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:   # kann ein WLAN-Kennwort enthalten
            json.dump(dict(extra, aktion=aktion, zeit=time.time()), f)
        os.replace(tmp, os.path.join(d, 'auftrag.json'))

    @app.route('/system/update', methods=['POST'])
    @login_noetig
    def update_hochladen():
        datei = request.files.get('paket')
        try:
            if not datei or not datei.filename.endswith(('.tar.gz', '.tgz')):
                raise ValueError('Bitte das Paket pi-ager-….tar.gz auswählen.')
            d = os.path.join(_update_dir(), 'eingang')
            if not os.access(d, os.W_OK):
                raise ValueError('Der Update-Dienst ist nicht eingerichtet (piager-update.path, siehe INSTALLATION.md).')
            ziel = os.path.join(d, 'paket.tar.gz')
            datei.save(ziel + '.tmp')
            from ..werkzeuge import update as upd
            try:
                _, v = upd.pruefen(ziel + '.tmp')
            except upd.Fehler as e:
                os.remove(ziel + '.tmp')
                raise ValueError(str(e))
            os.replace(ziel + '.tmp', ziel)
            auftrag_ablegen('installieren')
            flash(f'Paket {v} angenommen. Vor dem Update werden alle Daten gesichert; der Fortschritt steht unten.')
        except ValueError as e:
            flash(str(e), 'fehler')
        return redirect(url_for('system_update'))

    @app.route('/system/update/suchen', methods=['POST'])
    @login_noetig
    def update_suchen():
        sy = store.laden()['system']
        try:
            info = online.suchen(sy.get('update_quelle') or 'reneklandt/pi-ager', sy.get('update_token') or None)
            neu = online.neuer(info['version'], VERSION)
            session['online_suche'] = {'version': info['version'], 'anzeige': info['anzeige'], 'neu': neu,
                                       'titel': info.get('titel'), 'datum': info.get('datum'),
                                       'notiz': (info.get('notiz') or '')[:1500], 'zeit': time.time()}
            flash(f"Neue Version {info['anzeige']} verfügbar." if neu else
                  f"Kein Update nötig: {online.anzeige(VERSION)} ist aktuell (neueste: {info['anzeige']}).")
        except online.Fehler as e:
            session.pop('online_suche', None)
            flash(str(e), 'fehler')
        return redirect(url_for('system_update'))

    @app.route('/system/update/online', methods=['POST'])
    @login_noetig
    def update_online():
        try:
            auftrag_ablegen('online')
            session.pop('online_suche', None)
            flash('Das Update wird heruntergeladen und geprüft. Vorher werden alle Daten gesichert; der Fortschritt '
                  'steht unten.')
        except ValueError as e:
            flash(str(e), 'fehler')
        return redirect(url_for('system_update'))

    @app.route('/system/display', methods=['POST'])
    @login_noetig
    def display_firmware():
        """wie im Original (Admin → Nextion Display Firmware): mitgelieferte Firmware zum eingestellten Typ
        programmieren oder eine eigene Datei hochladen (.tft, oder wie im Original .zip mit pi-ager.tft)"""
        from ..werkzeuge.update import DISPLAY_TYPEN, eingebaute_firmware
        typ = store.laden()['anbindung'].get('display_typ', 1)
        try:
            neu = request.form.get('typ', type=int)
            if neu is not None and neu != typ:
                if neu not in DISPLAY_TYPEN:
                    raise ValueError('Unbekannter Display-Typ.')
                store.aendern({'anbindung': {'display_typ': neu}})
                typ = neu
            if request.form.get('quelle') == 'eingebaut':
                if not eingebaute_firmware(typ):
                    raise ValueError('Für diesen Display-Typ ist keine Firmware mitgeliefert.')
                auftrag_ablegen('display', quelle='eingebaut', typ=typ)
            else:
                datei = request.files.get('firmware')
                name = (datei.filename or '').lower() if datei else ''
                if not name.endswith(('.tft', '.zip')):
                    raise ValueError('Bitte die Firmware-Datei (.tft oder .zip mit pi-ager.tft) auswählen.')
                d = os.path.join(_update_dir(), 'eingang')
                if not os.access(d, os.W_OK):
                    raise ValueError('Der Update-Dienst ist nicht eingerichtet.')
                ziel = os.path.join(d, 'display.tft')
                grenze = 32 * 1024 * 1024
                if name.endswith('.zip'):
                    try:
                        with zipfile.ZipFile(datei.stream) as z:
                            tft = [i for i in z.infolist() if i.filename.lower().endswith('.tft')]
                            tft = [i for i in tft if os.path.basename(i.filename).lower() == 'pi-ager.tft'] or tft
                            if len(tft) != 1:
                                raise ValueError('Im ZIP muss genau eine Datei pi-ager.tft liegen.')
                            if tft[0].file_size > grenze:
                                raise ValueError('Datei zu groß.')
                            with z.open(tft[0]) as q, open(ziel, 'wb') as f:
                                shutil.copyfileobj(q, f)
                    except zipfile.BadZipFile:
                        raise ValueError('Die ZIP-Datei ist beschädigt.')
                else:
                    datei.save(ziel)
                if os.path.getsize(ziel) > grenze:
                    os.remove(ziel)
                    raise ValueError('Datei zu groß.')
                auftrag_ablegen('display')
            flash('Firmware wird auf das Display übertragen (einige Minuten). Der Fortschritt steht unten beim Display.')
        except ValueError as e:
            flash(str(e), 'fehler')
        return redirect(_weiter(url_for('einstellungen', gruppe='display')))

    # ---- Waagen-Wizard (Original scale_wizzard.php / calibrate_scale.php)
    @app.route('/system/waage')
    @login_noetig
    def waagen_wizard():
        e = store.laden()['waagen']
        aktive = [nr for nr in (1, 2) if e.get(f'waage{nr}_aktiv')]
        nr = request.args.get('waage', type=int)
        waagen = ((austausch.zustand_lesen() or {}).get('zubehoer') or {}).get('waagen') or {}
        if nr not in aktive:      # laufende Kalibrierung zuerst, sonst die erste aktive Waage
            nr = next((n for n in aktive if (waagen.get(str(n)) or {}).get('kalibrierung') in (1, 2, 3)),
                      aktive[0] if aktive else None)
        w = waagen.get(str(nr)) or {} if nr else {}
        return render_template('waage.html', seite='einstellungen', aktive=aktive, nr=nr, w=w, e=e)

    # ---- Bluetooth-Geraete (MiThermometer suchen)
    @app.route('/api/bluetooth')
    @login_noetig
    def api_bluetooth():
        return jsonify(dict(mithermometer.liste_lesen() or {'geraete': []}, jetzt=time.time()))

    @app.route('/system/bluetooth/suchen', methods=['POST'])
    @login_noetig
    def bluetooth_suchen():
        mithermometer.suche_anfordern()
        if os.environ.get('PIAGER_HARDWARE') == 'sim':        # Emulator: zwei Beispielgeraete
            li = mithermometer.Liste()
            li.merken('A4:C1:38:02:8A:3B', 'ATC_028A3B', -71, {'temperatur': 3.4, 'feuchte': 71.2, 'akku_v': 2.95})
            li.merken('A4:C1:38:55:12:9F', 'LYWSD03MMC', -80)
            li.ablegen(sofort=True)
        if request.is_json:
            return jsonify({'ok': True, 'dauer': mithermometer.SUCHDAUER})
        flash(f'Suche läuft {mithermometer.SUCHDAUER} Sekunden.')
        return redirect(url_for('einstellungen', gruppe='sensoren') + '#bluetooth')

    @app.route('/system/bluetooth/uebernehmen', methods=['POST'])
    @login_noetig
    def bluetooth_uebernehmen():
        mac, name = request.form.get('mac', ''), request.form.get('name', '').strip()
        # ATC_xxxxxx wie im Original, sonst (eigener Name, BTHome) die MAC
        kennung = name if name.upper().startswith('ATC_') and mithermometer.adresse(name) else mithermometer.adresse(mac)
        if not kennung:
            flash('Ungültiges Gerät.', 'fehler')
            return redirect(_weiter(url_for('einstellungen', gruppe='sensoren') + '#bluetooth'))
        sen = store.laden()['sensoren']
        if request.form.get('ort') == 'innen':
            store.aendern({'sensoren': {'mithermometer_innen': kennung}})
            flash(f'„{kennung}“ als Sensor innen eingetragen. ' + (
                'Die Werte erscheinen nach spätestens einer Minute.' if sen.get('innen') == 'mithermometer' else
                'Zum Verwenden oben bei „Sensor im Schrank“ noch „Xiaomi MiThermometer (BLE)“ wählen und speichern.'))
            return redirect(_weiter(url_for('einstellungen', gruppe='sensoren') + '#bluetooth'))
        neu = {'mithermometer': kennung}
        if sen.get('aussen') != 'mithermometer':
            if sen.get('aussen') in (None, '', 'aus'):
                neu['aussen'] = 'mithermometer'
                flash(f'„{kennung}“ ist jetzt der Außensensor. Die Werte erscheinen nach spätestens einer Minute.')
            else:
                flash(f'„{kennung}“ eingetragen. Unter Einstellungen → Sensoren noch „Xiaomi MiThermometer (BLE)“ '
                      'als Außensensor wählen.')
        else:
            flash(f'„{kennung}“ eingetragen. Die Werte erscheinen nach spätestens einer Minute.')
        store.aendern({'sensoren': neu})
        return redirect(_weiter(url_for('einstellungen', gruppe='sensoren') + '#bluetooth'))

    def _weiter(standard):
        """Ruecksprung auf die Seite, von der das Formular kam (nur eigene Pfade)"""
        w = request.form.get('weiter', '')
        return w if w.startswith('/') and not w.startswith('//') and '\\' not in w else standard

    @app.route('/sensoren/mi/<aktion>', methods=['POST'])
    @login_noetig
    def mi_auftrag(aktion):
        from ..core import mi_flash
        werte = request.get_json(silent=True) or request.form
        try:
            mi_flash.auftrag_ablegen(aktion, werte.get('mac', ''))
        except ValueError as e:
            return jsonify({'ok': False, 'fehler': str(e)}), 400
        if os.environ.get('PIAGER_HARDWARE') == 'sim':
            mi_flash.simulieren(mi_flash.auftrag_holen())
        return jsonify({'ok': True})

    @app.route('/api/mi_status')
    @login_noetig
    def mi_status_api():
        from ..core import mi_flash
        return jsonify(mi_flash.status_lesen() or {})

    @app.route('/webcam.jpg')
    @lesen_noetig
    def webcam_bild():
        an = store.laden()['anbindung']
        if not an.get('webcam_aktiv'):
            abort(404)
        sprache_waehlen()
        e = store.laden()
        licht = lambda: webcam.licht_fuer_bild(e['licht'], an, austausch.zustand_lesen, austausch.befehl_senden)
        # aufnehmen (und Licht einschalten) nur angemeldet, sonst das letzte Bild (Wunsch 22.12.2026)
        return webcam.bild(an, os.path.join(store_var(), 'webcam.jpg'), licht=licht, neu=request.args.get('neu') == '1',
                           aufnehmen=bool(angemeldet()))

    @app.route('/api/kameras')
    @login_noetig
    def kameras_api():
        if os.environ.get('PIAGER_HARDWARE') == 'sim':
            return jsonify({'kameras': [{'art': 'usb', 'geraet': '/dev/video0', 'name': 'Simulation: USB-Kamera'},
                                        {'art': 'picam', 'geraet': '0', 'name': 'Simulation: imx708'}]})
        return jsonify({'kameras': webcam.kameras_suchen()})

    @app.route('/system/auftrag/<aktion>', methods=['POST'])
    @login_noetig
    def system_auftrag(aktion):
        if aktion not in ('zurueck', 'sichern', 'neustart', 'herunterfahren', 'nfs'):
            abort(404)
        try:
            auftrag_ablegen(aktion)
            flash({'zurueck': 'Die vorherige Version wird wiederhergestellt (vorher Datensicherung).',
                   'sichern': 'Datensicherung wird erstellt.',
                   'nfs': 'Datensicherung läuft (auf dem Pi und auf dem NAS). Das Ergebnis steht unten unter „Stand“.',
                   'neustart': 'Daten werden gesichert, dann startet der Pi neu. Die Seite ist etwa eine Minute weg.',
                   'herunterfahren': 'Daten werden gesichert, dann fährt der Pi herunter. Danach erst den Strom trennen.'}[aktion])
        except ValueError as e:
            flash(str(e), 'fehler')
        if aktion == 'nfs':
            return redirect(url_for('einstellungen', gruppe='sicherung') + '#nas')
        return redirect((url_for('system_update') if aktion in ('zurueck', 'sichern') else url_for('system')))

    @app.route('/system/update/status')
    @login_noetig
    def update_status_api():
        return jsonify({'status': update_status(), 'version': VERSION, 'laeuft':
                        os.path.exists(os.path.join(_update_dir(), 'auftrag.json'))})

    def _passwort_bestaetigt(sprung):
        """Downloads mit Zugangsdaten nur nach erneuter Eingabe des Web-Passworts; None = ok, sonst Weiterleitung"""
        ok, fehler = auth.pruefen(request.form.get('passwort', ''), request.remote_addr)
        if ok:
            return None
        flash(fehler, 'fehler')
        return redirect(url_for('system_update') + sprung)

    @app.route('/system/sicherung/laden', methods=['POST'])
    @login_noetig
    def sicherung_laden():
        """Sicherung vom Pi herunterladen: nur mit Passwort, verschluesselt mit diesem Passwort (wie die NAS-Sicherung),
        weil sie Zugangsdaten enthaelt"""
        from ..werkzeuge import verschluesselung
        name = request.form.get('name', '')
        pfad = os.path.join(store_var(), 'sicherungen', name)
        if not re.match(r'^[0-9A-Za-z._-]+\.tar\.gz$', name) or not os.path.isfile(pfad):
            flash('Sicherung nicht gefunden.', 'fehler')
            return redirect(url_for('system_update') + '#sicherungen-pi')
        weiter = _passwort_bestaetigt('#sicherungen-pi')
        if weiter:
            return weiter
        ziel = tempfile.TemporaryFile()
        try:
            k = verschluesselung.schluessel_aus_passwort(request.form['passwort'])
            with open(pfad, 'rb') as q:
                verschluesselung.verschluesseln(q, ziel, k)
        except (ImportError, OSError) as e:
            ziel.close()
            flash(f'Verschlüsseln nicht möglich: {e}', 'fehler')
            return redirect(url_for('system_update') + '#sicherungen-pi')
        ziel.seek(0)
        return send_file(ziel, mimetype='application/octet-stream', as_attachment=True,
                         download_name='pi-ager-sicherung_' + name + '.enc')

    @app.route('/system/sicherung/<name>/loeschen', methods=['POST'])
    @login_noetig
    def sicherung_loeschen(name):
        try:
            if not re.match(r'^[0-9A-Za-z._-]+\.tar\.gz$', name) or \
                    not os.path.isfile(os.path.join(store_var(), 'sicherungen', name)):
                raise ValueError('Sicherung nicht gefunden.')
            auftrag_ablegen('sicherung_loeschen', name=name)
            flash(f'Sicherung {name} wird gelöscht.')
        except ValueError as e:
            flash(str(e), 'fehler')
        return redirect(url_for('system_update') + '#sicherung')

    @app.route('/system/protokoll')
    @login_noetig
    def protokoll():
        quelle = request.args.get('quelle') or request.args.get('dienst') or 'meldungen'
        if quelle not in PROTOKOLL_QUELLEN:
            abort(404)
        meldungen_quelle, relais_quelle = quelle == 'meldungen', quelle == 'relais'
        # Meldungen und Verlauf tragen die Zeit des Regeldienstes (im Emulator Zeitraffer), das Journal die echte Uhrzeit
        jetzt = ((austausch.zustand_lesen() or {}).get('zeit') or time.time()) if meldungen_quelle or relais_quelle \
            else time.time()
        fehler = None
        try:
            von, bis, spanne, von_t, bis_t = protokoll_zeitraum(request.args, jetzt)
        except ValueError as e:
            fehler, von, bis, spanne, von_t, bis_t = str(e), jetzt - 86400, None, 'eigen', '', ''
        eintraege, text, gekuerzt = [], '', False
        if meldungen_quelle:
            alle = meldungslog.lesen(von, bis)
            gekuerzt = len(alle) > PROTOKOLL_ZEILEN_MAX
            eintraege = alle[-PROTOKOLL_ZEILEN_MAX:][::-1]            # neueste oben
            for e in eintraege:
                e['name'] = benachrichtigung.NAMEN.get(e.get('art'), e.get('art') or '')
        elif relais_quelle:
            try:
                schaltungen, gekuerzt = verlauf.Verlauf().schaltprotokoll(von, bis, PROTOKOLL_ZEILEN_MAX)
            except sqlite3.Error:
                schaltungen = []
            if request.args.get('laden'):
                text = schaltprotokoll_text(schaltungen)
            for e in schaltungen:
                e['taupunkt'], e['abs'] = taupunkt(e['t'], e['rh']), abs_feuchte(e['t'], e['rh'])
            eintraege = schaltungen[::-1]                              # neueste oben
        else:
            text = journal(quelle, PROTOKOLL_ZEILEN_MAX, von, bis)
        if request.args.get('laden'):
            if meldungen_quelle:
                text = '\n'.join(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['zeit']))}\t{e['name']}\t"
                                 f"{e.get('text', '')}" for e in reversed(eintraege))
            return send_file(io.BytesIO(text.encode()), mimetype='text/plain', as_attachment=True,
                             download_name=time.strftime(f'pi-ager-{quelle}-%Y-%m-%d.log'))
        return render_template('protokoll.html', unterseite='protokoll', seite='system', quelle=quelle, QUELLEN=PROTOKOLL_QUELLEN,
                               SPANNEN=PROTOKOLL_SPANNEN, spanne=spanne, von=von_t, bis=bis_t, fehler=fehler,
                               eintraege=eintraege, text=text, gekuerzt=gekuerzt, max_zeilen=PROTOKOLL_ZEILEN_MAX,
                               GERAETE=GERAETE)

    # ------------------------------------------------------------ System → Datenbank (wie phpLiteAdmin im Original)
    def _db_zeit(text, ende=False):
        text = (text or '').strip()
        if not text:
            return None
        for muster, rest in (('%Y-%m-%dT%H:%M', 59), ('%Y-%m-%d %H:%M', 59), ('%Y-%m-%d', 86399)):
            try:
                t = time.mktime(time.strptime(text[:16], muster))
                return t + rest if ende else t
            except ValueError:
                pass
        raise ValueError(f'Zeitangabe „{text}“ nicht lesbar.')

    def _datenbank_seite(**extra):
        a = request.args
        fehler = extra.pop('fehler', None)
        v = verlauf.Verlauf()
        try:
            von, bis = _db_zeit(a.get('von')), _db_zeit(a.get('bis'), ende=True)
        except ValueError as e:
            fehler, von, bis = str(e), None, None
        try:
            seite = max(1, int(a.get('seite', 1)))
        except ValueError:
            seite = 1
        try:
            info = v.info()
            zeilen, gesamt = v.seite(von, bis, (seite - 1) * DB_ZEILEN_SEITE, DB_ZEILEN_SEITE)
        except sqlite3.Error as e:
            info, zeilen, gesamt, fehler = None, [], 0, f'Datenbank nicht lesbar: {e}'
        bearbeiten = None
        if a.get('bearbeiten'):
            try:
                bearbeiten = v.zeile(int(a['bearbeiten']))
            except (ValueError, sqlite3.Error):
                bearbeiten = None
        return render_template('datenbank.html', unterseite='datenbank', seite='system', info=info, zeilen=zeilen, gesamt=gesamt,
                               nr=seite, seiten=max(1, -(-gesamt // DB_ZEILEN_SEITE)), von=a.get('von', ''),
                               bis=a.get('bis', ''), bearbeiten=bearbeiten, fehler=fehler, GERAETE=GERAETE,
                               relais_namen=datenbank.relais_namen, einstellungen=datenbank.einstellungen(),
                               laufzeit=datenbank.laufzeitdaten(), pfad=v.pfad, sql_max=datenbank.SQL_ZEILEN_MAX,
                               **extra)

    def _zurueck_db(anker='messwerte'):
        ziel = {k: request.form.get(k) for k in ('von', 'bis', 'seite') if request.form.get(k)}
        return redirect(url_for('datenbank_ansicht', **ziel) + '#' + anker)

    @app.route('/system/datenbank')
    @login_noetig
    def datenbank_ansicht():
        return _datenbank_seite()

    @app.route('/system/datenbank/messwerte/<int:zeit>', methods=['POST'])
    @login_noetig
    def datenbank_zeile(zeit):
        try:
            werte = datenbank.zeile_aus_formular(request.form)
            n = verlauf.Verlauf().zeile_aendern(zeit, werte)
            if n:
                flash('Zeile gespeichert.')
            else:
                flash('Zeile nicht gefunden.', 'fehler')
        except (ValueError, sqlite3.Error) as e:
            flash(f'Nicht gespeichert: {e}', 'fehler')
        return _zurueck_db()

    @app.route('/system/datenbank/messwerte/loeschen', methods=['POST'])
    @login_noetig
    def datenbank_loeschen():
        try:
            if request.form.get('zeit'):
                von = bis = int(request.form['zeit'])
            else:
                von, bis = _db_zeit(request.form.get('von')), _db_zeit(request.form.get('bis'), ende=True)
                if von is None or bis is None:
                    raise ValueError('Zum Löschen mehrerer Zeilen „Von“ und „Bis“ angeben.')
            n = verlauf.Verlauf().zeilen_loeschen(von, bis)
            flash('1 Zeile gelöscht.' if n == 1 else f'{n} Zeilen gelöscht.')
        except (ValueError, sqlite3.Error) as e:
            flash(f'Nicht gelöscht: {e}', 'fehler')
        return _zurueck_db()

    @app.route('/system/datenbank/einstellung', methods=['POST'])
    @login_noetig
    def datenbank_einstellung():
        gruppe, feld = request.form.get('gruppe', ''), request.form.get('feld', '')
        try:
            schema.feld(gruppe, feld)
        except (KeyError, StopIteration, ValueError):
            abort(404)
        try:
            name = datenbank.einstellung_aendern(gruppe, feld, request.form)
            flash(f'{name} gespeichert. Der Regeldienst übernimmt den Wert sofort.' if name else 'Unverändert.')
        except store.Fehler as e:
            flash(f'Nicht gespeichert: {"; ".join(e.felder.values())}', 'fehler')
        except ValueError as e:
            flash(f'Nicht gespeichert: {e}', 'fehler')
        return redirect(url_for('datenbank_ansicht') + f'#e-{gruppe}-{feld}')

    @app.route('/system/datenbank/sql', methods=['POST'])
    @login_noetig
    def datenbank_sql():
        abfrage = request.form.get('sql', '')
        try:
            spalten, zeilen, gekuerzt = datenbank.sql_lesen(verlauf.Verlauf().pfad, abfrage)
            return _datenbank_seite(sql=abfrage, sql_spalten=spalten, sql_zeilen=zeilen, sql_gekuerzt=gekuerzt)
        except ValueError as e:
            return _datenbank_seite(sql=abfrage, sql_fehler=str(e))

    @app.route('/system/passwort', methods=['POST'])
    @login_noetig
    def passwort():
        ok, _ = auth.pruefen(request.form.get('alt', ''), request.remote_addr)
        try:
            if not ok:
                raise ValueError('Bisheriges Passwort falsch.')
            if request.form.get('neu') != request.form.get('neu2'):
                raise ValueError('Die neuen Passwörter stimmen nicht überein.')
            auth.passwort_setzen(request.form.get('neu', ''))
            session.update(v=auth.sitzungs_version())
            flash('Passwort geändert.')
        except ValueError as e:
            flash(str(e), 'fehler')
        return redirect(url_for('system_zugang'))

    def _verschluesselung_zustand():
        from ..werkzeuge import verschluesselung
        return verschluesselung.zustand()

    @app.route('/system/sicherung/entschluesseln', methods=['POST'])
    @login_noetig
    def sicherung_entschluesseln():
        """verschluesselte NAS-Sicherung hochladen, mit Passwort entschluesseln, als tar.gz zurueckgeben"""
        from ..werkzeuge import verschluesselung
        datei = request.files.get('datei')
        ziel = tempfile.TemporaryFile()
        try:
            if not datei:
                raise verschluesselung.Fehler('Keine Datei gewählt.')
            verschluesselung.entschluesseln(datei.stream, ziel, request.form.get('passwort', ''))
        except (verschluesselung.Fehler, OSError, ImportError) as e:
            ziel.close()
            flash(f'Entschlüsseln fehlgeschlagen: {e}', 'fehler')
            return redirect(url_for('einstellungen', gruppe='sicherung') + '#entschluesseln')
        ziel.seek(0)
        name = os.path.basename(datei.filename or 'sicherung.tar.gz.enc')
        name = re.sub(r'[^0-9A-Za-z._-]', '_', name[:-4] if name.endswith('.enc') else name + '.tar.gz')
        return send_file(ziel, mimetype='application/gzip', as_attachment=True, download_name=name)

    @app.route('/system/export', methods=['POST'])
    @login_noetig
    def export():
        weiter = _passwort_bestaetigt('#einstellungen-zip')
        if weiter:
            return weiter
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(store.pfad_einstellungen(), 'settings.json') if os.path.exists(store.pfad_einstellungen()) \
                else z.writestr('settings.json', json.dumps(store.laden(), ensure_ascii=False, indent=2))
            for n in store.tabellen():
                z.write(os.path.join(store.pfad_tabellen(), n + '.json'), f'reifetabellen/{n}.json')
        puffer.seek(0)
        return send_file(puffer, mimetype='application/zip', as_attachment=True,
                         download_name=time.strftime('pi-ager-einstellungen-%Y-%m-%d.zip'))

    @app.route('/system/import', methods=['POST'])
    @login_noetig
    def import_():
        datei = request.files.get('datei')
        try:
            with zipfile.ZipFile(datei.stream) as z:
                namen = z.namelist()
                if 'settings.json' not in namen:
                    raise ValueError('settings.json fehlt im Archiv')
                einst = store.bereinigen(json.loads(z.read('settings.json').decode('utf-8')))
                tabellen = {}
                for n in namen:
                    if n.startswith('reifetabellen/') and n.endswith('.json'):
                        name = n[len('reifetabellen/'):-5]
                        if store.NAME_MUSTER.match(name):
                            t = json.loads(z.read(n).decode('utf-8'))
                            store.pruefe_tabelle(t)
                            tabellen[name] = t
            store.speichern(einst)
            for name, t in tabellen.items():
                store.tabelle_speichern(name, t)
            flash(f'Eingespielt: Einstellungen und {len(tabellen)} Reifetabellen.')
        except (zipfile.BadZipFile, ValueError, KeyError, AttributeError, store.Fehler) as e:
            flash(f'Import fehlgeschlagen: {e}', 'fehler')
        return redirect(url_for('system_update') + '#einstellungen-zip')

    @app.errorhandler(401)
    def nicht_angemeldet(_):
        return jsonify({'ok': False, 'fehler': 'Bitte anmelden.'}), 401

    return app


def main(argv):
    host = argv[argv.index('--host') + 1] if '--host' in argv else '127.0.0.1'
    port = int(argv[argv.index('--port') + 1]) if '--port' in argv else 8080
    erzeugen().run(host=host, port=port, threaded=True)


if __name__ == '__main__':
    main(sys.argv[1:])
