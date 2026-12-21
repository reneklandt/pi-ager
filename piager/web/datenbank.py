# -*- coding: utf-8 -*-
"""System → Datenbank: Daten des Pi-Agers direkt ansehen und aendern (wie phpLiteAdmin im Original).

- Messwertverlauf (verlauf.sqlite3, Tabelle messwerte): blaettern, Zeilen aendern und loeschen
- Einstellungen (settings.json, im Original die Tabelle config): jeder Wert einzeln, mit der ueblichen Pruefung
- Laufzeitdaten des Regeldienstes (nur lesen, er schreibt sie laufend neu)
- SQL-Abfrage, nur lesend
"""
import json
import os
import sqlite3
import time

from ..core import pfade, verlauf
from ..settings import schema, store

SQL_ZEILEN_MAX = 500
SQL_SEKUNDEN_MAX = 5
LAUFZEIT = (('betrieb.json', 'Betrieb an/aus'), ('betriebsstunden.json', 'Betriebsstunden'),
            ('gelernt.json', 'Gelerntes der Regelung'), ('meldungen_aktiv.json', 'Aktive Meldungen'))
ZAHLEN = tuple(s for s in verlauf.SPALTEN if s not in ('zeit', 'relais'))
EINFACH = ('float', 'int', 'bool', 'choice', 'str', 'time', 'secret', 'temperaturliste')


def zahl_lesen(text):
    """Formularwert -> float oder None (leer); Komma erlaubt"""
    text = (text or '').strip().replace(',', '.')
    if not text:
        return None
    try:
        x = float(text)
    except ValueError:
        raise ValueError(f'„{text}“ ist keine Zahl.')
    if x != x or x in (float('inf'), float('-inf')):
        raise ValueError(f'„{text}“ ist keine Zahl.')
    return x


def zeile_aus_formular(form):
    """Werte einer Messwertzeile aus dem Formular: Zahlen (leer = NULL) und Relais als Haken"""
    werte = {s: zahl_lesen(form.get(s)) for s in ZAHLEN}
    werte['relais'] = verlauf.maske({g: bool(form.get('relais_' + g)) for g in verlauf.GERAETE})
    return werte


def relais_namen(maske):
    return [g for i, g in enumerate(verlauf.GERAETE) if (maske or 0) >> i & 1]


def einstellungen():
    """[(gruppe, [(feld, wert, darstellung), ...]), ...]; darstellung: 'bool' | 'choice' | 'text' | 'json' | 'secret'"""
    daten = store.laden()
    aus = []
    for g in schema.GRUPPEN:
        zeilen = []
        for f in g.felder:
            w = daten.get(g.name, {}).get(f.name)
            if f.typ == 'secret':
                art, w = 'secret', bool(w)
            elif f.typ == 'bool':
                art = 'bool'
            elif f.typ == 'choice':
                art = 'choice'
            elif f.typ in EINFACH:
                art = 'text'
            else:
                art, w = 'json', json.dumps(w, ensure_ascii=False, indent=1)
            zeilen.append((f, w, art))
        aus.append((g, zeilen))
    return aus


def einstellung_aendern(gruppe, feld, form):
    """einen Wert aus dem Formular uebernehmen (store prueft wie die Einstellungsseiten); liefert Klartext fuer die Meldung"""
    f = schema.feld(gruppe, feld)
    if f.typ == 'bool':
        wert = bool(form.get('wert'))
    elif f.typ == 'secret':
        if form.get('loeschen'):
            wert = ''
        elif (form.get('wert') or '').strip():
            wert = form['wert'].strip()
        else:
            return None                                  # leer = unveraendert
    elif f.typ in EINFACH:
        wert = form.get('wert', '')
    else:
        try:
            wert = json.loads(form.get('wert') or 'null')
        except ValueError as e:
            raise ValueError(f'Kein gültiges JSON: {e}')
    store.aendern({gruppe: {feld: wert}})
    return f'{gruppe}.{feld}'


def laufzeitdaten():
    aus = []
    for datei, titel in LAUFZEIT:
        p = pfade.datei(pfade.var(), datei)
        try:
            with open(p, encoding='utf-8') as f:
                inhalt = json.dumps(json.load(f), ensure_ascii=False, indent=1, sort_keys=True)
            zeit = os.path.getmtime(p)
        except (OSError, ValueError):
            inhalt, zeit = None, None
        aus.append({'datei': datei, 'titel': titel, 'inhalt': inhalt, 'zeit': zeit})
    return aus


def sql_lesen(pfad, abfrage):
    """Abfrage nur lesend ausfuehren: (spalten, zeilen, gekuerzt). Schreibende Befehle scheitern an der Datenbank."""
    abfrage = (abfrage or '').strip()
    if not abfrage:
        raise ValueError('Keine Abfrage.')
    db = sqlite3.connect(f'file:{pfad}?mode=ro', uri=True, timeout=5)
    ende = time.monotonic() + SQL_SEKUNDEN_MAX
    db.set_progress_handler(lambda: 1 if time.monotonic() > ende else 0, 10000)
    try:
        db.execute('PRAGMA query_only = ON')
        cur = db.execute(abfrage)
        spalten = [d[0] for d in cur.description or ()]
        zeilen = cur.fetchmany(SQL_ZEILEN_MAX + 1)
    except sqlite3.Error as e:
        meldung = str(e)
        if 'interrupted' in meldung:
            meldung = f'Abbruch nach {SQL_SEKUNDEN_MAX} Sekunden.'
        elif 'readonly' in meldung or 'read-only' in meldung or 'query_only' in meldung:
            meldung = 'Hier nur lesende Abfragen (SELECT). Ändern geht über die Tabelle oben.'
        raise ValueError(meldung)
    finally:
        db.close()
    return spalten, zeilen[:SQL_ZEILEN_MAX], len(zeilen) > SQL_ZEILEN_MAX
