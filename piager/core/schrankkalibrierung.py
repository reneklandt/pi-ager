# -*- coding: utf-8 -*-
"""
Schrank-Kalibrierung: misst einmal das Verhalten des Schranks und legt daraus die Startwerte der Automatik fest.

Temperaturstufen wie die Kennlinie (Tabelle des Originals, Standard 22, 18, 14, 10, 6, 2 °C) oder eine eigene Liste,
von warm nach kalt. Liegen die meisten Stufen ueber der Aussentemperatur, geht es von kalt nach warm: Die Stufen
nahe am Betrieb kommen zuerst, der Kompressor muss nur einmal herunterkuehlen, und was die Heizung nicht schafft,
steht am Ende. Ablauf je Temperaturstufe:
1. Anfahren: Kuehlen bzw. Heizen, bis die Stufe erreicht ist. Gemessen werden Dauer und Rate (°C/min).
2. Halten: einfache Zweipunktregelung im Band Stufe +/- primaere Hysterese/2, ohne Gelerntes und ohne Kennlinie,
   mit dem Geraet der Hauptrichtung: Kompressor, wenn es aussen waermer ist, sonst Heizung (wie die Regelung).
   Je Takt: Nachlauf nach dem Abschalten (wie weit die Temperatur ueber den Ausschaltpunkt hinauslaeuft),
   Nachlauf nach dem Einschalten (wie weit sie noch in die alte Richtung laeuft), Lauf- und Pausenzeit,
   Aenderungsrate mit laufendem Geraet und in der Pause, groesste tatsaechliche Schwankung (max. Hysterese)
   und die Feuchteaenderung je Takt. Der Nachlauf vom Anfahren (langer Dauerlauf, groesser als beim Takten) und der
   erste Nachlauf nach einem Geraetewechsel stehen im Protokoll, zaehlen aber nicht fuer die Startwerte.
3. Befeuchter (optional): in einer Pause warten, bis die Feuchte ruhig ist, kurz befeuchten (+3 %), danach den
   Nachlauf (Spitze) messen, abzueglich des Anstiegs, der auch ohne Befeuchter lief.
Zum Schluss (optional) ein Heiztest: von der letzten Stufe um 3 °C aufheizen, Nachlauf der Heizung messen. Von kalt
nach warm entfaellt er, wenn die Heizung schon beim Halten gemessen wurde.
Zeitgrenze (hoechstdauer) gilt getrennt fuers Anfahren und fuers Halten.
Kommt der Schrank beim Anfahren nicht mehr weiter (Heizung oder Kompressor schaffen die Temperatur nicht), geht es
von selbst mit der naechsten erreichbaren Temperatur weiter; die Stufe steht als "nicht erreichbar" im Ergebnis.
Haelt der Schrank eine Temperatur ohne Geraet (aussen fast gleich warm), gibt es nichts zu takten: Die Stufe endet
vorzeitig als "hält von selbst", der Befeuchtertest wird vorher noch gemacht.

Die Ergebnisse werden Startwerte der lernenden Regelung (temperatur.gelernt je Aussentemperatur-Stufe,
feuchte.gelernt je Solltemperatur-Stufe). Die Werte davor werden aufgehoben und lassen sich zuruecksetzen.
Kuehlen, Heizen und Befeuchten laufen nie gleichzeitig; Kompressorpause und Mindestlaufzeit gelten weiter.

Unterbrechen: Knopf, Regelung gestoppt, Sensorausfall oder Neustart. Waehrend der Pause regelt der Pi-Ager normal.
Fertige Stufen bleiben erhalten (Datei kalibrierung_lauf.json), beim Fortsetzen wird die angefangene Stufe wiederholt.
Nach Sensorausfall und Neustart geht es von selbst weiter, nach Knopf oder Stopp erst auf Knopfdruck.
Jeder Schritt steht im Protokoll; System bietet es mit der Tabelle als Bericht zum Herunterladen an.
"""
import json
import os
import re
import time

from ..control import kennlinie as kl
from ..control.feuchte import LERN_GRENZE, stufe_von
from ..control.temperatur import RICHTUNG_ABSTAND, TemperaturRegler
from . import pfade

UMKEHR_T = 0.1        # °C: Nachlauf gilt als beendet, wenn die Temperatur so weit zurueckgeht
UMKEHR_RH = 0.5       # %
BEF_ANSTIEG = 3.0     # %: so weit wird beim Befeuchtertest befeuchtet
BEF_HOECHST = 600     # s Befeuchter hoechstens
BEF_RUHE = 600        # s: vor dem Befeuchtertest muss die Feuchte so lange ruhig sein (der Kompressor trocknet, danach
BEF_RUHE_RH = 1.0     # %  steigt sie von selbst wieder - das ist kein Nachlauf des Befeuchters)
NACHLAUF_HOECHST = 1800   # s: laenger wird kein Nachlauf verfolgt
HEIZ_ANSTIEG = 3.0    # °C beim Heiztest
WECHSEL = 0.5         # °C ausserhalb des Bands: Haltegeraet wechseln (Schrank laeuft von selbst in die Gegenrichtung)
WECHSEL_RUHE = 1200   # s: so lange muss das Haltegeraet aus sein, bevor gewechselt wird
WECHSEL_TREND = 600   # s: und die Temperatur muss in dieser Zeit weiter weggelaufen sein
ANFAHR_TREND = 1800   # s: Rate fuers Verlaengern des Anfahrens (bis 2 x Hoechstdauer, wenn das Ziel absehbar ist)


STILLSTAND_AB = 2700  # s: fruehestens so lange nach Beginn des Anfahrens gilt eine Temperatur als nicht erreichbar
STILLSTAND_T = 0.5    # °C: weniger Fortschritt zum Ziel in ANFAHR_TREND ...
STILLSTAND_REST = 3600    # s: ... und bei dieser Rate laenger als das bis zum Ziel
NICHT_ERREICHBAR = 'nicht erreichbar'
RUHE_FENSTER = 3600   # s: so lange muss beim Halten alles aus sein, bevor "hält von selbst" geprueft wird
RUHE_REST = 10800     # s: ... und so lange braeuchte es bei dieser Rate noch bis zum naechsten Schalten
HAELT = 'hält von selbst'
PROTOKOLL_MAX = 400
AUTO_WEITER = ('Sensor ausgefallen', 'Neustart', 'Netzausfall')    # Pausen, nach denen es von selbst weitergeht


def stufen_aus_kennlinie(kennlinie):
    """Temperaturen der Kennlinie (Spalte Solltemperatur) als Stufenliste wie im Original"""
    return ', '.join(f"{float(z['soll']):g}" for z in kennlinie or [])


