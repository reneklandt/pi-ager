# -*- coding: utf-8 -*-
"""
Einstellungen und Reifetabellen als Dateien (statt in der Datenbank).

  /etc/pi-ager/settings.json          alle Einstellungen, gruppiert wie schema.GRUPPEN
  /etc/pi-ager/reifetabellen/*.json   eine Datei je Reifetabelle

Verzeichnis per Umgebungsvariable PIAGER_ETC aenderbar (Tests, Emulator).
Schreiben ist atomar (temporaere Datei + rename), gleichzeitige Schreiber werden per
flock serialisiert. Unbekannte Schluessel bleiben erhalten (z. B. von einer neueren
Version), fehlende bekommen ihren Standardwert.
"""
import copy
import fcntl
import json
import os
import re
import tempfile
from contextlib import contextmanager

from . import schema

NAME_MUSTER = re.compile(r'^[A-Za-z0-9 _.()-]{1,40}$')


def basis():
    return os.environ.get('PIAGER_ETC', '/etc/pi-ager')


def pfad_einstellungen():
    return os.path.join(basis(), 'settings.json')


def pfad_tabellen():
    return os.path.join(basis(), 'reifetabellen')


class Fehler(ValueError):
    """Ungueltiger Wert; .felder = {'gruppe.name': 'Meldung'}"""
    def __init__(self, felder):
        super().__init__('; '.join(f'{k}: {v}' for k, v in felder.items()))
        self.felder = felder


@contextmanager
def _sperre():
    os.makedirs(basis(), exist_ok=True)
    pfad = os.path.join(basis(), '.lock')
    # flock braucht kein Schreibrecht: legt root die Sperrdatei mit 0644 an (Installer, Uebernahme), muss die
    # Weboberflaeche (www-data) trotzdem speichern koennen - am echten Pi 18.12.2026 gefunden.
    try:
        fd = os.open(pfad, os.O_RDWR | os.O_CREAT, 0o664)
    except PermissionError:
        fd = os.open(pfad, os.O_RDONLY)
    with os.fdopen(fd, 'r+' if os.access(pfad, os.W_OK) else 'r') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _schreibe_json(pfad, daten, modus=0o660):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.tmp-', dir=os.path.dirname(pfad))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(daten, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, modus)
        os.replace(tmp, pfad)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ------------------------------------------------------------------ Werte pruefen
def pruefe_wert(f, wert):
    """liefert den bereinigten Wert oder wirft ValueError mit deutscher Meldung"""
    if f.typ == 'bool':
        if isinstance(wert, str):
            return wert.lower() in ('1', 'true', 'on', 'ja', 'yes')
        return bool(wert)
    if f.typ in ('float', 'int'):
        try:
            zahl = float(str(wert).replace(',', '.'))
        except (TypeError, ValueError):
            raise ValueError('keine Zahl')
        if zahl != zahl:
            raise ValueError('keine Zahl')
        if f.min is not None and zahl < f.min:
            raise ValueError(f'mindestens {f.min:g} {f.einheit}'.strip())
        if f.max is not None and zahl > f.max:
            raise ValueError(f'höchstens {f.max:g} {f.einheit}'.strip())
        return int(round(zahl)) if f.typ == 'int' else round(zahl, 3)
    if f.typ == 'choice':
        erlaubt = [a[0] for a in f.auswahl]
        for a in erlaubt:                       # Formulare liefern Text, Auswahl kann int sein
            if str(a) == str(wert):
                return a
        raise ValueError('ungültige Auswahl')
    if f.typ == 'time':
        m = re.match(r'^([01]?\d|2[0-3]):([0-5]\d)$', str(wert).strip())
        if not m:
            raise ValueError('Uhrzeit hh:mm')
        return f'{int(m.group(1)):02d}:{m.group(2)}'
    if f.typ == 'temperaturliste':
        from ..core.schrankkalibrierung import stufen_lesen
        return ', '.join(f'{w:g}' for w in stufen_lesen(wert))
    if f.typ == 'kennlinie':
        if not isinstance(wert, list) or not 2 <= len(wert) <= 12:
            raise ValueError('2 bis 12 Stützpunkte')
        zeilen = []
        for z in wert:
            if not isinstance(z, dict):
                raise ValueError('ungültige Zeile')
            neu = {}
            for name, text, einheit, lo, hi in f.spalten:
                try:
                    x = float(str(z.get(name)).replace(',', '.'))
                except (TypeError, ValueError):
                    raise ValueError(f'{text}: keine Zahl')
                if not lo <= x <= hi:
                    raise ValueError(f'{text}: {lo:g} bis {hi:g} {einheit}')
                neu[name] = round(x, 2)
            zeilen.append(neu)
        zeilen.sort(key=lambda z: z[f.spalten[0][0]])
        erste = [z[f.spalten[0][0]] for z in zeilen]
        if len(set(erste)) != len(erste):
            raise ValueError('Solltemperaturen doppelt')
        return zeilen
    if f.typ == 'ereignisse':
        from ..core.benachrichtigung import pruefen_ereignisse
        return pruefen_ereignisse(wert if wert is not None else {})
    if f.typ in ('str', 'secret'):
        text = str(wert)
        if len(text) > 500:
            raise ValueError('zu lang')
        return text
    raise ValueError('unbekannter Typ')


