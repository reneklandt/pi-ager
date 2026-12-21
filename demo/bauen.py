# -*- coding: utf-8 -*-
"""
Statische Demo der Weboberflaeche bauen (Deutsch und Englisch, dazu die Seite „Selbst simulieren“).

Aufruf:  python3 demo/bauen.py <datenordner> <zielordner>
  datenordner: PIAGER_ETC/VAR/RUN einer simulierten Instanz (Unterordner etc, var, run)
  zielordner:  wird geleert und neu gefuellt; danach z. B. auf einen Webserver kopieren

Die Seiten werden ueber den Flask-Testclient erzeugt. demo.js ersetzt fetch durch die mitgelieferten
JSON-Dateien; gespeichert oder geschaltet wird nichts.
"""
import json
import os
import re
import shutil
import sys
import urllib.parse

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
D, O = sys.argv[1], sys.argv[2]
for k in ('etc', 'var', 'run'):
    os.environ['PIAGER_' + k.upper()] = os.path.join(D, k)
os.environ['PIAGER_HARDWARE'] = 'sim'
os.makedirs(os.path.join(D, 'var', 'update', 'eingang'), exist_ok=True)
sys.path.insert(0, WURZEL)
from piager.web import app as webapp, auth, sprache                       # noqa: E402
from piager.settings import store, schema                                 # noqa: E402
from piager.core import austausch                                         # noqa: E402

# Beispiel-Geraete fuer „Geraete suchen“ (System → Zubehoer)
_jetzt = __import__('time').time()
os.makedirs(os.path.join(D, 'run'), exist_ok=True)
BLUETOOTH = {'zeit': _jetzt, 'suche_bis': 0, 'fehler': None, 'geraete': [
    {'mac': 'A4:C1:38:5E:21:7B', 'name': 'ATC_5E217B', 'rssi': -61, 'zeit': _jetzt, 'art': 'mi',
     'temperatur': 6.4, 'feuchte': 71.2, 'akku': '2.94 V'},
    {'mac': 'A4:C1:38:0D:9A:44', 'name': 'LYWSD03MMC', 'rssi': -74, 'zeit': _jetzt, 'art': 'werk'},
    {'mac': 'F4:12:FA:63:08:C1', 'name': 'Mi Smart Band 7', 'rssi': -88, 'zeit': _jetzt, 'art': 'sonstig'}]}
with open(os.path.join(D, 'run', 'bluetooth.json'), 'w', encoding='utf-8') as f:
    json.dump(BLUETOOTH, f, ensure_ascii=False)

# Waagen-Wizard: je Schritt eine Seite (Zustand der Waage 1 vorgegeben)
_zustand_echt = austausch.zustand_lesen
WIZARD = {'waage.html': None, 'waage-schritt2.html': {'kalibrierung': 2},
          'waage-fertig.html': {'kalibrierung': 4, 'wert': 1000.4, 'gewicht_kalibrierung': 1000.0, 'referenz': 102.37}}

VERSION = open(os.path.join(WURZEL, 'piager', 'VERSION')).read().strip()
webapp.systeminfo = lambda: {'modell': 'Raspberry Pi 4 Model B Rev 1.5', 'cpu_temp': 46.8, 'laufzeit': '3 d 2 h',
                             'speicher': '24.6 GB frei von 29.7 GB'}
auth.passwort_setzen('demo-nur-lokal-123')
c = webapp.erzeugen().test_client()
with c.session_transaction() as s:
    s.update(an=True, v=auth.sitzungs_version(), csrf='demo')

shutil.rmtree(O, ignore_errors=True)
os.makedirs(os.path.join(O, 'api'))
os.makedirs(os.path.join(O, 'en'))
shutil.copytree(os.path.join(WURZEL, 'piager', 'web', 'static'), os.path.join(O, 'static'))
shutil.copy(os.path.join(HIER, 'simulation.js'), os.path.join(O, 'static', 'simulation.js'))

slug = lambda n: re.sub(r'[^A-Za-z0-9_-]', '_', n)
seiten = {'/': 'index.html', '/diagramme': 'diagramme.html', '/reifetabellen': 'reifetabellen.html',
          '/system': 'system.html', '/ueber': 'ueber.html', '/reifetabellen/neu': 'reifetabelle-neu.html',
          '/system/waage': 'waage.html', '/system/datenbank': 'datenbank.html', '/einstellungen': 'einstellungen.html',
          '/system/last': 'system-last.html', '/system/wartung': 'system-wartung.html',
          '/system/updates': 'system-updates.html', '/system/zugang': 'system-zugang.html'}
for n in schema.SEITEN:
    seiten[f'/einstellungen/{n}'] = f'einstellungen-{n}.html'
for t in store.tabellen():
    seiten['/reifetabellen/' + urllib.parse.quote(t)] = f'reifetabelle-{slug(t)}.html'


