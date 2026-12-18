# -*- coding: utf-8 -*-
"""
Feuchteregelung (neu) - reine Rechenlogik ohne Hardware.

- Befeuchter und Entfeuchtung (Abluft/Entfeuchter) haben getrennte Baender wie im Original.
  Sie laufen nie gleichzeitig. Ueberlappen die Baender, hat das naeher am Sollwert liegende Vorrang
  (bei Gleichstand der Befeuchter, wie im Original).
- Obergrenze ist die maximal erreichbare Feuchte (Saettigung - 1 %).
- Waehrend der Kompressor laeuft und fuer die Sperrzeit danach bleibt der Befeuchter aus.
  Beim Kuehlen faellt die Feuchte kurz, danach steigt sie von selbst wieder.
- Lernen: Ein Ultraschallbefeuchter "laeuft nach" (Nebel im Schrank). Gemessen wird, wie weit
  die Feuchte nach dem Abschalten noch steigt; der Abschaltpunkt wird alle lern_intervall
  Minuten um hoechstens 0,5 % so verschoben, dass die Spitze an der Bandgrenze liegt.
- Abluft nur, wenn die Aussenluft absolut trockener ist (abs_feuchte_pruefen).
"""
import math
from dataclasses import dataclass, field

MIN_BAND = 2.0
ABLUFT_STOSS_AB = 5.0       # K Unterschied innen/aussen
ABLUFT_STOSS_ZYKLUS = 300   # s
ABLUFT_STOSS_EIN = 60       # s
WECHSELSPERRE = 600          # s zwischen Entfeuchten und Befeuchten (innerhalb der Baender)
LERN_SCHRITT = 0.5
LERN_GRENZE = 0.8          # x Hysterese Befeuchten (groesser: weniger Wechsel, aber im Mittel trockener)


def abs_feuchte(t, rh):
    """absolute Feuchte in g/m3 (Magnus)"""
    sdd = 6.1078 * math.exp(17.62 * t / (243.12 + t))
    return 216.7 * (rh / 100.0 * sdd) / (273.15 + t)


def schwellen(soll, h, d, saettigung, modus, lern_aus=0.0, lern_ent_aus=0.0, versatz_bef=0.0, versatz_ent=0.0):
    """Schaltpunkte {bef_ein, bef_aus, ent_ein, ent_aus}; versatz_* aus den Kennlinien (wie im Original)"""
    top = float(saettigung) - 1.0
    soll_b, soll_e = soll + versatz_bef, soll + versatz_ent
    bef_ein = max(0.0, soll_b - h / 2.0)
    bef_aus = min(soll_b + h / 2.0, top) - lern_aus
    band = max(MIN_BAND, h / 2.0)
    if bef_aus - bef_ein < band:
        bef_ein = max(0.0, bef_aus - band)
    ent_ein = min(soll_e + d / 2.0, top)
    ent_aus = max(0.0, soll_e - d / 2.0) + lern_ent_aus
    band = max(MIN_BAND, d / 2.0)
    if ent_ein - ent_aus < band:
        ent_aus = max(0.0, ent_ein - band)
    if modus == 4:
        # Ueberlappen sich die Baender, behaelt das Band Vorrang, dessen Mitte naeher am Sollwert liegt (bei
        # Gleichstand der Befeuchter wie im Original); das andere weicht aus. So bleibt der Mittelwert am Soll,
        # auch wenn ein Kennlinien-Versatz ein Band verschiebt (Original: Befeuchter +9 % bei 2 °C).
        luecke = max(1.0, min(h, d) / 4.0)
        if bef_aus > ent_ein - luecke:
            if abs(versatz_bef) <= abs(versatz_ent):
                ent_ein = min(top, bef_aus + luecke)
            if bef_aus > ent_ein - luecke:
                bef_aus = max(1.0, ent_ein - luecke)
                if bef_aus - bef_ein < MIN_BAND:
                    bef_ein = max(0.0, bef_aus - MIN_BAND)
        if ent_aus < bef_ein + luecke:
            ent_aus = bef_ein + luecke
        if ent_ein - ent_aus < 1.0:
            ent_aus = ent_ein - 1.0
    r = lambda x: round(x, 2)
    return {'bef_ein': r(bef_ein), 'bef_aus': r(bef_aus), 'ent_ein': r(ent_ein), 'ent_aus': r(ent_aus)}


