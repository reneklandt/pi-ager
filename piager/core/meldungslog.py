# -*- coding: utf-8 -*-
"""Dauerhaftes Meldungsprotokoll (eine JSON-Zeile je Meldung) fuer System -> Protokoll.

Der Regeldienst haengt an, die Weboberflaeche liest mit Zeitspanne. Die Datei wird bei
GROESSE_MAX auf die neuesten BEHALTEN Zeilen gekuerzt, sie waechst also nicht unbegrenzt."""
import json
import os

from . import pfade

NAME = 'meldungen.jsonl'
GROESSE_MAX = 2 * 1024 * 1024
BEHALTEN = 5000


def pfad():
    return os.path.join(pfade.var(), NAME)


def anhaengen(eintrag):
    p = pfade.datei(pfade.var(), NAME)
    with open(p, 'a', encoding='utf-8') as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + '\n')
    if os.path.getsize(p) > GROESSE_MAX:
        _kuerzen(p)


def _kuerzen(p):
    with open(p, encoding='utf-8') as f:
        zeilen = f.readlines()[-BEHALTEN:]
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.writelines(zeilen)
    os.replace(tmp, p)


def lesen(von=None, bis=None):
    """alle Meldungen im Zeitraum [von, bis], aelteste zuerst; kaputte Zeilen werden uebersprungen"""
    aus = []
    try:
        with open(pfad(), encoding='utf-8') as f:
            for z in f:
                try:
                    e = json.loads(z)
                    t = float(e['zeit'])
                except (ValueError, KeyError, TypeError):
                    continue
                if (von is None or t >= von) and (bis is None or t <= bis):
                    aus.append(e)
    except OSError:
        pass
    return aus


def letzte(n):
    return lesen()[-n:]
