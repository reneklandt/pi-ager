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
          '/system': 'system.html', '/ueber': 'ueber.html', '/reifetabellen/neu': 'reifetabelle-neu.html'}
for g in schema.GRUPPEN:
    seiten[f'/einstellungen/{g.name}'] = f'einstellungen-{g.name}.html'
for t in store.tabellen():
    seiten['/reifetabellen/' + urllib.parse.quote(t)] = f'reifetabelle-{slug(t)}.html'


def ziel(url, sp):
    teil = url.split('#')
    pfad, anker = teil[0], ('#' + teil[1] if len(teil) > 1 else '')
    p = pfad.split('?')[0]
    oben = '../' if sp == 'en' else ''
    if p == '/einstellungen':
        return 'einstellungen-betrieb.html' + anker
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
for h in (6, 24, 72, 168, 720):
    open(os.path.join(O, 'api', f'verlauf-{h}.json'), 'w').write(c.get(f'/api/verlauf?stunden={h}').get_data(as_text=True))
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
for verboten in ('kloudt', 'reneklandt', '/tmp/', 'scratchpad', 'demo-nur-lokal'):
    assert verboten not in alles, verboten
print('Seiten', 2 * (len(seiten) + 1), 'Dateien', sum(len(ns) for _, _, ns in os.walk(O)))