def stufe_von(soll_t):
    return 'x' if soll_t is None else int(round(soll_t / 5.0) * 5)


def _auf_temperatur(t, rh, t_bezug):
    """relative Feuchte, die bei t_bezug herrschen wuerde (gleiche Wassermenge)"""
    if t is None or t_bezug is None or rh is None:
        return rh
    return min(100.0, 100.0 * abs_feuchte(t, rh) / abs_feuchte(t_bezug, 100.0))


@dataclass
class FeuchteRegler:
    befeuchten: bool = False
    entfeuchten: bool = False          # Anforderung Entfeuchtung (Abluft und/oder Entfeuchter)
    abluft: bool = False
    entfeuchter: bool = False
    gelernt: dict = field(default_factory=dict)        # {'bef_aus@10': x, 'ent_aus@10': y} je Stufe der Solltemperatur
    _kompressor_aus: float = -1e9
    _bef_aus_zeit: float = -1e9
    _nur_kompressor: float = -1e9
    _ent_aus_zeit: float = -1e9
    _beob_ent: dict = None
    _fehler_ent: list = field(default_factory=list)
    _ent_aus_seit: float = None
    _beob: dict = None
    _fehler: list = field(default_factory=list)
    _naechste_anpassung: float = None
    _zu_feucht_seit: float = None
    _abluft_gesperrt: bool = False
    info: dict = field(default_factory=dict)

    def schritt(self, jetzt, rh, t, soll, p, modus, kompressor, aussen_abs=None, lern_intervall=30,
                kalibrierung=False, soll_t=None, aussen_t=None, heizbetrieb=False):
        """
        p: Gruppe 'feuchte'. kompressor: laeuft gerade. aussen_abs: absolute Aussenfeuchte g/m3.
        Liefert (befeuchter, abluft, entfeuchter).
        """
        if self._naechste_anpassung is None:
            self._naechste_anpassung = jetzt + lern_intervall * 60
        rh_gemessen = rh
        mit = p['entfeuchten_mit']
        ohne_entfeuchtung = mit == 'keins'
        if ohne_entfeuchtung and modus == 4:
            modus = 3          # keine Geraete zum Entfeuchten: volles Band fuer den Befeuchter, keine Totzone
        bezug = p.get('auf_solltemperatur', 'aus')
        bezug = {True: 'immer', False: 'aus'}.get(bezug, bezug)
        if soll_t is not None and (bezug == 'immer' or (bezug == 'heizen' and heizbetrieb and not kompressor)):
            # Feuchte, die bei Solltemperatur herrschen wuerde. Beim Heizen sinnvoll: Kuehlt der Schrank nach dem
            # Heizen von selbst ab, steigt die relative Feuchte bei gleicher Wassermenge. Beim aktiven Kuehlen
            # dagegen schlaegt der Verdampfer Wasser nieder (er wirkt als Entfeuchter), die Feuchte sinkt wirklich -
            # dort gilt immer die gemessene Feuchte.
            rh = min(100.0, 100.0 * abs_feuchte(t, rh) / abs_feuchte(soll_t, 100.0))
        if kompressor:
            self._kompressor_aus = jetzt
            self._nur_kompressor = jetzt
        # Gelerntes je Stufe der Solltemperatur (5 °C): der Nachlauf eines Ultraschallbefeuchters wirkt bei 3 °C
        # viel staerker auf die relative Feuchte als bei 18 °C, und Reifetabellen wechseln die Temperatur
        stufe = stufe_von(soll_t)
        k_bef, k_ent = f'bef_aus@{stufe}', f'ent_aus@{stufe}'
        for alt in ('bef_aus', 'ent_aus'):
            self.gelernt.pop(alt, None)    # frueherer Einzelwert: durch die alte Rueckkopplung evtl. verfaelscht
        args = (soll, p['hysterese_befeuchten'], p['hysterese_entfeuchten'], p['saettigung'], modus)
        versatz = (p.get('versatz_befeuchten', 0.0), p.get('versatz_entfeuchten', 0.0))
        s = schwellen(*args, self.gelernt.get(k_bef, 0.0) if p['lernen'] else 0.0,
                      self.gelernt.get(k_ent, 0.0) if p['lernen'] else 0.0, *versatz)
        s0 = schwellen(*args, 0.0, 0.0, *versatz)          # ohne Gelerntes: Bezug fuer die Lernziele
        weit = max(MIN_BAND, p['hysterese_befeuchten'])     # ausserhalb davon gilt keine Wechselsperre

        if kalibrierung:
            self.befeuchten, self.entfeuchten = True, False
            self.abluft = self.entfeuchter = False
            self.info = {'schwellen': s, 'kalibrierung': True}
            return True, False, False

        if modus == 0:
            bef = False
        else:
            bef = self.befeuchten
            if rh >= s['bef_aus']:
                bef = False
            elif rh <= s['bef_ein']:
                bef = True
        sperre = jetzt - self._kompressor_aus < p.get('befeuchter_verzoegerung', 5) * 60
        # Wechselsperre: nach dem Entfeuchten erst befeuchten, wenn die Feuchte nach dem Nachlauf
        # wirklich zu niedrig bleibt (und umgekehrt)
        if bef and not self.befeuchten and jetzt - self._ent_aus_zeit < p.get('wechselsperre', WECHSELSPERRE / 60) * 60 and rh > s['bef_ein'] - weit:
            bef = False
        bef_wirksam = bef and not sperre and not kompressor     # nie waehrend des Kuehlens, auch bei Verzoegerung 0

        ent = self.entfeuchten
        if modus == 4:
            # waehrend der Kompressor laeuft, entfeuchtet er selbst - Abluft/Entfeuchter erst danach
            if rh >= s['ent_ein'] and jetzt - self._nur_kompressor > max(60, p.get('entfeuchten_verzoegerung', 1) * 60) and (self.entfeuchten or jetzt - self._bef_aus_zeit >= p.get('wechselsperre', WECHSELSPERRE / 60) * 60
                                       or rh > s['ent_ein'] + weit):
                ent = True
            elif rh <= s['ent_aus']:
                ent = False
        else:
            ent = False
        if bef_wirksam:
            ent = False

        # Lernen: Spitze nach Abschalten des Befeuchters
        if p['lernen']:
            if self.befeuchten and not bef:
                ziel = min(soll + p['hysterese_befeuchten'] / 2.0, p['saettigung'] - 1.0)
                if modus == 4:
                    # Bezug ist das Entfeuchtungsband OHNE Gelerntes: frueher war es das aktuelle, das selbst vom
                    # gelernten Befeuchter-Aus abhaengt - jede Anpassung senkte dann das eigene Ziel (Rueckkopplung
                    # bis an den Anschlag, im Winter zu trocken)
                    ziel = min(ziel, s0['ent_ein'] - 0.5)
                self._beob = {'ziel': ziel, 'spitze': rh, 'start': jetzt, 't': t, 'k': k_bef}
            if self._beob:
                b = self._beob
                # auf die Temperatur beim Abschalten umrechnen: kuehlt der Schrank danach von selbst ab, steigt die
                # relative Feuchte auch ohne Nachlauf des Befeuchters - das darf nicht als Nachlauf zaehlen
                rh_k = _auf_temperatur(t, rh, b['t'])
                b['spitze'] = max(b['spitze'], rh_k)
                if rh_k < b['spitze'] - 0.5 or jetzt - b['start'] > 1800 or bef or kompressor:
                    self._fehler.append((b['k'], b['spitze'] - b['ziel']))
                    self._beob = None
            if jetzt >= self._naechste_anpassung:
                grenze_b, grenze_e = LERN_GRENZE * p['hysterese_befeuchten'], 0.8 * p['hysterese_entfeuchten']
                for liste, unten, oben in ((self._fehler, -grenze_b, grenze_b), (self._fehler_ent, 0.0, grenze_e)):
                    je = {}
                    for k, f in liste:
                        je.setdefault(k, []).append(f)
                    for k, fe in je.items():
                        mittel = sum(fe) / len(fe)
                        neu = self.gelernt.get(k, 0.0) + max(-LERN_SCHRITT, min(LERN_SCHRITT, 0.5 * mittel))
                        self.gelernt[k] = round(max(unten, min(oben, neu)), 2)   # Befeuchter negativ = spaeter aus
                    liste.clear()
                self._naechste_anpassung = jetzt + lern_intervall * 60

            if self.entfeuchten and not ent:
                self._beob_ent = {'ziel': soll - p['hysterese_entfeuchten'] / 2.0 if modus != 4 else
                                  max(soll - p['hysterese_entfeuchten'] / 2.0, s0['bef_ein'] + MIN_BAND),
                                  'tief': rh, 'start': jetzt, 't': t, 'k': k_ent}
            if self._beob_ent:
                b = self._beob_ent
                rh_k = _auf_temperatur(t, rh, b['t'])
                b['tief'] = min(b['tief'], rh_k)
                if rh_k > b['tief'] + 0.5 or jetzt - b['start'] > 1800 or ent or bef:
                    self._fehler_ent.append((b['k'], b['ziel'] - b['tief']))
                    self._beob_ent = None

        if self.befeuchten and not bef:
            self._bef_aus_zeit = jetzt
        if self.entfeuchten and not ent:
            self._ent_aus_zeit = jetzt

        # Entfeuchtung umsetzen (nur vorhandene Geraete)
        # Taupunktpruefung wie im Original: aus, sobald aussen >= innen; wieder frei bei aussen <= innen - Hysterese
        if p['abs_feuchte_pruefen'] and aussen_abs is not None:
            innen_abs = abs_feuchte(t, rh_gemessen)
            if aussen_abs >= innen_abs:
                self._abluft_gesperrt = True
            elif aussen_abs <= innen_abs - p.get('abs_feuchte_hysterese', 0.2):
                self._abluft_gesperrt = False
        else:
            self._abluft_gesperrt = False
        abluft_ok = not self._abluft_gesperrt
        abluft = ent and mit in ('abluft', 'abluft_entfeuchter') and abluft_ok
        # Ist die Aussenluft viel kaelter/waermer, bringt Dauer-Abluft die Temperatur aus dem Band und die
        # Feuchte faellt schlagartig - dann nur kurze Stoesse (1 min ein, 4 min Pause).
        if abluft and aussen_t is not None and abs(aussen_t - t) > ABLUFT_STOSS_AB:
            abluft = (jetzt % ABLUFT_STOSS_ZYKLUS) < ABLUFT_STOSS_EIN
        entfeuchter = ent and mit in ('entfeuchter', 'abluft_entfeuchter')
        # Nachlauf des Entfeuchters (nicht gegen den Befeuchter)
        if entfeuchter:
            self._ent_aus_seit = None
        elif self.entfeuchter or self._ent_aus_seit is not None:
            if self._ent_aus_seit is None:
                self._ent_aus_seit = jetzt
            if (not bef_wirksam and mit in ('entfeuchter', 'abluft_entfeuchter')
                    and jetzt - self._ent_aus_seit < p['entfeuchter_nachlauf'] * 60):
                entfeuchter = True
            else:
                self._ent_aus_seit = None

        self.befeuchten, self.entfeuchten = bef, ent
        self.abluft, self.entfeuchter = abluft, entfeuchter
        # ohne Entfeuchtungsgeraete nur beobachten: Feuchte dauerhaft ueber dem Band -> Hinweis
        zu_feucht = rh > min(soll + p['hysterese_entfeuchten'] / 2.0, p['saettigung'] - 1.0)
        if not ohne_entfeuchtung or not zu_feucht:
            self._zu_feucht_seit = None
        elif self._zu_feucht_seit is None:
            self._zu_feucht_seit = jetzt
        self.info = {'schwellen': s, 'sperre': sperre, 'befeuchten_angefordert': bef, 'feuchte_geregelt': round(rh, 1),
                     'entfeuchtung_vorhanden': not ohne_entfeuchtung,
                     'abluft_taupunkt_gesperrt': self._abluft_gesperrt,
                     'zu_feucht_min': round((jetzt - self._zu_feucht_seit) / 60) if self._zu_feucht_seit else 0,
                     'gelernt': {'bef_aus': self.gelernt.get(k_bef, 0.0), 'ent_aus': self.gelernt.get(k_ent, 0.0)}}
        return bef_wirksam, abluft, entfeuchter