def aufwaerts(stufen, ta):
    """True, wenn von kalt nach warm gemessen wird: die meisten Stufen muessen gegen eine kaeltere Umgebung geheizt werden"""
    return ta is not None and len(stufen) > 1 and sum(z > ta + RICHTUNG_ABSTAND for z in stufen) * 2 > len(stufen)


def stufen_lesen(text, hoechstens=8):
    """'16, 12, 8, 4' -> [16.0, 12.0, 8.0, 4.0] (absteigend, ohne Doppelte); ValueError bei Unsinn.
    Komma und Semikolon trennen, Nachkommastellen mit Punkt (12.5)."""
    werte = []
    for teil in str(text).replace(';', ',').split(','):
        teil = teil.strip().replace('°C', '').replace('°', '').strip()
        if not teil:
            continue
        try:
            w = float(teil)
        except ValueError:
            raise ValueError(f'„{teil}“ ist keine Temperatur')
        if not -2 <= w <= 30:
            raise ValueError(f'{w:g} °C liegt außerhalb von −2 bis 30 °C')
        if w not in werte:
            werte.append(w)
    if not werte:
        raise ValueError('mindestens eine Temperatur angeben')
    if len(werte) > hoechstens:
        raise ValueError(f'höchstens {hoechstens} Temperaturen')
    return sorted(werte, reverse=True)


