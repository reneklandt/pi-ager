# -*- coding: utf-8 -*-
"""
Hilfen fuer die Uebersetzung: alle Seiten der Oberflaeche abrufen und die sichtbaren Texte sammeln.

  python3 -m piager.tests.sprache_hilfe [de|en]   -> Liste der (noch) deutschen Texte als JSON auf stdout

Wird von test_sprache.py benutzt (Englisch darf keine deutschen Texte mehr enthalten).
"""
import html
import json
import os
import re
import sys
import tempfile

_TAG = re.compile(r'(<[^>]*>)')
_ATTR = re.compile(r'''\s(?:title|placeholder|alt|aria-label|data-frage|data-titel|data-bestaetigen)="([^"]*)"''')
_ROH = ('script', 'style', 'textarea', 'pre')
# Woerter, die in beiden Sprachen gleich sind oder Namen (kein Hinweis auf fehlende Uebersetzung)
GLEICH = {'Pi-Ager', 'Pi-Ager-Team', 'GPL v3', 'René Klandt', 'MQTT', 'NFS', 'UV', 'Nextion', 'HX711', 'MCP3204',
          'English', 'Deutsch', 'Original', 'Gotify', 'Monitor64', 'Pushover', 'Telegram', 'GitHub', 'Webcam',
          'SHT3x', 'SHT85', 'SHT75', 'SHT4x', 'DHT11', 'DHT22', 'AHT1x', 'AHT2x', 'AHT30', 'MiThermometer',
          'Tronje the Falconer', 'Flatmike', 'GSV-Ha-Ma', 'GSV-DerBurgermeister', 'phylax2020', 'Marfinho',
          'GSV-Steinbacher', 'Tommy_J', 'DerBurgermeister', 'svN', 'Phylax', 'Ha-Ma', 'Steinbacher', 'Contributors',
          'GNU General Public License v3', 'Salami', 'SalamiM', 'dryaging1', 'dryaging2', 'ZIP', 'CSV', 'OK', 'Status',
          'Pi-Ager Reifeschrank'}
DEUTSCH = re.compile(r'[äöüÄÖÜß]|\b(der|die|das|und|nicht|mit|für|bei|auf|ein|aus|ist|wird|oder|von|zu|im|nach|'
                     r'werden|sind|Einstellungen|Seite|Schrank|Feuchte|Kühlen|Heizen|Regelung)\b')


def texte_aus_html(inhalt):
    """sichtbare Texte (Textknoten ausserhalb script/style/textarea/pre, sichtbare Attribute)"""
    raus = []
    roh = None
    for i, teil in enumerate(_TAG.split(inhalt)):
        if i % 2:
            name = re.match(r'</?\s*([a-zA-Z0-9]+)', teil)
            name = name.group(1).lower() if name else ''
            if roh:
                if teil.startswith('</') and name == roh:
                    roh = None
                continue
            if name in _ROH and not teil.startswith('</'):
                roh = name
            raus += [html.unescape(a) for a in _ATTR.findall(teil)]
        elif not roh:
            raus.append(html.unescape(teil))
    return [' '.join(t.split()) for t in raus if t.strip() and any(c.isalpha() for c in t)]


def wirkt_deutsch(t):
    return t not in GLEICH and bool(DEUTSCH.search(t))


class Umgebung:
    """Testumgebung mit Flask-Testclient, angemeldet"""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN', 'PIAGER_HARDWARE')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        from piager.web import app as webapp, auth
        auth.passwort_setzen('testpasswort123')
        from piager.settings import store
        # alles Zubehoer einschalten, damit auch dessen Karten und Texte erscheinen
        store.aendern({'fuehler': {'fleisch1': 1, 'fleisch2': 1, 'fleisch3': 1, 'fleisch4': 18},
                       'waagen': {'waage1_aktiv': True, 'waage2_aktiv': True},
                       'anbindung': {'mqtt_aktiv': True, 'webcam_aktiv': True, 'display_aktiv': True},
                       'sicherung': {'nfs_aktiv': True, 'nfs_freigabe': 'nas:/backup'}})
        os.makedirs(os.path.join(os.environ['PIAGER_VAR'], 'update', 'eingang'), exist_ok=True)   # Update-Dienst da
        self.app = webapp.erzeugen()
        self.c = self.app.test_client()
        with self.c.session_transaction() as s:
            s.update(an=True, v=auth.sitzungs_version(), csrf='x')
        return self

    def __exit__(self, *a):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def adressen(self):
        from piager.settings import schema, store
        liste = []
        for regel in self.app.url_map.iter_rules():
            if 'GET' not in regel.methods or regel.arguments or regel.rule.startswith(('/static', '/api', '/aktion')):
                continue
            if regel.rule.endswith(('.js', '.jpg', '.csv', '.zip', '.txt')) or 'csv' in regel.rule or 'export' in regel.rule:
                continue
            liste.append(regel.rule)
        liste += ['/einstellungen/' + g.name for g in schema.GRUPPEN]
        try:
            liste += ['/reifetabellen/' + n for n in store.tabellen()]
        except Exception:
            pass
        return sorted(set(liste))

    def seiten(self, sprache):
        """{adresse: html} - je einmal normal und in der Experten-Ansicht"""
        self.c.set_cookie('sprache', sprache)
        raus = {}
        for experte in ('0', '1'):
            self.c.set_cookie('experte', experte)
            for a in self.adressen():
                r = self.c.get(a)
                if r.status_code == 200 and r.mimetype == 'text/html':
                    raus[a + ('#experte' if experte == '1' else '')] = r.get_data(as_text=True)
        return raus


def schema_texte():
    from piager.settings import schema
    raus = []
    for g in schema.GRUPPEN:
        raus += [g.titel, g.hilfe]
        for f in g.felder:
            raus += [f.label, f.hilfe or '', f.einheit or '']
            raus += [t for _, t in (f.auswahl or ())]
    return [' '.join(t.split()) for t in raus if t and any(c.isalpha() for c in t)]


def sammeln(sprache='de'):
    with Umgebung() as u:
        gefunden = {}
        for adr, inhalt in u.seiten(sprache).items():
            for t in texte_aus_html(inhalt):
                gefunden.setdefault(t, adr)
    return gefunden


if __name__ == '__main__':
    sp = sys.argv[1] if len(sys.argv) > 1 else 'de'
    g = sammeln(sp)
    if sp == 'de':
        for t in schema_texte():
            g.setdefault(t, 'schema')
    raus = {t: a for t, a in g.items() if wirkt_deutsch(t) or sp == 'de'}
    json.dump(raus, sys.stdout, ensure_ascii=False, indent=1)
