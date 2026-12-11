# -*- coding: utf-8 -*-
"""
Weboberflaeche des Pi-Agers (Flask).

  python3 -m piager.web.app [--host 0.0.0.0] [--port 8080]      (Entwicklung)
  gunicorn -w 2 -b 0.0.0.0:80 'piager.web.app:erzeugen()'      (Betrieb, siehe piager/system)

Liest den Zustand aus /run/pi-ager/zustand.json, schickt Befehle ueber /run/pi-ager/befehle und
schreibt Einstellungen nur ueber settings.store (atomar, geprueft).
"""
import functools
import io
import json
import os
import secrets
import sys
import time
import zipfile

from flask import (Flask, abort, flash, jsonify, redirect, render_template, request, send_file, session,
                   url_for)

from . import auth
from ..core import austausch, verlauf
from ..settings import schema, store

GERAETE = (('kuehlen', 'Kühlung'), ('heizung', 'Heizung'), ('befeuchter', 'Befeuchter'),
           ('entfeuchter', 'Entfeuchter'), ('abluft', 'Abluft'), ('umluft', 'Umluft'), ('licht', 'Licht'),
           ('uv', 'UV'))
MELDUNGEN = {'sensor': 'Sensor', 'netz': 'Netz', 'akku': 'USV-Akku', 'tuer': 'Tür', 'temp_max': 'Temperatur hoch',
             'temp_min': 'Temperatur tief', 'befeuchter': 'Befeuchter', 'zu_feucht': 'Feuchte hoch',
             'abtauen': 'Abtauen', 'reifetabelle': 'Reifetabelle', 'reifetabelle_ende': 'Reifetabelle fertig',
             'tabelle_abweichung': 'Abweichung Reifetabelle', 'schalter': 'Schalter'}
SEITEN = (('uebersicht', 'Übersicht'), ('diagramme', 'Diagramme'), ('reifetabellen', 'Reifetabellen'),
          ('einstellungen', 'Einstellungen'), ('system', 'System'))


def erzeugen():
    app = Flask(__name__)
    app.secret_key = auth.schluessel()
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      PERMANENT_SESSION_LIFETIME=30 * 86400, MAX_CONTENT_LENGTH=2 * 1024 * 1024)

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
                'MELDUNGEN': MELDUNGEN, 'GRUPPEN': schema.GRUPPEN, 'MODI': dict(schema.MODI)}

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
                                              if e['sensoren']['aussen'] != 'aus' else None))

    @app.route('/handy')
    def handy():                                         # fruehere eigene Handyseite: alte Lesezeichen
        return redirect(url_for('uebersicht'))

    @app.route('/diagramme')
    @lesen_noetig
    def diagramme():
        return render_template('diagramme.html', seite='diagramme')

    @app.route('/api/zustand')
    @lesen_noetig
    def api_zustand():
        z = austausch.zustand_lesen() or {}
        z['alter'] = round(time.time() - z['zeit'], 1) if z.get('zeit') and not z.get('simulation') else 0
        return jsonify(z)

    @app.route('/api/verlauf')
    @lesen_noetig
    def api_verlauf():
        stunden = min(24 * 400, max(1, request.args.get('stunden', 24, type=float)))
        z = austausch.zustand_lesen() or {}
        bis = z.get('zeit') or time.time()
        try:
            v = verlauf.Verlauf()
            daten = v.lesen(bis - stunden * 3600, bis, punkte=800)
            schaltungen = v.schaltungen(bis - stunden * 3600, bis)
        except Exception:          # Verlauf noch nicht angelegt
            daten, schaltungen = [], []
        return jsonify({'bis': bis, 'von': bis - stunden * 3600, 'stunden': stunden, 'daten': daten,
                        'schaltungen': schaltungen,
                        'geraete': [g for g, _ in GERAETE]})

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
        return redirect(url_for('einstellungen', gruppe='betrieb'))

    @app.route('/einstellungen/<gruppe>', methods=['GET', 'POST'])
    @login_noetig
    def einstellungen(gruppe):
        g = next((x for x in schema.GRUPPEN if x.name == gruppe), None)
        if g is None:
            abort(404)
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
                elif f.name in request.form:
                    eingabe[f.name] = request.form[f.name]
            try:
                store.aendern({g.name: eingabe})
                flash('Gespeichert. Der Regeldienst übernimmt die Werte sofort.')
                return redirect(request.full_path.rstrip('?'))
            except store.Fehler as e:
                fehler = {k.split('.', 1)[1]: v for k, v in e.felder.items()}
        werte = store.laden()[g.name]
        if eingabe:
            werte = dict(werte, **eingabe)
        alle = request.args.get('alle') == '1' or request.cookies.get('experte') == '1'
        return render_template('einstellungen.html', seite='einstellungen', g=g, werte=werte, fehler=fehler,
                               alle=alle, zustand=austausch.zustand_lesen() or {}, tabellen=store.tabellen())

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
    @app.route('/system')
    @login_noetig
    def system():
        return render_template('system.html', seite='system', zustand=austausch.zustand_lesen() or {})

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
        return redirect(url_for('system'))

    @app.route('/system/export')
    @login_noetig
    def export():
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
        return redirect(url_for('system'))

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