def _mittel(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def ausgewertet(s):
    """Kopie einer Stufe mit Mittel der Aussentemperatur und Schwankung (auch waehrend des Laufs)"""
    s = dict(s)
    if 'ta' in s:
        s['ta_mittel'] = _mittel(s.pop('ta') or [])
    if 'hysterese_ist' not in s:
        s['hysterese_ist'] = round(s['t_max'] - s['t_min'], 2) if s.get('t_min') is not None else None
    return s


SPALTEN = (('Temperatur °C', lambda s: s['soll']), ('außen °C', lambda s: s.get('ta_mittel')),
           ('Anfahren mit', lambda s: s.get('anfahren_mit')), ('Anfahren min', lambda s: s.get('anfahren_min')),
           ('Anfahren °C/min', lambda s: s.get('anfahren_rate')), ('gehalten mit', lambda s: s.get('geraet')),
           ('Nachlauf nach Aus °C', lambda s: _mittel(s.get('nach_aus'))),
           ('Nachlauf nach Ein °C', lambda s: _mittel(s.get('nach_ein'))),
           ('Schwankung °C', lambda s: s.get('hysterese_ist')), ('Lauf min', lambda s: _mittel(s.get('lauf_min'))),
           ('Pause min', lambda s: _mittel(s.get('pause_min'))), ('Rate an °C/min', lambda s: _mittel(s.get('rate_an'))),
           ('Rate aus °C/min', lambda s: _mittel(s.get('rate_aus'))),
           ('Feuchte je Takt %', lambda s: _mittel(s.get('rh_aenderung'))),
           ('Nachlauf Anfahren °C', lambda s: s.get('nach_anfahren')),
           ('Befeuchter-Nachlauf %', lambda s: s.get('bef_nachlauf')), ('Dauer min', lambda s: s.get('dauer_min')),
           ('Status', lambda s: s.get('status')))


def _wert(x):
    if x is None:
        return ''
    if isinstance(x, float):
        return f'{x:.3f}'.rstrip('0').rstrip('.').replace('.', ',')
    return str(x)


def bericht_csv(daten):
    """Tabelle je Temperatur (Semikolon, Dezimalkomma - oeffnet direkt in Tabellenkalkulationen)"""
    zeilen = [';'.join(n for n, _ in SPALTEN)]
    for st in daten.get('stufen') or []:
        st = ausgewertet(st)
        zeilen.append(';'.join(_wert(f(st)) for _, f in SPALTEN))
    hz = daten.get('heiztest')
    if hz:
        zeilen.append(';'.join(['Heiztest auf ' + _wert(hz['ziel']), '', 'heizen', _wert(hz.get('dauer_min')),
                                _wert(hz.get('rate')), 'heizen', _wert(hz.get('nachlauf'))] + [''] * 10
                               + [_wert(hz.get('status'))]))
    return '\r\n'.join(zeilen) + '\r\n'


def bericht_text(daten, version='', zeitfmt=None):
    """lesbarer Bericht: Kopf, Tabelle, Startwerte, Protokoll"""
    zf = zeitfmt or (lambda t: time.strftime('%d.%m.%Y %H:%M', time.localtime(t)))
    z = [f'Pi-Ager {version} – Schrank-Kalibrierung'.replace('  ', ' '), '=' * 44, '']
    z.append(f"Status: {daten.get('status', '')}" + (f" ({daten['grund']})" if daten.get('grund') else ''))
    if daten.get('start'):
        z.append(f"Start: {zf(daten['start'])} ({daten.get('ausloeser', '')})")
    if daten.get('ende'):
        z.append(f"Ende: {zf(daten['ende'])}, Dauer {(daten['ende'] - daten['start']) / 3600:.1f} h".replace('.', ',')
                 + (f", davon {daten['pause_min']} min unterbrochen" if daten.get('pause_min') else ''))
    if daten.get('hysterese') is not None:
        z.append(f"Hysterese (Band beim Halten): {_wert(float(daten['hysterese']))} °C")
    z.append('')
    stufen = [ausgewertet(s) for s in daten.get('stufen') or []]
    if stufen:
        kopf = [n for n, _ in SPALTEN]
        tab = [kopf] + [[_wert(f(s)) for _, f in SPALTEN] for s in stufen]
        breite = [max(len(r[i]) for r in tab) for i in range(len(kopf))]
        for r in tab:
            z.append('  '.join(r[i].ljust(breite[i]) for i in range(len(kopf))).rstrip())
        z.append('')
    hz = daten.get('heiztest')
    if hz:
        z.append(f"Heiztest auf {_wert(hz['ziel'])} °C: {_wert(hz.get('dauer_min'))} min, Rate {_wert(hz.get('rate'))} "
                 f"°C/min, Nachlauf {_wert(hz.get('nachlauf'))} °C, {hz.get('status', '')}")
        z.append('')
    sw = daten.get('startwerte')
    if sw:
        z.append('Übernommene Startwerte (Stufe = Abstand außen − innen in K):')
        for st, w in sorted(sw.get('temperatur', {}).items()):
            z.append(f"  {st:>4}: " + ', '.join(f'{k} {_wert(v)} °C' for k, v in sorted(w.items())))
        for k, v in sorted(sw.get('feuchte', {}).items()):
            z.append(f"  {k}: {_wert(v)} %")
        z.append('')
    prot = daten.get('protokoll') or []
    if prot:
        z.append('Protokoll:')
        z += [f"  {zf(e['zeit'])}  {e['text']}" for e in prot]
    return '\n'.join(z) + '\n'


def datei():
    return pfade.datei(pfade.var(), 'kalibrierung.json')


def laden():
    try:
        with open(datei(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def lauf_datei():
    return pfade.datei(pfade.var(), 'kalibrierung_lauf.json')


def _speichern(daten, pfad=None):
    pfad = pfad or datei()
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + '.neu'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    os.replace(tmp, pfad)


class SchrankKalibrierung:
    def __init__(self):
        self.aktiv = self.pausiert = False
        self.pause_grund, self.pause_seit, self.pause_summe = '', None, 0
        self.p, self.start, self.ausloeser, self.heiz = {}, 0, '', None
        self.ergebnis = laden()
        self.stufen, self.stufen_erg, self.idx, self.phase = [], [], 0, ''
        self.protokoll = []
        self.k = self.h = self.b = False
        self._k_seit = self._k_aus_seit = -1e9
        self._heiz_ziel = None
        self.hinweise = []                # Texte fuer die Meldungen, holt der Dienst ab
        self._lauf_laden()

    @property
    def laeuft(self):
        """misst gerade (aktiv und nicht unterbrochen)"""
        return self.aktiv and not self.pausiert

    # ------------------------------------------------------------ Protokoll und Zwischenstand
    def _log(self, jetzt, text):
        text = re.sub(r'(\d)\.(\d)', r'\1,\2', text)          # Dezimalkomma wie in der Oberflaeche
        self.protokoll.append({'zeit': jetzt, 'text': text})
        del self.protokoll[:-PROTOKOLL_MAX]

    def _lauf_speichern(self):
        """fertige Stufen und Stand sichern, damit ein Neustart nichts verliert"""
        fertig = self.stufen_erg if self.phase == 'heiztest' else self.stufen_erg[:self.idx]
        try:
            _speichern({'p': self.p, 'stufen': self.stufen, 'stufen_erg': fertig, 'idx': self.idx,
                        'heiztest': self.phase == 'heiztest', 'start': self.start, 'ausloeser': self.ausloeser,
                        'pausiert': self.pausiert, 'pause_grund': self.pause_grund, 'pause_summe': self.pause_summe,
                        'protokoll': self.protokoll}, lauf_datei())
        except OSError:
            pass

    def _lauf_loeschen(self):
        try:
            os.remove(lauf_datei())
        except OSError:
            pass

    def _lauf_laden(self):
        try:
            with open(lauf_datei(), encoding='utf-8') as f:
                d = json.load(f)
            self.p, self.stufen, self.idx = d['p'], [float(x) for x in d['stufen']], int(d['idx'])
            self.stufen_erg, self.start, self.ausloeser = d['stufen_erg'], d['start'], d['ausloeser']
            self.protokoll, self.pause_summe = d.get('protokoll', []), d.get('pause_summe', 0)
        except (OSError, ValueError, KeyError, TypeError):
            return
        self.aktiv, self.pausiert, self.heiz = True, True, None
        self.phase = 'heiztest' if d.get('heiztest') else 'anfahren'
        self.pause_grund = d['pause_grund'] if d.get('pausiert') else 'Neustart'
        self.pause_seit = None            # Uhrzeit des Dienstes ist hier noch unbekannt

    # ------------------------------------------------------------ Steuerung
    def starten(self, jetzt, p, t, ausloeser='Knopf', ta=None):
        self.stufen = stufen_lesen(p['stufen'], 12)
        kalt_zuerst = aufwaerts(self.stufen, ta)
        if kalt_zuerst:
            self.stufen.reverse()
        self.p = dict(p)
        self.aktiv, self.start, self.ausloeser = True, jetzt, ausloeser
        self.pausiert, self.pause_grund, self.pause_seit, self.pause_summe = False, '', None, 0
        self.stufen_erg, self.idx, self.heiz = [], 0, None
        self.protokoll = []
        self.k = self.h = self.b = False
        self._log(jetzt, f"Start ({ausloeser}): {', '.join(f'{z:g}' for z in self.stufen)} °C, je {p['zyklen']} Takte, "
                         f"Hysterese {p['hysterese']:g} °C, Schrank {t:.1f} °C")
        if kalt_zuerst:
            self._log(jetzt, f'Außen {ta:.1f} °C: gemessen wird von kalt nach warm')
        self._neue_stufe(jetzt, t)
        self._lauf_speichern()

    def pausieren(self, jetzt, grund='unterbrochen'):
        """Messung ruhen lassen; die Regelung uebernimmt. Fertige Stufen bleiben."""
        if not self.aktiv or self.pausiert:
            return False
        self.pausiert, self.pause_grund, self.pause_seit = True, grund, jetzt
        self.k = self.h = self.b = False
        self._beob = None
        was = 'Heiztest' if self.phase == 'heiztest' else f'Stufe {self.idx + 1} ({self.stufen[self.idx]:g} °C)'
        self._log(jetzt, f'Unterbrochen: {grund} – {was} wird beim Fortsetzen wiederholt')
        self._lauf_speichern()
        return True

    def fortsetzen(self, jetzt, t, k_an=False, k_seit=-1e9, k_aus_seit=-1e9):
        """weiter mit der angefangenen Stufe (bzw. dem Heiztest); Kompressorzustand von der Regelung"""
        if not self.aktiv or not self.pausiert:
            return False
        if self.pause_seit is not None:
            self.pause_summe += jetzt - self.pause_seit
        self.pausiert, self.pause_grund, self.pause_seit = False, '', None
        self.k, self.h, self.b = bool(k_an), False, False
        self._k_seit, self._k_aus_seit = k_seit, k_aus_seit
        self._log(jetzt, f'Fortgesetzt bei {t:.1f} °C')
        if self.phase == 'heiztest':
            self._heiztest_starten(jetzt, t)
        else:
            del self.stufen_erg[self.idx:]
            self._neue_stufe(jetzt, t)
        return True

    def abbrechen(self, jetzt, grund='abgebrochen'):
        if not self.aktiv:
            return
        if self.pausiert and self.phase != 'heiztest':
            del self.stufen_erg[self.idx:]          # angefangene Stufe ist verworfen
        self.aktiv = self.pausiert = False
        self.k = self.h = self.b = False
        self.phase = ''
        self._log(jetzt, f'Abgebrochen: {grund}')
        self._abschliessen()
        self.ergebnis = {'status': 'abgebrochen', 'grund': grund, 'start': self.start, 'ende': jetzt,
                         'ausloeser': self.ausloeser, 'hysterese': self.p['hysterese'], 'stufen': self.stufen_erg,
                         'heiztest': self.heiz, 'uebernommen': False, 'pause_min': round(self.pause_summe / 60),
                         'protokoll': self.protokoll}
        _speichern(self.ergebnis)
        self._lauf_loeschen()

    def _neue_stufe(self, jetzt, t):
        self._log(jetzt, f'Stufe {self.idx + 1} von {len(self.stufen)}: {self.stufen[self.idx]:g} °C anfahren '
                         f'(Schrank {t:.1f} °C)')
        self.stufen_erg.append({'soll': self.stufen[self.idx], 'start_t': round(t, 2), 'anfahren_mit': None,
                                'anfahren_min': None, 'anfahren_rate': None, 'geraet': None,
                                'nach_anfahren': None, 'nach_aus': [], 'nach_ein': [], 'lauf_min': [], 'pause_min': [],
                                'rate_an': [], 'rate_aus': [], 'rh_aenderung': [], 't_min': None, 't_max': None,
                                'bef_nachlauf': None, 'bef_rate': None, 'ta': [], 'status': 'läuft'})
        self.phase = 'anfahren'
        self._stufe_start = self._halten_start = jetzt
        self._beob = None                 # (art, start, extrem, bezug)
        self._an_zeit = self._aus_zeit = None
        self._extrem_an = self._extrem_aus = None    # (zeit, temperatur) am Ende des Nachlaufs
        self._stoerung = False
        self._bef = None
        self._verlauf = []                # (zeit, t) der letzten WECHSEL_TREND Sekunden
        self._anf_verlauf = []            # (zeit, t) der letzten ANFAHR_TREND Sekunden beim Anfahren
        self._ruhe = []                   # (zeit, t) beim Halten, seit alles aus ist (hoechstens RUHE_FENSTER)
        self._nach_wechsel = 0            # so viele Nachlaeufe zaehlen noch nicht (Geraetewechsel)
        self._schwankung_neu = False
        self._vom_anfahren = False        # laufende Nachlaufmessung gehoert noch zum Anfahren
        self._verlaengert = self._halten_laenger = False

    @property
    def _s(self):
        return self.stufen_erg[-1]

    def _band(self):
        z = self._heiz_ziel if self.phase == 'heiztest' else self.stufen[self.idx]
        h = self.p['hysterese']
        return z, z + h / 2.0, z - h / 2.0

    def _kompressor(self, jetzt, an):
        """Kompressorschutz wie in der Regelung"""
        if an and not self.k:
            if jetzt - self._k_aus_seit < self._pt['kompressor_pause']:
                return False
            self._k_seit = jetzt
        elif not an and self.k:
            if jetzt - self._k_seit < self._pt['kompressor_mindestlauf']:
                return True
            self._k_aus_seit = jetzt
        return an

    def _setze(self, jetzt, geraet, an):
        if geraet == 'kuehlen':
            self.k = self._kompressor(jetzt, an)
            return self.k
        self.h = an and not self.k
        return self.h

    def _laeuft(self, geraet):
        return self.k if geraet == 'kuehlen' else self.h

    # ------------------------------------------------------------ Nachlauf
    def _beobachten(self, jetzt, t):
        """laufende Nachlaufmessung; liefert (art, wert, extrem) wenn beendet"""
        if not self._beob:
            return None
        art, start, extrem, bezug = self._beob
        if art in ('kuehlen_aus', 'heizen_ein'):      # Temperatur faellt weiter
            extrem = min(extrem, t)
            fertig, wert = t > extrem + UMKEHR_T, bezug - extrem
        else:                                         # kuehlen_ein, heizen_aus: Temperatur steigt weiter
            extrem = max(extrem, t)
            fertig, wert = t < extrem - UMKEHR_T, extrem - bezug
        self._beob = (art, start, extrem, bezug)
        if fertig or jetzt - start > NACHLAUF_HOECHST:
            self._beob = None
            return art, round(max(0.0, wert), 3), extrem
        return None

    # ------------------------------------------------------------ Zyklus
    def schritt(self, jetzt, t, rh, ta, pt, saettigung, tuer=False):
        """liefert (kuehlen, heizen, befeuchten); beendet sich selbst"""
        if not self.aktiv or self.pausiert:
            return False, False, False
        self._pt = pt
        if tuer:
            self._stoerung = True
            self._anf_verlauf = []        # offene Tuer: Stillstand beim Anfahren neu beurteilen
            self._ruhe = []
        z, ein, aus = self._band()
        if ta is not None and self.phase != 'heiztest':
            self._s['ta'] = (self._s['ta'] + [ta])[-200:]
        if self.phase == 'anfahren':
            self._anfahren(jetzt, t, ta, z, ein, aus)
        elif self.phase == 'halten':
            self._halten(jetzt, t, rh, ein, aus)
        elif self.phase == 'befeuchten':
            self._befeuchten(jetzt, t, rh, ein, aus, saettigung)
        elif self.phase == 'heiztest':
            self._heiztest(jetzt, t)
        grenze = self.p['hoechstdauer'] * 60
        if self.phase == 'anfahren':
            self._anf_verlauf = [v for v in self._anf_verlauf if v[0] >= jetzt - ANFAHR_TREND] + [(jetzt, t)]
            if self._stillstand(jetzt, t):
                self._s['status'] = NICHT_ERREICHBAR
                self._unerreichbar(jetzt, t)
                return self.k, self.h, self.b
        if self.aktiv and ((self.phase == 'anfahren' and jetzt - self._stufe_start > grenze
                            and not self._anfahren_verlaengern(jetzt, t, grenze))
                           or (self.phase == 'halten' and jetzt - self._halten_start > grenze
                               and not self._halten_verlaengern(jetzt, grenze))):
            self._s['status'] = 'Zeitlimit'
            self._stufe_fertig(jetzt, t)
        if self.aktiv and self.phase == 'heiztest' and jetzt - self._stufe_start > grenze:
            self.heiz['status'] = 'Zeitlimit'
            self._fertig(jetzt)
        return self.k, self.h, self.b

    def _anfahren(self, jetzt, t, ta, z, ein, aus):
        s = self._s
        if s['anfahren_mit'] is None:
            s['anfahren_mit'] = 'kuehlen' if t > ein else ('heizen' if t < aus else 'nichts')
            # Haltegeraet wie die Hauptrichtung der Regelung: aussen kaelter -> Heizung
            s['geraet'] = 'heizen' if (ta is not None and ta < z - RICHTUNG_ABSTAND) else 'kuehlen'
        mit = s['anfahren_mit']
        if mit == 'kuehlen':
            self.h = False
            ziel = aus if s['geraet'] == 'kuehlen' else z
            self._setze(jetzt, 'kuehlen', t > ziel)
            if t <= ziel and not self.k:
                self._angekommen(jetzt, t)
                if s['geraet'] == 'kuehlen':
                    self._beob = ('kuehlen_aus', jetzt, t, aus)
                    self._aus_zeit, self._vom_anfahren = jetzt, True
                else:
                    self._nach_wechsel = 2       # der Kompressor-Nachlauf steckt im ersten Takt der Heizung
                self._zu_halten(jetzt)
        elif mit == 'heizen':
            self._setze(jetzt, 'kuehlen', False)
            ziel = ein if s['geraet'] == 'heizen' else z
            self._setze(jetzt, 'heizen', t < ziel)
            if t >= ziel:
                self.h = False
                self._angekommen(jetzt, t)
                if s['geraet'] == 'heizen':
                    self._beob = ('heizen_aus', jetzt, t, ein)
                    self._aus_zeit, self._vom_anfahren = jetzt, True
                else:
                    self._nach_wechsel = 2
                self._zu_halten(jetzt)
        else:
            # nach einer Unterbrechung kann der Kompressor gerade erst ausgegangen sein
            self._nach_wechsel = 2 if s['geraet'] == 'heizen' and jetzt - self._k_aus_seit < NACHLAUF_HOECHST else 0
            self._angekommen(jetzt, t)
            self._zu_halten(jetzt)

    def _anfahr_ziel(self):
        s = self._s
        z, ein, aus = self._band()
        return (aus if s['geraet'] == 'kuehlen' else z) if s['anfahren_mit'] == 'kuehlen' else \
            (ein if s['geraet'] == 'heizen' else z)

    def _stillstand(self, jetzt, t):
        """True, wenn die Temperatur beim Anfahren praktisch nicht mehr naeher ans Ziel kommt"""
        mit = self._s['anfahren_mit']
        dt = jetzt - self._anf_verlauf[0][0]
        if mit not in ('kuehlen', 'heizen') or jetzt - self._stufe_start < STILLSTAND_AB or dt < ANFAHR_TREND * 0.9:
            return False
        weg = (t - self._anf_verlauf[0][1]) * (1 if mit == 'heizen' else -1)
        rest = abs(t - self._anfahr_ziel())
        return weg < STILLSTAND_T and (weg <= 0 or rest / (weg / dt) > STILLSTAND_REST)

    def _unerreichbar(self, jetzt, t):
        """Stufe beenden und weitere Stufen auslassen, die mit demselben Geraet noch weiter weg liegen"""
        s, h2 = self._s, self.p['hysterese'] / 2.0
        mit, ta = s['anfahren_mit'], (s['ta'] or [None])[-1]
        geraet = 'Heizung' if mit == 'heizen' else 'Kompressor'
        self.k = self._kompressor(jetzt, False)
        self.h = False

        def zu_weit(z):
            if mit == 'heizen':           # wird z mit der Heizung gehalten, muss auch der Ausschaltpunkt erreichbar sein
                return t < (z + h2 if ta is not None and ta < z - RICHTUNG_ABSTAND else z - h2)
            return t > (z + h2 if ta is not None and ta < z - RICHTUNG_ABSTAND else z - h2)
        weg = []
        while self.idx + 1 + len(weg) < len(self.stufen) and zu_weit(self.stufen[self.idx + 1 + len(weg)]):
            weg.append(self.stufen[self.idx + 1 + len(weg)])
        text = f"{s['soll']:g} °C nicht erreichbar: {geraet} kommt nicht über {t:.1f} °C hinaus" if mit == 'heizen' else \
            f"{s['soll']:g} °C nicht erreichbar: {geraet} kommt nicht unter {t:.1f} °C"
        if weg:
            text += f", auch {', '.join(f'{z:g}' for z in weg)} °C ausgelassen"
        self._log(jetzt, text)
        self.hinweise.append('Kalibrierung: ' + re.sub(r'(\d)\.(\d)', r'\1,\2', text))
        s['dauer_min'] = round((jetzt - self._stufe_start) / 60, 1)
        leer = {k: ([] if isinstance(v, list) else None) for k, v in s.items()}
        for z in weg:
            self.stufen_erg.append(dict(leer, soll=z, start_t=round(t, 2), status=NICHT_ERREICHBAR, dauer_min=0,
                                        **{k: [] for k in ('nach_aus', 'nach_ein', 'lauf_min', 'pause_min', 'rate_an',
                                                           'rate_aus', 'rh_aenderung', 'ta')}))
            self.idx += 1
        self._stufe_fertig(jetzt, t, still=True)

    def _anfahren_verlaengern(self, jetzt, t, grenze):
        """Zeitlimit beim Anfahren bis 2 x verlaengern, wenn das Ziel bei der Rate der letzten 30 min erreichbar ist"""
        s = self._s
        ziel = self._anfahr_ziel()
        dt = jetzt - self._anf_verlauf[0][0]
        if s['anfahren_mit'] not in ('kuehlen', 'heizen') or dt < ANFAHR_TREND * 0.8:
            return False
        schritt = t - self._anf_verlauf[0][1]
        rate = -schritt / dt if s['anfahren_mit'] == 'kuehlen' else schritt / dt   # °C/s zum Ziel hin
        rest = abs(t - ziel)
        moeglich = rate > 0 and jetzt - self._stufe_start + rest / rate <= 2 * grenze
        if moeglich and not self._verlaengert:
            self._verlaengert = True
            self._log(jetzt, f'Zeitlimit beim Anfahren verlängert: noch {rest:.1f} °C, etwa {rest / rate / 60:.0f} min')
        return moeglich

    def _halten_verlaengern(self, jetzt, grenze):
        """Zeitlimit beim Halten bis 2 x verlaengern, solange noch keine zwei gewerteten Takte da sind"""
        if min(len(self._s['nach_aus']), len(self._s['nach_ein'])) >= 2 or jetzt - self._halten_start > 2 * grenze:
            return False
        if not self._halten_laenger:
            self._halten_laenger = True
            self._log(jetzt, 'Zeitlimit beim Halten verlängert: noch keine zwei gewerteten Takte')
        return True

    def _angekommen(self, jetzt, t):
        s = self._s
        dauer = (jetzt - self._stufe_start) / 60
        s['anfahren_min'] = round(dauer, 1)
        if dauer > 0.5:
            s['anfahren_rate'] = round(abs(t - s['start_t']) / dauer, 3)
        mit = {'kuehlen': 'Kompressor', 'heizen': 'Heizung'}
        self._log(jetzt, f"erreicht nach {dauer:.1f} min ({mit.get(s['anfahren_mit'], 'ohne Gerät')}"
                         + (f", {s['anfahren_rate']:.3f} °C/min" if s['anfahren_rate'] else '')
                         + f"), halten mit {mit.get(s['geraet'], s['geraet'])}")

    def _zu_halten(self, jetzt):
        self.phase = 'halten'
        self._halten_start = jetzt

    def _halten(self, jetzt, t, rh, ein, aus):
        s = self._s
        g = s['geraet']
        s['t_min'] = t if s['t_min'] is None else min(s['t_min'], t)
        s['t_max'] = t if s['t_max'] is None else max(s['t_max'], t)
        self._verlauf = [v for v in self._verlauf if v[0] >= jetzt - WECHSEL_TREND] + [(jetzt, t)]
        # Laeuft der Schrank im Halten von selbst in die Gegenrichtung (nicht nur Nachlauf des eigenen Geraets),
        # wird das andere Geraet gebraucht - hoechstens ein Wechsel je Stufe
        ruhig = (self._beob is None and not self._laeuft(g) and 'wechsel' not in s
                 and jetzt - max(self._aus_zeit or self._halten_start, self._halten_start) >= WECHSEL_RUHE
                 and jetzt - self._verlauf[0][0] >= WECHSEL_TREND * 0.9)
        weg = t - self._verlauf[0][1]
        if ruhig and ((g == 'kuehlen' and t < aus - WECHSEL and weg < -0.1)
                      or (g == 'heizen' and t > ein + WECHSEL and weg > 0.1)):
            neu = 'heizen' if g == 'kuehlen' else 'kuehlen'
            s.update(geraet=neu, nach_aus=[], nach_ein=[], lauf_min=[], pause_min=[], rate_an=[], rate_aus=[],
                     rh_aenderung=[], t_min=t, t_max=t, wechsel=f'{g} → {neu}')
            self._beob, self._an_zeit, self._aus_zeit = None, None, None
            self._extrem_an = self._extrem_aus = None
            self._halten_start = jetzt
            self._nach_wechsel = 1                   # erster Nachlauf danach ist Drift, nicht das Geraet
            self._log(jetzt, f'Schrank läuft von selbst weg ({t:.1f} °C): halten jetzt mit '
                             f"{'Heizung' if neu == 'heizen' else 'Kompressor'}")
            g = neu
        ende = self._beobachten(jetzt, t)
        if ende:
            art, wert, extrem = ende
            if self._vom_anfahren or self._nach_wechsel:
                self._schwankung_neu = True          # Schwankung erst ab dem ersten gewerteten Takt
            if self._vom_anfahren:
                s['nach_anfahren'] = wert
                self._log(jetzt, f'Nachlauf vom Anfahren: {wert:.2f} °C, nicht gewertet (langer Lauf)')
            elif self._nach_wechsel:
                self._nach_wechsel -= 1
                self._log(jetzt, f"Nachlauf nach {'Aus' if art.endswith('_aus') else 'Ein'} {wert:.2f} °C "
                                 f"nicht gewertet (erster Takt nach Gerätewechsel)")
            elif not self._stoerung:
                (s['nach_aus'] if art.endswith('_aus') else s['nach_ein']).append(wert)
                self._log(jetzt, f"Nachlauf nach {'Aus' if art.endswith('_aus') else 'Ein'}: {wert:.2f} °C")
            else:
                self._log(jetzt, f"Nachlauf nach {'Aus' if art.endswith('_aus') else 'Ein'} {wert:.2f} °C "
                                 f"nicht gewertet (Tür offen)")
            if art.endswith('_aus'):
                self._extrem_aus = (jetzt, extrem)
            else:
                self._extrem_an = (jetzt, extrem)
            self._stoerung = self._vom_anfahren = False
        # Zweipunktregelung mit dem Haltegeraet
        war = self._laeuft(g)
        soll_an = (t >= ein) if g == 'kuehlen' else (t <= aus)
        soll_aus = (t <= aus) if g == 'kuehlen' else (t >= ein)
        if not war and soll_an:
            self._setze(jetzt, g, True)
        elif war and soll_aus:
            self._setze(jetzt, g, False)
        jetzt_an = self._laeuft(g)
        if jetzt_an and not war:                      # eingeschaltet
            if self._schwankung_neu:
                s['t_min'] = s['t_max'] = t
                self._schwankung_neu = False
            if self._aus_zeit is not None:
                s['pause_min'].append(round((jetzt - self._aus_zeit) / 60, 1))
                self._log(jetzt, f"{'Kompressor' if g == 'kuehlen' else 'Heizung'} ein bei {t:.1f} °C "
                                 f"nach {s['pause_min'][-1]:.1f} min Pause")
                if self._extrem_aus and jetzt - self._extrem_aus[0] > 60:
                    s['rate_aus'].append(round(abs(t - self._extrem_aus[1]) / ((jetzt - self._extrem_aus[0]) / 60), 4))
            self._an_zeit, self._rh_an = jetzt, rh
            self._beob = (f'{g}_ein', jetzt, t, ein if g == 'kuehlen' else aus)
            self._stoerung = self._vom_anfahren = False
        elif war and not jetzt_an:                    # ausgeschaltet
            if self._an_zeit is not None:
                s['lauf_min'].append(round((jetzt - self._an_zeit) / 60, 1))
                self._log(jetzt, f"{'Kompressor' if g == 'kuehlen' else 'Heizung'} aus bei {t:.1f} °C "
                                 f"nach {s['lauf_min'][-1]:.1f} min")
                if self._extrem_an and jetzt - self._extrem_an[0] > 60:
                    s['rate_an'].append(round(abs(t - self._extrem_an[1]) / ((jetzt - self._extrem_an[0]) / 60), 4))
                if rh is not None and self._rh_an is not None:
                    s['rh_aenderung'].append(round(rh - self._rh_an, 1))
            self._aus_zeit = jetzt
            self._beob = (f'{g}_aus', jetzt, t, aus if g == 'kuehlen' else ein)
            self._stoerung = False
        n = self.p['zyklen']
        fertig = len(s['nach_aus']) >= n and len(s['nach_ein']) >= n and not self._laeuft(g) and self._beob is None
        if not fertig and self._haelt_von_selbst(jetzt, t, ein, aus):
            s['haelt'] = fertig = True
            text = f"{s['soll']:g} °C hält der Schrank von selbst (Schrank {t:.1f} °C"
            text += f", außen {s['ta'][-1]:.1f} °C)" if s['ta'] else ')'
            self._log(jetzt, text)
            self.hinweise.append('Kalibrierung: ' + re.sub(r'(\d)\.(\d)', r'\1,\2', text))
        if fertig:
            if self.p['befeuchter'] and rh is not None:
                self.phase = 'befeuchten'
                self._bef = {'start': None, 'rh0': rh, 'aus': None, 'rh_aus': None, 'spitze': rh, 'vor': [], 'drift': 0.0}
            else:
                self._stufe_fertig(jetzt, t)

    def _haelt_von_selbst(self, jetzt, t, ein, aus):
        """True, wenn seit RUHE_FENSTER alles aus ist und auf absehbare Zeit auch nichts schalten wird"""
        s = self._s
        if self.k or self.h or self._beob is not None:
            self._ruhe = []
            return False
        self._ruhe = [v for v in self._ruhe if v[0] >= jetzt - RUHE_FENSTER] + [(jetzt, t)]
        dt = jetzt - self._ruhe[0][0]
        if dt < RUHE_FENSTER * 0.95 or not aus < t < ein:
            return False
        rate = (t - self._ruhe[0][1]) / dt                       # °C/s, positiv = waermer
        # Schaltpunkt des Haltegeraets, in der Gegenrichtung der Punkt fuer den Geraetewechsel (einmal je Stufe)
        if s['geraet'] == 'kuehlen':
            oben, unten = ein, None if 'wechsel' in s else aus - WECHSEL
        else:
            oben, unten = None if 'wechsel' in s else ein + WECHSEL, aus
        # ohne Geraet laeuft der Schrank auf die Aussentemperatur zu: liegt sie zwischen den Punkten, schaltet nie etwas
        ta = s['ta'][-1] if s['ta'] else None
        if ta is not None and (oben is None or ta < oben) and (unten is None or ta > unten):
            return True
        ziel = oben if rate > 0 else unten
        return ziel is None or abs(rate) < 1e-7 or (ziel - t) / rate > RUHE_REST

    def _befeuchten(self, jetzt, t, rh, ein, aus, saettigung):
        s, b = self._s, self._bef
        geraet_noetig = (t >= ein) if s['geraet'] == 'kuehlen' else (t <= aus)
        if geraet_noetig or rh is None:              # Temperatur verlangt das Haltegeraet: Test beenden
            self.b = False
            s['status'] = 'fertig (Befeuchtertest abgebrochen)'
            self._stufe_fertig(jetzt, t)
            return
        if b['start'] is None:                       # warten, bis die Feuchte von selbst zur Ruhe kommt
            b['vor'] = [v for v in b['vor'] if v[0] >= jetzt - BEF_RUHE] + [(jetzt, rh)]
            dt = jetzt - b['vor'][0][0]
            if rh < saettigung - 2 * BEF_ANSTIEG and (dt < BEF_RUHE * 0.95 or abs(rh - b['vor'][0][1]) > BEF_RUHE_RH):
                return
            b.update(start=jetzt, rh0=rh, drift=(rh - b['vor'][0][1]) / dt if dt else 0.0)
            self._log(jetzt, f'Befeuchtertest ab {rh:.0f} %')
        if b['aus'] is None:
            if b['rh0'] >= saettigung - 2 * BEF_ANSTIEG:
                s['status'] = 'fertig (zu feucht für Befeuchtertest)'
                self._stufe_fertig(jetzt, t)
                return
            self.b = not self.k
            if rh >= b['rh0'] + BEF_ANSTIEG or jetzt - b['start'] >= BEF_HOECHST:
                self.b = False
                b['aus'], b['rh_aus'], b['spitze'], b['spitze_zeit'] = jetzt, rh, rh, jetzt
                dauer = (jetzt - b['start']) / 60
                if dauer > 0:
                    s['bef_rate'] = round((rh - b['rh0']) / dauer, 2)
        else:
            if rh > b['spitze']:
                b['spitze'], b['spitze_zeit'] = rh, jetzt
            if rh < b['spitze'] - UMKEHR_RH or jetzt - b['aus'] > NACHLAUF_HOECHST:
                s['bef_nachlauf'] = round(max(0.0, b['spitze'] - b['rh_aus']
                                                  - max(0.0, b['drift']) * (b['spitze_zeit'] - b['aus'])), 1)
                self._log(jetzt, f"Befeuchter-Nachlauf {s['bef_nachlauf']:.1f} %")
                self._stufe_fertig(jetzt, t)

    def _stufe_fertig(self, jetzt, t, still=False):
        self.b = False
        self._beob = None
        s = self._s
        if s.pop('haelt', False):
            s['status'] = HAELT
        elif s['status'] == 'läuft':
            s['status'] = 'fertig'
        if not still:                     # nicht erreichbare Stufen sind schon eingetragen und protokolliert
            s['dauer_min'] = round((jetzt - self._stufe_start) / 60, 1)
            schw = f", Schwankung {s['t_max'] - s['t_min']:.2f} °C" if s['t_min'] is not None else ''
            self._log(jetzt, f"Stufe {s['soll']:g} °C {s['status']} nach {s['dauer_min']:.0f} min{schw}")
        self.idx += 1
        if self.idx < len(self.stufen):
            self._lauf_speichern()
            self._neue_stufe(jetzt, t)
        elif self.p['heiztest'] and not self._heizung_gemessen():
            self.phase = 'heiztest'
            self._lauf_speichern()
            self._heiztest_starten(jetzt, t)
        else:
            self._fertig(jetzt)

    def _heizung_gemessen(self):
        """von kalt nach warm hat die Heizung schon beim Halten getaktet, dann ist der Heiztest ueberfluessig"""
        return self.stufen[0] < self.stufen[-1] and any(s.get('geraet') == 'heizen' and s.get('nach_aus')
                                                        for s in self.stufen_erg)

    def _heiztest_starten(self, jetzt, t):
        # von kalt nach warm waere die letzte Stufe + 3 °C oft nicht erreichbar: vom jetzigen Stand aus
        self._heiz_ziel = (round(t, 1) if self.stufen[0] < self.stufen[-1] else self.stufen[-1]) + HEIZ_ANSTIEG
        self.heiz = {'ziel': self._heiz_ziel, 'start_t': round(t, 2), 'dauer_min': None, 'rate': None,
                     'nachlauf': None, 'status': 'läuft'}
        self.phase = 'heiztest'
        self._stufe_start = jetzt
        self._beob = None
        self.h = False
        self._log(jetzt, f'Heiztest: von {t:.1f} auf {self._heiz_ziel:g} °C')

    def _heiztest(self, jetzt, t):
        hz = self.heiz
        self._setze(jetzt, 'kuehlen', False)
        if hz['dauer_min'] is None:
            self._setze(jetzt, 'heizen', t < self._heiz_ziel)
            if t >= self._heiz_ziel:
                self.h = False
                d = (jetzt - self._stufe_start) / 60
                hz['dauer_min'] = round(d, 1)
                hz['rate'] = round((t - hz['start_t']) / d, 3) if d > 0.5 else None
                self._beob = ('heizen_aus', jetzt, t, self._heiz_ziel)
        else:
            self.h = False
            ende = self._beobachten(jetzt, t)
            if ende:
                hz['nachlauf'] = ende[1]
                hz['status'] = 'fertig'
                self._log(jetzt, f"Heiztest: {hz['dauer_min']:.1f} min, Nachlauf {hz['nachlauf']:.2f} °C")
                self._fertig(jetzt)

    def _abschliessen(self):
        for s in self.stufen_erg:
            if 'ta' in s:
                s['ta_mittel'] = _mittel(s.pop('ta') or [])
            s['hysterese_ist'] = round(s['t_max'] - s['t_min'], 2) if s['t_min'] is not None else None

    def _fertig(self, jetzt):
        self.aktiv = False
        self.k = self.h = self.b = False
        self.phase = ''
        self._log(jetzt, f'Fertig nach {(jetzt - self.start) / 3600:.1f} h'
                         + (f' (davon {self.pause_summe / 3600:.1f} h unterbrochen)' if self.pause_summe else ''))
        self._abschliessen()
        self.ergebnis = {'status': 'fertig', 'start': self.start, 'ende': jetzt, 'ausloeser': self.ausloeser,
                         'hysterese': self.p['hysterese'], 'stufen': self.stufen_erg, 'heiztest': self.heiz,
                         'uebernommen': False, 'pause_min': round(self.pause_summe / 60), 'protokoll': self.protokoll}
        _speichern(self.ergebnis)
        self._lauf_loeschen()

    # ------------------------------------------------------------ Uebernahme
    def startwerte(self, h1, h_bef, kennlinie=None):
        """aus dem Ergebnis die Startwerte fuer die Regler: ({stufe: {...}}, {'bef_aus@x': y}).
        kennlinie: Versatz nach Solltemperatur. Sie verschiebt Ein- und Ausschaltpunkt schon um einen festen Betrag;
        das Gelernte kommt obendrauf und darf deshalb nur den Rest ausgleichen."""
        erg = self.ergebnis or {}
        grenze_t, grenze_f = 0.8 * h1, LERN_GRENZE * h_bef
        temp, sammel, feuchte = {}, {}, {}
        begrenzt = lambda x, g: round(max(-g, min(g, x)), 3)

        def rest(schluessel, nachlauf, soll):
            geraet, art = schluessel.split('_')
            v = kl.wert(kennlinie, soll, geraet) if kennlinie else 0.0
            # kuehlen: ein = oben - x + v, aus = unten + x + v; heizen: ein = unten + x + v, aus = oben - x + v
            return nachlauf + v if (geraet, art) in (('kuehlen', 'ein'), ('heizen', 'aus')) else nachlauf - v
        for s in erg.get('stufen', []):
            st = TemperaturRegler.stufe(s.get('ta_mittel'), s['soll'])
            g = s.get('geraet') or 'kuehlen'
            for art in ('aus', 'ein'):
                liste = s.get(f'nach_{art}') or []
                if liste:
                    sammel.setdefault((st, f'{g}_{art}'), []).append(
                        rest(f'{g}_{art}', sum(liste) / len(liste), s['soll']))
            if s.get('bef_nachlauf') is not None:
                schl = f"bef_aus@{stufe_von(s['soll'])}"
                feuchte[schl] = begrenzt(max(feuchte.get(schl, 0), s['bef_nachlauf']), grenze_f)
        hz = erg.get('heiztest')
        if hz and hz.get('nachlauf') is not None:
            ta = (erg.get('stufen') or [{}])[-1].get('ta_mittel')
            sammel.setdefault((TemperaturRegler.stufe(ta, hz['ziel']), 'heizen_aus'), []).append(
                rest('heizen_aus', hz['nachlauf'], hz['ziel']))
        for (st, schl), werte in sammel.items():
            temp.setdefault(st, {})[schl] = begrenzt(sum(werte) / len(werte), grenze_t)
        return temp, feuchte

    def uebernehmen(self, temp_regler, feuchte_regler, h1, h_bef, kennlinie=None):
        if not self.ergebnis or self.ergebnis.get('status') != 'fertig' or self.ergebnis.get('uebernommen'):
            return False
        temp, feuchte = self.startwerte(h1, h_bef, kennlinie)
        self.ergebnis['vorher'] = {'temperatur': json.loads(json.dumps(temp_regler.gelernt)),
                                   'feuchte': dict(feuchte_regler.gelernt)}
        for st, werte in temp.items():
            temp_regler.gelernt.setdefault(st, {}).update(werte)
        feuchte_regler.gelernt.update(feuchte)
        self.ergebnis.update(uebernommen=True, startwerte={'temperatur': temp, 'feuchte': feuchte},
                             uebernommen_zeit=time.time())
        _speichern(self.ergebnis)
        return True

    def rueckgaengig(self, temp_regler, feuchte_regler):
        v = (self.ergebnis or {}).get('vorher')
        if not v:
            return False
        temp_regler.gelernt.clear()
        temp_regler.gelernt.update(v['temperatur'])
        feuchte_regler.gelernt.clear()
        feuchte_regler.gelernt.update(v['feuchte'])
        self.ergebnis['uebernommen'] = False
        del self.ergebnis['vorher']
        _speichern(self.ergebnis)
        return True

    # ------------------------------------------------------------ Anzeige
    def _ergebnis_kurz(self):
        """Ergebnis fuer zustand.json ohne Protokoll und Vorher-Stand (die stehen in kalibrierung.json)"""
        if not self.ergebnis:
            return self.ergebnis
        return {k: v for k, v in self.ergebnis.items() if k not in ('protokoll', 'vorher')}

    def info(self, jetzt):
        if not self.aktiv:
            return {'aktiv': False, 'ergebnis': self._ergebnis_kurz()}
        namen = {'anfahren': 'Anfahren', 'halten': 'Halten', 'befeuchten': 'Befeuchtertest', 'heiztest': 'Heiztest'}
        z = (self._heiz_ziel or self.stufen[-1] + HEIZ_ANSTIEG) if self.phase == 'heiztest' else self.stufen[self.idx]
        d = {'aktiv': True, 'seit_min': round((jetzt - self.start) / 60), 'phase': self.phase,
             'phase_name': namen.get(self.phase, self.phase), 'stufe': self.idx + 1, 'stufen': len(self.stufen),
             'ziel': z, 'ergebnis': self._ergebnis_kurz(), 'pausiert': self.pausiert, 'pause_grund': self.pause_grund,
             'temperaturen': self.stufen, 'protokoll': self.protokoll[-80:], 'protokoll_alle': len(self.protokoll),
             'fertige': [ausgewertet(x) for x in
                         (self.stufen_erg if self.phase == 'heiztest' else self.stufen_erg[:self.idx])],
             'start': self.start, 'ausloeser': self.ausloeser, 'hysterese': self.p.get('hysterese')}
        if self.pausiert:
            d['phase_name'] = 'Unterbrochen'
            return d
        if self.phase == 'halten':
            s = self._s
            d['takte'] = f"{min(len(s['nach_aus']), len(s['nach_ein']))}/{self.p['zyklen']}"
            d['geraet'] = s['geraet']
        return d
