# -*- coding: utf-8 -*-
"""
Abtauen des Verdampfers.

Original (Pi-Ager 4.1.3): alle zyklus_stunden Kompressor aus, Heizung an (Umluft wahlweise), bis die
Schranktemperatur Soll + temperatur erreicht. Nur bei Solltemperatur unter 'grenze'. Bleibt erhalten.

Neu:
1. Erkennung nachlassender Kuehlleistung. Je Kuehlvorgang:
       leistung = Abkuehlrate im Lauf + Erwaermungsrate in der Pause davor   (K/min)
   Die Erwaermungsrate ist die Waermelast von aussen (Sommer: hoch). Rechnet man sie dazu, bleibt die
   Kennzahl bei wechselnder Aussentemperatur nahezu gleich und sinkt nur, wenn der Verdampfer schlechter
   Waerme aufnimmt - also bei Eis. Bezug: Median der Vorgaenge 3-8 nach dem letzten Abtauen (sauberer
   Verdampfer). Liegt der Median der letzten 3 Vorgaenge um 'leistungsabfall' % darunter -> Abtauen.
   Vorgaenge mit offener Tuer, Abluft oder Heizung, zu kurze Laeufe und Pausen zaehlen nicht.
   Dauerlauf: Laeuft der Kompressor ungestoert laenger als 3x so lange wie im Bezug (mind. 45 min) und faellt
   die Temperatur in den letzten 20 min kaum noch (< 0,2 K), schafft der vereiste Verdampfer das Band nicht
   mehr - auch dann wird abgetaut (bei Sommerhitze sonst nie ein abgeschlossener Kuehlvorgang).
2. Abtautemperatur halten ('halten' min), damit das Eis auch wirklich schmilzt; danach Abtropfzeit.
"""
from dataclasses import dataclass, field

MIN_LAUF = 120          # s
MIN_PAUSE = 120         # s
BEZUG_VORGAENGE = (2, 8)   # Vorgaenge 3..8: die ersten laufen nach dem Abtauen/Start warm und waehrend des Lernens


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