def ziel(url, sp):
    teil = url.split('#')
    pfad, anker = teil[0], ('#' + teil[1] if len(teil) > 1 else '')
    p = pfad.split('?')[0]
    oben = '../' if sp == 'en' else ''
    if p == '/webcam.jpg':
        return oben + 'static/webcam.svg'
    if p == '/sprache.js':
        return oben + f'static/sprache-{sp}.js'
    if p.startswith('/static/'):
        return oben + p[1:]
    if p in seiten:
        return seiten[p] + anker
    if p == '' and anker:
        return anker
    return '#demo'


BANNER = {
    'de': ('<div class="hinweis demo-banner"><b>Demo</b> – Pi-Ager {v} mit Daten aus dem Schrankmodell '
           '(3 Tage Reifetabelle „Salami“, 2 Fleischfühler, Stromsensor, 2 Waagen). Alles lässt sich ansehen und '
           'ausprobieren, gespeichert oder geschaltet wird nichts. '
           '<a href="simulation.html"><b>Eigene Werte simulieren →</b></a></div>'),
    'en': ('<div class="hinweis demo-banner"><b>Demo</b> – Pi-Ager {v} with data from the cabinet model '
           '(3 days of the aging table “Salami”, 2 meat probes, current sensor, 2 scales). Everything can be viewed '
           'and tried out, nothing is saved or switched. '
           '<a href="simulation.html"><b>Simulate your own values →</b></a></div>')}


def umschreiben(html, sp):
    html = re.sub(r'<form method="post" action="[^"]*abmelden[^"]*">.*?</form>', '<span class="knopf klein">Demo</span>',
                  html, flags=re.S)
    html = re.sub(r'(href|src|action)="(/[^"]*)"', lambda m: f'{m.group(1)}="{ziel(m.group(2), sp)}"', html)
    oben = '../' if sp == 'en' else ''
    html = html.replace(f'<script src="{oben}static/app.js">',
                        f'<script src="{oben}static/demo.js"></script><script src="{oben}static/app.js">')
    html = html.replace('<main>', '<main>' + BANNER[sp].format(v=VERSION.replace('-mod-', '-mod ')), 1)
    # Sprachwahl: die jeweils andere Fassung derselben Seite
    html = re.sub(r'<option value="(de|en)"[^>]*>', lambda m: f'<option value="{m.group(1)}"' +
                  (' selected' if m.group(1) == sp else '') + '>', html)
    return html


SIM = open(os.path.join(HIER, 'simulation.html'), encoding='utf-8').read()
for sp in ('de', 'en'):
    c.set_cookie('sprache', sp)
    unter = O if sp == 'de' else os.path.join(O, 'en')
    with open(os.path.join(O, 'static', f'sprache-{sp}.js'), 'w', encoding='utf-8') as f:
        f.write(c.get('/sprache.js').get_data(as_text=True))
    for url, datei in seiten.items():
        r = c.get(url)
        assert r.status_code == 200, (url, r.status_code)
        with open(os.path.join(unter, datei), 'w', encoding='utf-8') as f:
            f.write(umschreiben(r.get_data(as_text=True), sp))
    for datei, waage in WIZARD.items():
        if not waage:
            continue
        def zustand(waage=waage):
            z = _zustand_echt() or {}
            w = z.setdefault('zubehoer', {}).setdefault('waagen', {}).setdefault('1', {})
            w.update(waage)
            return z
        austausch.zustand_lesen = zustand
        try:
            r = c.get('/system/waage?waage=1')
        finally:
            austausch.zustand_lesen = _zustand_echt
        assert r.status_code == 200, (datei, r.status_code)
        html = umschreiben(r.get_data(as_text=True), sp).replace(' data-waage-laeuft-langsam', '')
        with open(os.path.join(unter, datei), 'w', encoding='utf-8') as f:
            f.write(html)
    # Seite „Selbst simulieren“: Rahmen der Über-Seite, Inhalt aus simulation.html
    rahmen = umschreiben(c.get('/ueber').get_data(as_text=True), sp)
    inhalt = sprache.seite(SIM, sp) if sp != 'de' else SIM
    a, b = rahmen.index('<main>') + len('<main>'), rahmen.index('</main>')
    banner_ende = rahmen.index('</div>', a) + len('</div>')
    seite = rahmen[:banner_ende] + inhalt + rahmen[b:]
    seite = re.sub(r'<title>[^<]*</title>', '<title>' + ('Selbst simulieren' if sp == 'de' else 'Simulate yourself')
                   + ' – Pi-Ager</title>', seite)
    oben = '../' if sp == 'en' else ''
    seite = seite.replace('</body>', f'<script src="{oben}static/simulation.js"></script></body>')
    with open(os.path.join(unter, 'simulation.html'), 'w', encoding='utf-8') as f:
        f.write(seite)

