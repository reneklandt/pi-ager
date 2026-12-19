# -*- coding: utf-8 -*-
"""
Austausch zwischen Regeldienst und Weboberflaeche ueber Dateien in /run/pi-ager:
  zustand.json        schreibt der Regeldienst jeden Zyklus (Messwerte, Relais, Schwellen ...)
  befehle/*.json      legt die Weboberflaeche ab, der Regeldienst arbeitet sie ab und loescht sie
"""
import json
import os
import secrets
import time

from . import pfade

BEFEHLE = {'start', 'stop', 'reifetabelle_start', 'reifetabelle_stop', 'kalibrierung_start', 'kalibrierung_abbruch',
           'relaistest', 'relaistest_abbruch', 'licht', 'uv', 'gelerntes_vergessen', 'summer_aus', 'stunden_zuruecksetzen',
           'schrankkalibrierung_start', 'schrankkalibrierung_abbruch', 'schrankkalibrierung_uebernehmen',
           'schrankkalibrierung_rueckgaengig', 'schrankkalibrierung_pause', 'schrankkalibrierung_weiter',
           'waage_tara', 'waage_kalibrieren', 'sollwerte'}


def _ordner():
    o = os.path.join(pfade.run(), 'befehle')
    os.makedirs(o, exist_ok=True)
    return o


def zustand_schreiben(zustand):
    pfad = pfade.datei(pfade.run(), 'zustand.json')
    tmp = pfad + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(zustand, f, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, pfad)


def zustand_lesen():
    try:
        with open(os.path.join(pfade.run(), 'zustand.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def befehl_senden(name, **werte):
    if name not in BEFEHLE:
        raise ValueError('unbekannter Befehl')
    pfad = os.path.join(_ordner(), f'{time.time():.6f}-{secrets.token_hex(4)}.json')
    tmp = pfad + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'befehl': name, 'werte': werte, 'zeit': time.time()}, f)
    os.replace(tmp, pfad)


def befehle_offen():
    """True, wenn ein Befehl wartet (billig: nur Verzeichnis lesen, /run liegt im RAM)"""
    try:
        return any(n.endswith('.json') for n in os.listdir(_ordner()))
    except OSError:
        return False


def befehle_holen():
    """alle offenen Befehle in Eingangsreihenfolge; aelter als 10 min wird verworfen"""
    ergebnis = []
    for n in sorted(os.listdir(_ordner())):
        if not n.endswith('.json'):
            continue
        pfad = os.path.join(_ordner(), n)
        try:
            with open(pfad, encoding='utf-8') as f:
                b = json.load(f)
            if b.get('befehl') in BEFEHLE and time.time() - b.get('zeit', 0) < 600:
                ergebnis.append(b)
        except (OSError, ValueError):
            pass
        finally:
            try:
                os.unlink(pfad)
            except OSError:
                pass
    return ergebnis
