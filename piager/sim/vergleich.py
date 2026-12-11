# -*- coding: utf-8 -*-
"""
Vergleich alte (Pi-Ager 4.1.3) gegen neue Regelung am Schrankmodell.

  python3 -m piager.sim.vergleich [stunden] [aussen_mittel] [soll_t] [soll_rh] [modus]

Kennzahlen: Schaltvorgaenge, Wechsel Kuehlen<->Heizen und Befeuchten<->Entfeuchten,
Anteil der Zeit im Band, groesste Abweichung.
"""
import sys
from dataclasses import dataclass

from ..control.feuchte import FeuchteRegler, abs_feuchte
from ..control.temperatur import TemperaturRegler
from ..settings.schema import standardwerte
from .anlage import Aussen, Schrank

DT = 5.0


@dataclass
class AlteRegelung:
    """Nachbildung von auto_temperature_control/simple_humidity_control/Modus 4 aus 4.1.3"""
    h1: float = 1.6
    h2: float = 5.0
    kompressor_pause: float = 60.0
    hum_h: float = 3.0
    ent_h: float = 5.0
    saettigung: float = 95.0
    verzoegerung_min: float = 5.0
    kuehlen: bool = False
    heizen: bool = False
    bef: bool = False
    ent: bool = False
    _k_aus: float = -1e9
    _k_seit_aus: float = -1e9

    def schritt(self, jetzt, t, t_aussen, soll, rh, soll_rh, modus):
        if t_aussen is None or t_aussen > soll:
            k_ein, k_aus, h_ein, h_aus = self.h1 / 2, -self.h1 / 2, self.h2 / 2, -self.h2 / 2
        else:
            k_ein, k_aus, h_ein, h_aus = self.h2 / 2, -self.h2 / 2, self.h1 / 2, -self.h1 / 2
        k, h = self.kuehlen, self.heizen
        if modus in (3, 4):
            if t <= soll + k_aus or t <= soll + h_aus:
                k = False
            if t >= soll - h_aus or t >= soll - k_aus:
                h = False
            if t >= soll + k_ein:
                if jetzt - self._k_seit_aus >= self.kompressor_pause:
                    k = True
                h = False
            if t <= soll - h_ein:
                h = True
                k = False
        else:
            if t <= soll - self.h1 / 2: k = False
            if t >= soll + self.h1 / 2 and jetzt - self._k_seit_aus >= self.kompressor_pause: k = True
        if self.kuehlen and not k:
            self._k_seit_aus = jetzt
        self.kuehlen, self.heizen = k, h
        if k:
            self._k_aus = jetzt
        # Feuchte (Original: symmetrische Baender, Modus 4 Abluft+Entfeuchter)
        on, off = soll_rh - self.hum_h / 2, min(soll_rh + self.hum_h / 2, self.saettigung - 1)
        if rh <= on: self.bef = True
        if rh >= off: self.bef = False
        bef = self.bef and not (jetzt - self._k_aus < self.verzoegerung_min * 60)
        if modus == 4:
            if rh >= min(soll_rh + self.ent_h / 2, self.saettigung - 1): self.ent = True
            if rh <= soll_rh - self.ent_h / 2: self.ent = False
        else:
            self.ent = False
        abluft = self.ent                       # Abluft blieb im Original auch bei laufendem Befeuchter an
        entf = self.ent and not bef
        return k, h, bef, abluft, entf


class Statistik:
    def __init__(self, soll, band, soll_rh, band_rh):
        self.soll, self.band, self.soll_rh, self.band_rh = soll, band, soll_rh, band_rh
        self.n = 0
        self.im_band = self.im_band_rh = 0
        self.max_abw = self.max_abw_rh = 0.0
        self.starts = {'kuehlen': 0, 'heizen': 0, 'befeuchten': 0, 'abluft': 0, 'entfeuchter': 0}
        self.wechsel_th = self.wechsel_feuchte = 0
        self.laufzeit = {k: 0.0 for k in self.starts}
        self._vor = {k: False for k in self.starts}
        self._letzte_t = None
        self._letzte_f = None

    def erfasse(self, t, rh, zust):
        self.n += 1
        abw = abs(t - self.soll)
        self.max_abw = max(self.max_abw, abw)
        self.im_band += abw <= self.band / 2 + 0.05
        abw_rh = abs(rh - self.soll_rh)
        self.max_abw_rh = max(self.max_abw_rh, abw_rh)
        self.im_band_rh += abw_rh <= self.band_rh / 2 + 0.5
        for k, an in zust.items():
            if an and not self._vor[k]:
                self.starts[k] += 1
                if k in ('kuehlen', 'heizen'):
                    if self._letzte_t and self._letzte_t != k:
                        self.wechsel_th += 1
                    self._letzte_t = k
                else:
                    art = 'bef' if k == 'befeuchten' else 'ent'
                    if self._letzte_f and self._letzte_f != art:
                        self.wechsel_feuchte += 1
                    self._letzte_f = art
            if an:
                self.laufzeit[k] += DT / 3600.0
            self._vor[k] = an

    def bericht(self, stunden):
        return {
            'Kompressorstarts/h': round(self.starts['kuehlen'] / stunden, 2),
            'Heizstarts/h': round(self.starts['heizen'] / stunden, 2),
            'Wechsel Kühlen<->Heizen': self.wechsel_th,
            'Temperatur im Band %': round(100 * self.im_band / self.n, 1),
            'max. Abweichung K': round(self.max_abw, 2),
            'Befeuchterstarts/h': round(self.starts['befeuchten'] / stunden, 2),
            'Wechsel Be-<->Entfeuchten': self.wechsel_feuchte,
            'Feuchte im Band %': round(100 * self.im_band_rh / self.n, 1),
            'max. Abweichung %': round(self.max_abw_rh, 1),
            'Laufzeit Kompressor h': round(self.laufzeit['kuehlen'], 1),
            'Laufzeit Heizung h': round(self.laufzeit['heizen'], 1),
        }