def _zusatzpruefung(daten):
    fehler = {}
    t = daten.get('temperatur', {})
    if t.get('hysterese_sekundaer', 99) < t.get('hysterese_primaer', 0):
        fehler['temperatur.hysterese_sekundaer'] = 'muss mindestens so groß sein wie die Hysterese der Hauptrichtung'
    w = daten.get('wlan', {})
    name, kw = str(w.get('hotspot_name', 'pi-ager')), str(w.get('hotspot_kennwort', '1234567890'))
    if not name.strip() or len(name.encode()) > 32 or any(c in name for c in '\r\n\0'):
        fehler['wlan.hotspot_name'] = '1 bis 32 Zeichen'
    if not 8 <= len(kw) <= 63 or any(c in kw for c in '\r\n\0'):
        fehler['wlan.hotspot_kennwort'] = '8 bis 63 Zeichen'
    g = daten.get('grenzen', {})
    if g.get('temp_min', -99) >= g.get('temp_max', 99):
        fehler['grenzen.temp_max'] = 'muss über der unteren Grenze liegen'
    return fehler


def bereinigen(daten):
    """Schema anwenden: fehlende Werte ergaenzen, vorhandene pruefen. Wirft Fehler."""
    ergebnis = copy.deepcopy(daten) if isinstance(daten, dict) else {}
    fehler = {}
    for g in schema.GRUPPEN:
        quelle = ergebnis.get(g.name) if isinstance(ergebnis.get(g.name), dict) else {}
        ziel = dict(quelle)
        if (g.name == 'sensoren' and 'mithermometer_innen' not in quelle and quelle.get('innen') == 'mithermometer'
                and quelle.get('aussen') != 'mithermometer'):      # bis 1.8.2 gab es nur ein Feld fuer beide Orte
            ziel['mithermometer_innen'] = quelle['mithermometer_innen'] = quelle.get('mithermometer', '')
        for f in g.felder:
            if f.name in quelle:
                try:
                    ziel[f.name] = pruefe_wert(f, quelle[f.name])
                except ValueError as e:
                    fehler[f'{g.name}.{f.name}'] = str(e)
            else:
                ziel[f.name] = schema._standard(f)
        ergebnis[g.name] = ziel
    fehler.update(_zusatzpruefung(ergebnis))
    if fehler:
        raise Fehler(fehler)
    ergebnis['version'] = schema.SCHEMA_VERSION
    return ergebnis


