# -*- coding: utf-8 -*-
"""
Reifetabellen abarbeiten.

Fortschritt in /var/lib/pi-ager/reifetabelle.json: {name, start (Unix), versatz_stunden}.
Ein Schritt uebernimmt nur die Werte, die er nennt; fehlende bleiben wie im Schritt davor
(bzw. wie in den Einstellungen). Die Einstellungsdatei selbst wird nicht veraendert - die
Sollwerte der Tabelle gelten, solange sie laeuft.
"""
import json
import os

from ..settings import store
from . import pfade

FELDER = ('modus', 'soll_temperatur', 'soll_feuchte', 'umluft_ein', 'umluft_aus', 'abluft_ein', 'abluft_aus')


def _datei():
    return pfade.datei(pfade.var(), 'reifetabelle.json')


def laden():
    try:
        with open(_datei()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def starten(name, jetzt, ab_schritt=1, ab_stunde=0):
    tabelle = store.tabelle_laden(name)
    store.pruefe_tabelle(tabelle)
    versatz = sum(s['stunden'] for s in tabelle['schritte'][:max(0, ab_schritt - 1)]) + max(0, ab_stunde)
    fortschritt = {'name': name, 'start': jetzt, 'versatz_stunden': versatz}
    tmp = _datei() + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(fortschritt, f)
    os.replace(tmp, _datei())
    return fortschritt


def stoppen():
    try:
        os.unlink(_datei())
    except FileNotFoundError:
        pass


def auswerten(einstellungen, jetzt):
    """
    liefert (wirksame Einstellungen, Info) - Info None, wenn keine Tabelle laeuft.
    Info: name, schritt, schritte, stunde_im_schritt, rest_schritt_h, rest_gesamt_h, ende (bool)
    """
    f = laden()
    if not f:
        return einstellungen, None
    try:
        tabelle = store.tabelle_laden(f['name'])
    except (OSError, ValueError, store.Fehler):
        return einstellungen, {'name': f.get('name'), 'fehler': 'Tabelle nicht lesbar'}
    schritte = tabelle['schritte']
    stunden = (jetzt - f['start']) / 3600.0 + f.get('versatz_stunden', 0)
    werte = {}
    summe = 0.0
    index = len(schritte) - 1
    for i, s in enumerate(schritte):
        for k in FELDER:
            if k in s:
                werte[k] = s[k]
        if stunden < summe + s['stunden']:
            index = i
            break
        summe += s['stunden']
    else:
        summe -= schritte[-1]['stunden']
    gesamt = sum(s['stunden'] for s in schritte)
    ende = stunden >= gesamt
    wirksam = json.loads(json.dumps(einstellungen))
    for k in ('modus', 'soll_temperatur', 'soll_feuchte'):
        if k in werte:
            wirksam['betrieb'][k] = werte[k]
    for k in ('umluft_ein', 'umluft_aus', 'abluft_ein', 'abluft_aus'):
        if k in werte:
            wirksam['luft'][k] = int(round(werte[k]))
    info = {'name': f['name'], 'schritt': index + 1, 'schritte': len(schritte),
            'stunde_im_schritt': round(stunden - summe, 2), 'rest_schritt_h': round(summe + schritte[index]['stunden'] - stunden, 2),
            'rest_gesamt_h': round(max(0.0, gesamt - stunden), 2), 'ende': ende,
            'notiz': schritte[index].get('notiz', ''), 'beschreibung': tabelle.get('beschreibung', '')}
    return wirksam, info
