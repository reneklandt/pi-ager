# -*- coding: utf-8 -*-
"""
Schrank-Kalibrierung: misst einmal das Verhalten des Schranks und legt daraus die Startwerte der Automatik fest.

Ablauf je Temperaturstufe (Standard 16, 12, 8, 4 °C, von warm nach kalt):
1. Anfahren: Kuehlen bzw. Heizen, bis die Stufe erreicht ist. Gemessen werden Dauer und Rate (°C/min).
2. Halten: einfache Zweipunktregelung im Band Stufe +/- primaere Hysterese/2, ohne Gelerntes und ohne Kennlinie,
   mit dem Geraet der Hauptrichtung: Kompressor, wenn es aussen waermer ist, sonst Heizung (wie die Regelung).
   Je Takt: Nachlauf nach dem Abschalten (wie weit die Temperatur ueber den Ausschaltpunkt hinauslaeuft),
   Nachlauf nach dem Einschalten (wie weit sie noch in die alte Richtung laeuft), Lauf- und Pausenzeit,
   Aenderungsrate mit laufendem Geraet und in der Pause, groesste tatsaechliche Schwankung (max. Hysterese)
   und die Feuchteaenderung je Takt.
3. Befeuchter (optional): in einer Pause kurz befeuchten (+3 %), danach den Nachlauf (Spitze) messen.
Zum Schluss (optional) ein Heiztest: von der letzten Stufe um 3 °C aufheizen, Nachlauf der Heizung messen.
Zeitgrenze (hoechstdauer) gilt getrennt fuers Anfahren und fuers Halten.

Die Ergebnisse werden Startwerte der lernenden Regelung (temperatur.gelernt je Aussentemperatur-Stufe,
feuchte.gelernt je Solltemperatur-Stufe). Die Werte davor werden aufgehoben und lassen sich zuruecksetzen.
Kuehlen, Heizen und Befeuchten laufen nie gleichzeitig; Kompressorpause und Mindestlaufzeit gelten weiter.
"""
import json
import os
import time

from ..control.feuchte import LERN_GRENZE, stufe_von
from ..control.temperatur import RICHTUNG_ABSTAND, TemperaturRegler
from . import pfade

UMKEHR_T = 0.1        # °C: Nachlauf gilt als beendet, wenn die Temperatur so weit zurueckgeht
UMKEHR_RH = 0.5       # %
BEF_ANSTIEG = 3.0     # %: so weit wird beim Befeuchtertest befeuchtet
BEF_HOECHST = 600     # s Befeuchter hoechstens
NACHLAUF_HOECHST = 1800   # s: laenger wird kein Nachlauf verfolgt
HEIZ_ANSTIEG = 3.0    # °C beim Heiztest
WECHSEL = 0.5         # °C ausserhalb des Bands: Haltegeraet wechseln (Schrank laeuft von selbst in die Gegenrichtung)
WECHSEL_RUHE = 1200   # s: so lange muss das Haltegeraet aus sein, bevor gewechselt wird
WECHSEL_TREND = 600   # s: und die Temperatur muss in dieser Zeit weiter weggelaufen sein


def stufen_lesen(text):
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
    if len(werte) > 8:
        raise ValueError('höchstens 8 Temperaturen')
    return sorted(werte, reverse=True)