# ------------------------------------------------------------------ Einstellungen
def laden():
    """aktuelle Einstellungen; fehlt die Datei, die Standardwerte"""
    try:
        with open(pfad_einstellungen(), encoding='utf-8') as f:
            daten = json.load(f)
    except FileNotFoundError:
        daten = {}
    try:
        return bereinigen(daten)
    except Fehler:
        # kaputte Einzelwerte: durch Standard ersetzen statt den Schrank stehen zu lassen
        roh = copy.deepcopy(daten)
        for g, f in schema.alle_felder():
            try:
                pruefe_wert(f, roh.get(g.name, {}).get(f.name, f.default))
            except (ValueError, AttributeError):
                roh.setdefault(g.name, {})[f.name] = schema._standard(f)
        return bereinigen(roh)


def speichern(daten):
    sauber = bereinigen(daten)
    with _sperre():
        _schreibe_json(pfad_einstellungen(), sauber)
    return sauber


def aendern(aenderungen):
    """aenderungen = {'gruppe': {'feld': wert}}; nur genannte Felder werden geaendert"""
    with _sperre():
        aktuell = laden()
        for gruppe, werte in aenderungen.items():
            aktuell.setdefault(gruppe, {}).update(werte)
        sauber = bereinigen(aktuell)
        _schreibe_json(pfad_einstellungen(), sauber)
    return sauber


def stand():
    """Aenderungszeitpunkt der Datei (zum Neuladen im Regeldienst)"""
    try:
        return os.stat(pfad_einstellungen()).st_mtime_ns
    except FileNotFoundError:
        return 0


# ------------------------------------------------------------------ Reifetabellen
SCHRITT_FELDER = {
    # name: (min, max); fehlt ein Wert, bleibt er wie im vorigen Schritt. Luftzeiten in Minuten, Dauer in Stunden.
    'modus': (0, 4), 'soll_temperatur': (-2, 30), 'soll_feuchte': (20, 95),
    'umluft_ein': (0, 1440), 'umluft_aus': (0, 1440), 'abluft_ein': (0, 1440), 'abluft_aus': (0, 1440),
    'stunden': (1, 8760),
}


def _pruefe_name(name):
    if not isinstance(name, str) or not NAME_MUSTER.match(name) or name.startswith('.'):
        raise Fehler({'name': 'erlaubt sind Buchstaben, Ziffern, Leerzeichen und _ . ( ) - (max. 40)'})
    return name


def pruefe_tabelle(tabelle):
    fehler = {}
    schritte = tabelle.get('schritte') if isinstance(tabelle, dict) else None
    if not isinstance(schritte, list) or not schritte:
        raise Fehler({'schritte': 'mindestens ein Schritt'})
    sauber = []
    for i, s in enumerate(schritte, 1):
        neu = {}
        for k, (lo, hi) in SCHRITT_FELDER.items():
            v = s.get(k) if isinstance(s, dict) else None
            if v is None or v == '':
                if k == 'stunden':
                    fehler[f'schritt {i}.stunden'] = 'Dauer fehlt'
                continue
            try:
                z = float(str(v).replace(',', '.'))
                if not lo <= z <= hi:
                    raise ValueError
                neu[k] = int(z) if k in ('modus', 'stunden') else z
            except ValueError:
                fehler[f'schritt {i}.{k}'] = f'{lo:g} bis {hi:g}'
        neu['notiz'] = str(s.get('notiz', ''))[:200] if isinstance(s, dict) else ''
        sauber.append(neu)
    if fehler:
        raise Fehler(fehler)
    return {'schritte': sauber, 'beschreibung': str(tabelle.get('beschreibung', ''))[:500]}


def tabellen():
    try:
        namen = [n[:-5] for n in os.listdir(pfad_tabellen()) if n.endswith('.json') and not n.startswith('.')]
    except FileNotFoundError:
        return []
    return sorted(namen, key=str.lower)


def tabelle_laden(name):
    _pruefe_name(name)
    with open(os.path.join(pfad_tabellen(), name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def tabelle_speichern(name, tabelle):
    _pruefe_name(name)
    sauber = pruefe_tabelle(tabelle)
    with _sperre():
        _schreibe_json(os.path.join(pfad_tabellen(), name + '.json'), sauber)
    return sauber


def tabelle_loeschen(name):
    _pruefe_name(name)
    with _sperre():
        os.unlink(os.path.join(pfad_tabellen(), name + '.json'))