@dataclass
class Abtauen:
    phase: str = 'aus'                 # aus | abtauen | abtropfen
    grund: str = ''
    letztes_ende: float = None
    zyklus_start: float = None
    vorgaenge: list = field(default_factory=list)     # Leistungen seit dem letzten Abtauen
    laufzeiten: list = field(default_factory=list)    # Laufdauern (s) seit dem letzten Abtauen
    bezug: float = None
    bezug_lauf: float = None
    dauerlauf: bool = False
    anzahl: int = 0
    _lauf: dict = None
    _pause: dict = None
    _start: float = 0.0
    _erreicht: float = None
    _heizen: bool = False
    _ende_phase: float = 0.0
    info: dict = field(default_factory=dict)

    # ------------------------------------------------------------ Beobachtung
    def beobachten(self, jetzt, t, kuehlen, stoerung):
        """stoerung: Tuer offen, Abluft oder Heizung im aktuellen Zyklus"""
        if self.phase != 'aus':
            self._lauf = self._pause = None
            return
        if kuehlen:
            if self._lauf is None:
                p = self._pause
                self._lauf = {'start': jetzt, 't': t, 'stoerung': stoerung,
                              'pause_rate': None, 'pause_ok': False, 'spur': []}
                if p and not p['stoerung'] and jetzt - p['start'] >= MIN_PAUSE:
                    self._lauf['pause_rate'] = (t - p['t']) / ((jetzt - p['start']) / 60.0)
                    self._lauf['pause_ok'] = True
                self._pause = None
            l = self._lauf
            l['stoerung'] |= stoerung
            l['spur'] = [x for x in l['spur'] if x[0] >= jetzt - 1200] + [(jetzt, t)]
            grenze = max(45 * 60, 3 * self.bezug_lauf) if self.bezug_lauf else 90 * 60
            alt = l['spur'][0]
            self.dauerlauf = (not l['stoerung'] and jetzt - l['start'] >= grenze and jetzt - alt[0] >= 1100
                              and alt[1] - t < 0.2)
        else:
            self.dauerlauf = False
            if self._lauf is not None:
                l = self._lauf
                dauer = jetzt - l['start']
                if not l['stoerung'] and dauer >= MIN_LAUF:
                    self.laufzeiten = (self.laufzeiten + [dauer])[-50:]
                    a, b = BEZUG_VORGAENGE
                    if self.bezug_lauf is None and len(self.laufzeiten) >= b:
                        self.bezug_lauf = _median(self.laufzeiten[a:b])
                if not l['stoerung'] and l['pause_ok'] and dauer >= MIN_LAUF:
                    lauf_rate = (l['t'] - t) / (dauer / 60.0)
                    self._vorgang(lauf_rate + max(0.0, l['pause_rate']))
                self._lauf = None
            if self._pause is None:
                self._pause = {'start': jetzt, 't': t, 'stoerung': stoerung, 'tmin': t}
            p = self._pause
            p['stoerung'] |= stoerung
            # Nachlauf: Messbeginn der Pause erst am Tiefpunkt (Verdampfer kuehlt nach)
            if t < p['tmin']:
                p.update(start=jetzt, t=t, tmin=t)

    def _vorgang(self, leistung):
        self.vorgaenge = (self.vorgaenge + [round(leistung, 4)])[-50:]
        a, b = BEZUG_VORGAENGE
        if self.bezug is None and len(self.vorgaenge) >= b:
            self.bezug = _median(self.vorgaenge[a:b])

    def leistung_prozent(self):
        if not self.bezug or len(self.vorgaenge) < BEZUG_VORGAENGE[1] + 3:
            return None
        return round(100.0 * _median(self.vorgaenge[-3:]) / self.bezug, 1)

    # ------------------------------------------------------------ Steuerung
    def schritt(self, jetzt, t, soll, p, laeuft):
        """liefert (aktiv, kuehlen_sperren, heizen, umluft)"""
        if self.zyklus_start is None:
            self.zyklus_start = jetzt
        erlaubt = laeuft and soll < p['grenze'] and t is not None
        if not erlaubt:
            if self.phase != 'aus':
                self._beenden(jetzt, 'abgebrochen', abtropfen=False)
            self.zyklus_start = jetzt
            self._info(jetzt, p)
            return False, False, False, False

        if self.phase == 'aus':
            grund = None
            if p['zyklus'] and jetzt - self.zyklus_start >= p['zyklus_stunden'] * 3600:
                grund = 'Zeit'
            lp = self.leistung_prozent()
            frei = self.letztes_ende is None or jetzt - self.letztes_ende >= p['mindestabstand'] * 3600
            if p['automatisch'] and lp is not None and lp < 100 - p['leistungsabfall'] and frei:
                grund = f'Kühlleistung {lp:.0f} %'
            elif p['automatisch'] and self.dauerlauf and frei:
                grund = 'Dauerlauf ohne Temperaturfortschritt'
            if grund:
                self.phase, self.grund, self._start, self._erreicht, self._heizen = 'abtauen', grund, jetzt, None, True
                self.anzahl += 1

        if self.phase == 'abtauen':
            ziel = soll + p['temperatur']
            if t >= ziel and self._erreicht is None:
                self._erreicht = jetzt
            # Heizung haelt die Abtautemperatur (0,5 K Hysterese)
            if t >= ziel:
                self._heizen = False
            elif t <= ziel - 0.5:
                self._heizen = True
            fertig = self._erreicht is not None and jetzt - self._erreicht >= p['halten'] * 60
            if fertig or jetzt - self._start >= p['hoechstdauer'] * 60:
                self._beenden(jetzt, 'fertig' if fertig else 'Höchstdauer', abtropfen=True, p=p)
            else:
                self._info(jetzt, p)
                return True, True, self._heizen, p['umluft']

        if self.phase == 'abtropfen':
            if jetzt >= self._ende_phase:
                self.phase = 'aus'
            else:
                self._info(jetzt, p)
                return True, True, False, False
        self._info(jetzt, p)
        return False, False, False, False

    def _beenden(self, jetzt, wie, abtropfen, p=None):
        self.letztes_ende = jetzt
        self.zyklus_start = jetzt
        self.vorgaenge, self.bezug = [], None          # neuer Bezug mit sauberem Verdampfer
        self.laufzeiten, self.bezug_lauf, self.dauerlauf = [], None, False
        self._lauf = self._pause = None
        self.grund = f'{self.grund} – {wie}'
        if abtropfen and p and p['abtropfen'] > 0:
            self.phase, self._ende_phase = 'abtropfen', jetzt + p['abtropfen'] * 60
        else:
            self.phase = 'aus'

    def _info(self, jetzt, p):
        self.info = {'phase': self.phase, 'grund': self.grund, 'anzahl': self.anzahl,
                     'leistung_prozent': self.leistung_prozent(), 'vorgaenge': len(self.vorgaenge),
                     'dauerlauf': self.dauerlauf,
                     'seit_min': round((jetzt - self._start) / 60) if self.phase == 'abtauen' else None,
                     'naechstes_nach_zeit_h': round((self.zyklus_start + p['zyklus_stunden'] * 3600 - jetzt) / 3600, 1)
                     if p['zyklus'] else None}

    # Persistenz (gelernt.json)
    def speichern(self):
        return {'vorgaenge': self.vorgaenge, 'bezug': self.bezug, 'letztes_ende': self.letztes_ende,
                'anzahl': self.anzahl, 'laufzeiten': self.laufzeiten, 'bezug_lauf': self.bezug_lauf}

    def laden(self, d):
        if d:
            self.vorgaenge, self.bezug = d.get('vorgaenge', []), d.get('bezug')
            self.letztes_ende, self.anzahl = d.get('letztes_ende'), d.get('anzahl', 0)
            self.laufzeiten, self.bezug_lauf = d.get('laufzeiten', []), d.get('bezug_lauf')