def simulieren(neu, stunden=48, aussen_mittel=20.0, soll=12.0, soll_rh=80.0, modus=4, amplitude=4.0,
               einstellungen=None):
    e = einstellungen or standardwerte()
    pt, pf = dict(e['temperatur']), dict(e['feuchte'])
    aussen = Aussen(mittel=aussen_mittel, amplitude=amplitude)
    s = Schrank(t=soll + 1, t_masse=soll + 1, t_verdampfer=soll + 1, t_heizung=soll + 1, t_sensor=soll + 1)
    s.ah = abs_feuchte(s.t, 80)
    s.rh_sensor = s.rh()
    stat = Statistik(soll, pt['hysterese_primaer'], soll_rh, pf['hysterese_befeuchten'])
    if neu:
        tr, fr = TemperaturRegler(), FeuchteRegler()
    else:
        alt = AlteRegelung(h1=pt['hysterese_primaer'], h2=pt['hysterese_sekundaer'],
                           hum_h=pf['hysterese_befeuchten'], ent_h=pf['hysterese_entfeuchten'],
                           saettigung=pf['saettigung'], verzoegerung_min=pf['befeuchter_verzoegerung'])
    t_mess, rh_mess = s.t_sensor, s.rh_sensor
    schritte = int(stunden * 3600 / DT)
    einschwingen = int(6 * 3600 / DT)           # erste 6 h nicht werten (Lernen/Einschwingen)
    for i in range(schritte):
        jetzt = i * DT
        ta = aussen.temperatur(jetzt)
        if neu:
            k, h = tr.schritt(jetzt, t_mess, ta, soll, pt, modus)
            b, ab, en = fr.schritt(jetzt, rh_mess, t_mess, soll_rh, pf, modus, k, abs_feuchte(ta, aussen.rh),
                                   pt['lern_intervall'], soll_t=soll, aussen_t=ta)
        else:
            k, h, b, ab, en = alt.schritt(jetzt, t_mess, ta, soll, rh_mess, soll_rh, modus)
        t_mess, rh_mess = s.schritt(DT, ta, aussen.rh, k, h, b, ab, en)
        if i >= einschwingen:
            stat.erfasse(t_mess, rh_mess, {'kuehlen': k, 'heizen': h, 'befeuchten': b, 'abluft': ab,
                                           'entfeuchter': en})
    erg = stat.bericht(stunden - 6)
    if neu:
        erg['gelernt Temperatur'] = tr.gelernt
        erg['gelernt Feuchte'] = fr.gelernt
    return erg


def main(argv):
    werte = [float(a) for a in argv]
    stunden, aussen, soll, soll_rh, modus = (werte + [48, 20, 12, 80, 4][len(werte):])[:5]
    print(f'{stunden:g} h, außen {aussen:g} °C ±4, Soll {soll:g} °C / {soll_rh:g} %, Modus {int(modus)}')
    a = simulieren(False, stunden, aussen, soll, soll_rh, int(modus))
    n = simulieren(True, stunden, aussen, soll, soll_rh, int(modus))
    breite = max(len(k) for k in a)
    print(f"{'':{breite}}  {'alt':>10}  {'neu':>10}")
    for k in a:
        print(f'{k:{breite}}  {a[k]!s:>10}  {n[k]!s:>10}')
    print('gelernt:', n['gelernt Temperatur'], n['gelernt Feuchte'])


if __name__ == '__main__':
    main(sys.argv[1:])