def _mittel(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def datei():
    return pfade.datei(pfade.var(), 'kalibrierung.json')


def laden():
    try:
        with open(datei(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _speichern(daten):
    pfad = datei()
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + '.neu'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    os.replace(tmp, pfad)


class SchrankKalibrierung:
    def __init__(self):
        self.aktiv = False
        self.ergebnis = laden()
        self.stufen, self.stufen_erg, self.idx, self.phase = [], [], 0, ''
        self.k = self.h = self.b = False
        self._k_seit = self._k_aus_seit = -1e9

    # ------------------------------------------------------------ Steuerung
    def starten(self, jetzt, p, t, ausloeser='Knopf'):
        self.stufen = stufen_lesen(p['stufen'])
        self.p = dict(p)
        self.aktiv, self.start, self.ausloeser = True, jetzt, ausloeser
        self.stufen_erg, self.idx, self.heiz = [], 0, None
        self.k = self.h = self.b = False
        self._neue_stufe(jetzt, t)

    def abbrechen(self, jetzt, grund='abgebrochen'):
        if not self.aktiv:
            return
        self.aktiv = False
        self.k = self.h = self.b = False
        self.phase = ''
        self._abschliessen()
        self.ergebnis = {'status': 'abgebrochen', 'grund': grund, 'start': self.start, 'ende': jetzt,
                         'ausloeser': self.ausloeser, 'hysterese': self.p['hysterese'], 'stufen': self.stufen_erg,
                         'heiztest': self.heiz, 'uebernommen': False}
        _speichern(self.ergebnis)

    def _neue_stufe(self, jetzt, t):
        self.stufen_erg.append({'soll': self.stufen[self.idx], 'start_t': round(t, 2), 'anfahren_mit': None,
                                'anfahren_min': None, 'anfahren_rate': None, 'geraet': None,
                                'nach_aus': [], 'nach_ein': [], 'lauf_min': [], 'pause_min': [],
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
        if not self.aktiv:
            return False, False, False
        self._pt = pt
        if tuer:
            self._stoerung = True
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
        if self.aktiv and ((self.phase == 'anfahren' and jetzt - self._stufe_start > grenze)
                           or (self.phase == 'halten' and jetzt - self._halten_start > grenze)):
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
                    self._aus_zeit = jetzt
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
                    self._aus_zeit = jetzt
                self._zu_halten(jetzt)
        else:
            self._angekommen(jetzt, t)
            self._zu_halten(jetzt)

    def _angekommen(self, jetzt, t):
        s = self._s
        dauer = (jetzt - self._stufe_start) / 60
        s['anfahren_min'] = round(dauer, 1)
        if dauer > 0.5:
            s['anfahren_rate'] = round(abs(t - s['start_t']) / dauer, 3)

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
            g = neu
        ende = self._beobachten(jetzt, t)
        if ende:
            art, wert, extrem = ende
            if not self._stoerung:
                (s['nach_aus'] if art.endswith('_aus') else s['nach_ein']).append(wert)
            if art.endswith('_aus'):
                self._extrem_aus = (jetzt, extrem)
            else:
                self._extrem_an = (jetzt, extrem)
            self._stoerung = False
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
            if self._aus_zeit is not None:
                s['pause_min'].append(round((jetzt - self._aus_zeit) / 60, 1))
                if self._extrem_aus and jetzt - self._extrem_aus[0] > 60:
                    s['rate_aus'].append(round(abs(t - self._extrem_aus[1]) / ((jetzt - self._extrem_aus[0]) / 60), 4))
            self._an_zeit, self._rh_an = jetzt, rh
            self._beob = (f'{g}_ein', jetzt, t, ein if g == 'kuehlen' else aus)
            self._stoerung = False
        elif war and not jetzt_an:                    # ausgeschaltet
            if self._an_zeit is not None:
                s['lauf_min'].append(round((jetzt - self._an_zeit) / 60, 1))
                if self._extrem_an and jetzt - self._extrem_an[0] > 60:
                    s['rate_an'].append(round(abs(t - self._extrem_an[1]) / ((jetzt - self._extrem_an[0]) / 60), 4))
                if rh is not None and self._rh_an is not None:
                    s['rh_aenderung'].append(round(rh - self._rh_an, 1))
            self._aus_zeit = jetzt
            self._beob = (f'{g}_aus', jetzt, t, aus if g == 'kuehlen' else ein)
            self._stoerung = False
        n = self.p['zyklen']
        if len(s['nach_aus']) >= n and len(s['nach_ein']) >= n and not self._laeuft(g) and self._beob is None:
            if self.p['befeuchter'] and rh is not None:
                self.phase = 'befeuchten'
                self._bef = {'start': jetzt, 'rh0': rh, 'aus': None, 'rh_aus': None, 'spitze': rh}
            else:
                self._stufe_fertig(jetzt, t)

    def _befeuchten(self, jetzt, t, rh, ein, aus, saettigung):
        s, b = self._s, self._bef
        geraet_noetig = (t >= ein) if s['geraet'] == 'kuehlen' else (t <= aus)
        if geraet_noetig or rh is None:              # Temperatur verlangt das Haltegeraet: Test beenden
            self.b = False
            s['status'] = 'fertig (Befeuchtertest abgebrochen)'
            self._stufe_fertig(jetzt, t)
            return
        if b['aus'] is None:
            if b['rh0'] >= saettigung - 2 * BEF_ANSTIEG:
                s['status'] = 'fertig (zu feucht für Befeuchtertest)'
                self._stufe_fertig(jetzt, t)
                return
            self.b = not self.k
            if rh >= b['rh0'] + BEF_ANSTIEG or jetzt - b['start'] >= BEF_HOECHST:
                self.b = False
                b['aus'], b['rh_aus'], b['spitze'] = jetzt, rh, rh
                dauer = (jetzt - b['start']) / 60
                if dauer > 0:
                    s['bef_rate'] = round((rh - b['rh0']) / dauer, 2)
        else:
            b['spitze'] = max(b['spitze'], rh)
            if rh < b['spitze'] - UMKEHR_RH or jetzt - b['aus'] > NACHLAUF_HOECHST:
                s['bef_nachlauf'] = round(max(0.0, b['spitze'] - b['rh_aus']), 1)
                self._stufe_fertig(jetzt, t)

    def _stufe_fertig(self, jetzt, t):
        self.b = False
        self._beob = None
        s = self._s
        if s['status'] == 'läuft':
            s['status'] = 'fertig'
        s['dauer_min'] = round((jetzt - self._stufe_start) / 60, 1)
        self.idx += 1
        if self.idx < len(self.stufen):
            self._neue_stufe(jetzt, t)
        elif self.p['heiztest']:
            self._heiz_ziel = self.stufen[-1] + HEIZ_ANSTIEG
            self.heiz = {'ziel': self._heiz_ziel, 'start_t': round(t, 2), 'dauer_min': None, 'rate': None,
                         'nachlauf': None, 'status': 'läuft'}
            self.phase = 'heiztest'
            self._stufe_start = jetzt
            self.h = False
        else:
            self._fertig(jetzt)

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
        self._abschliessen()
        self.ergebnis = {'status': 'fertig', 'start': self.start, 'ende': jetzt, 'ausloeser': self.ausloeser,
                         'hysterese': self.p['hysterese'], 'stufen': self.stufen_erg, 'heiztest': self.heiz,
                         'uebernommen': False}
        _speichern(self.ergebnis)

    # ------------------------------------------------------------ Uebernahme
    def startwerte(self, h1, h_bef):
        """aus dem Ergebnis die Startwerte fuer die Regler: ({stufe: {...}}, {'bef_aus@x': y})"""
        erg = self.ergebnis or {}
        grenze_t, grenze_f = 0.8 * h1, LERN_GRENZE * h_bef
        temp, sammel, feuchte = {}, {}, {}
        begrenzt = lambda x, g: round(max(-g, min(g, x)), 3)
        for s in erg.get('stufen', []):
            st = TemperaturRegler.stufe(s.get('ta_mittel'), s['soll'])
            g = s.get('geraet') or 'kuehlen'
            for art in ('aus', 'ein'):
                liste = s.get(f'nach_{art}') or []
                if liste:
                    sammel.setdefault((st, f'{g}_{art}'), []).append(sum(liste) / len(liste))
            if s.get('bef_nachlauf') is not None:
                schl = f"bef_aus@{stufe_von(s['soll'])}"
                feuchte[schl] = begrenzt(max(feuchte.get(schl, 0), s['bef_nachlauf']), grenze_f)
        hz = erg.get('heiztest')
        if hz and hz.get('nachlauf') is not None:
            ta = (erg.get('stufen') or [{}])[-1].get('ta_mittel')
            sammel.setdefault((TemperaturRegler.stufe(ta, hz['ziel']), 'heizen_aus'), []).append(hz['nachlauf'])
        for (st, schl), werte in sammel.items():
            temp.setdefault(st, {})[schl] = begrenzt(sum(werte) / len(werte), grenze_t)
        return temp, feuchte

    def uebernehmen(self, temp_regler, feuchte_regler, h1, h_bef):
        if not self.ergebnis or self.ergebnis.get('status') != 'fertig' or self.ergebnis.get('uebernommen'):
            return False
        temp, feuchte = self.startwerte(h1, h_bef)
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
    def info(self, jetzt):
        if not self.aktiv:
            return {'aktiv': False, 'ergebnis': self.ergebnis}
        namen = {'anfahren': 'Anfahren', 'halten': 'Halten', 'befeuchten': 'Befeuchtertest', 'heiztest': 'Heiztest'}
        z = self._heiz_ziel if self.phase == 'heiztest' else self.stufen[self.idx]
        d = {'aktiv': True, 'seit_min': round((jetzt - self.start) / 60), 'phase': self.phase,
             'phase_name': namen.get(self.phase, self.phase), 'stufe': self.idx + 1, 'stufen': len(self.stufen),
             'ziel': z, 'ergebnis': self.ergebnis}
        if self.phase == 'halten':
            s = self._s
            d['takte'] = f"{min(len(s['nach_aus']), len(s['nach_ein']))}/{self.p['zyklen']}"
            d['geraet'] = s['geraet']
        return d