# Live-Daten (fuer beide Sprachen gleich; Texte uebersetzt demo.js nicht, die Felder sind Zahlen)
open(os.path.join(O, 'api', 'zustand.json'), 'w').write(c.get('/api/zustand').get_data(as_text=True))
open(os.path.join(O, 'api', 'bluetooth.json'), 'w').write(c.get('/api/bluetooth').get_data(as_text=True))
for h in (6, 24, 72, 168, 720):
    open(os.path.join(O, 'api', f'verlauf-{h}.json'), 'w').write(c.get(f'/api/verlauf?stunden={h}').get_data(as_text=True))
# Systemlast: Beispielwerte eines Pi Zero 2 W (nicht die des Rechners, der die Demo baut)
import math as _m, random as _r, time as _t
_r.seed(7)
_jetzt = round(_t.time())
for h in (1, 6, 24):
    punkte = []
    for i in range(h * 120):
        z = _jetzt - (h * 120 - i) * 30
        spitze = (z // 30) % 60 < 2                     # alle 30 min kurz mehr Last (Messwertverlauf, Sicherung)
        punkte.append({'zeit': z, 'cpu': round(4 + 4 * _r.random() + (18 if spitze else 0), 1),
                       'ram': round(46 + 2 * _m.sin(z / 5000), 1), 'last': round(6 + 6 * _r.random() + (30 if spitze else 0), 1)})
    open(os.path.join(O, 'api', f'systemlast-{h}.json'), 'w').write(json.dumps(
        {'von': _jetzt - h * 3600, 'bis': _jetzt, 'takt': 30, 'kerne': 4, 'daten': punkte,
         'aktuell': {'cpu': punkte[-1]['cpu'], 'ram_belegt': 196000, 'ram_gesamt': 425000, 'swap_belegt': 12000,
                     'swap_gesamt': 102400, 'last': [0.31, 0.27, 0.24]}}))
_P = [('python3', 'piager.core.dienst', 'piager-regelung', 'pi-ager', 3.1, 38000),
      ('python3', 'gunicorn', 'piager-web', 'pi-ager', 1.4, 52000),
      ('python3', 'piager.core.mithermometer', 'piager-mi', 'root', 0.6, 24000),
      ('python3', 'piager.core.nextion', 'piager-nextion', 'pi-ager', 0.4, 21000),
      ('NetworkManager', 'NetworkManager', 'NetworkManager', 'root', 0.2, 14000),
      ('python3', 'piager.werkzeuge.hotspot', 'piager-wlan', 'root', 0.1, 19000),
      ('systemd-journal', 'systemd-journald', 'systemd-journald', 'root', 0.1, 9000),
      ('dbus-daemon', 'dbus-daemon', 'dbus', 'messagebus', 0.1, 4000),
      ('bluetoothd', 'bluetoothd', 'bluetooth', 'root', 0.0, 5000),
      ('systemd', 'systemd', 'init', 'root', 0.0, 10000)]
open(os.path.join(O, 'api', 'prozesse.json'), 'w').write(json.dumps({'dauer': 10, 'anzahl': 118, 'prozesse': [
    {'pid': 400 + i, 'name': n, 'befehl': b, 'dienst': d, 'nutzer': u, 'cpu': cpu, 'ram': ram,
     'ram_anteil': round(100 * ram / 425000, 1)} for i, (n, b, d, u, cpu, ram) in enumerate(_P)]}))
c.set_cookie('sprache', 'en')
open(os.path.join(O, 'api', 'zustand-en.json'), 'w').write(c.get('/api/zustand').get_data(as_text=True))
open(os.path.join(O, 'static', 'webcam.svg'), 'w').write(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><rect width="640" height="360" fill="#3a2e26"/>'
    '<text x="320" y="170" fill="#f3dccd" font-family="sans-serif" font-size="26" text-anchor="middle">Webcam</text>'
    '<text x="320" y="210" fill="#c9b8a8" font-family="sans-serif" font-size="18" text-anchor="middle">'
    'Kamerabild · camera image</text></svg>')
shutil.copy(os.path.join(HIER, 'demo.js'), os.path.join(O, 'static', 'demo.js'))
with open(os.path.join(O, 'static', 'stil.css'), 'a') as f:
    f.write(open(os.path.join(HIER, 'demo.css')).read())

# Pruefen: keine internen Daten
alles = ''.join(open(os.path.join(w, n), errors='ignore').read() for w, _, ns in os.walk(O) for n in ns)
assert not re.search(r'192\.168\.\d|10\.10\.\d', alles)
alles = alles.replace('https://piager.kloudt.de', '')     # oeffentliche Seite (Standard des Display-QR-Codes)
for verboten in ('kloudt', 'reneklandt', '/tmp/', 'scratchpad', 'demo-nur-lokal'):
    assert verboten not in alles, verboten
print('Seiten', 2 * (len(seiten) + 1), 'Dateien', sum(len(ns) for _, _, ns in os.walk(O)))
