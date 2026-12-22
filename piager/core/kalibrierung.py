# -*- coding: utf-8 -*-
"""
Messung der maximal erreichbaren Schrankfeuchte.

Der Befeuchter laeuft dauerhaft (Entfeuchtung aus; Kompressor und Heizung ruhen, solange die Temperatur
hoechstens 2 °C vom Soll abweicht - dienst.MF_SPIELRAUM), bis die Feuchte
nicht mehr steigt: Mittelwert der letzten 15 min um < 0,5 % gestiegen und Schwankung <= 3 %.
Mindestens 30, hoechstens 180 min. Der Plateauwert wird als feuchte.saettigung uebernommen.
Das letzte fertige Ergebnis steht dauerhaft in feuchtemessung.json (Anzeige mit Datum, auch nach einem Neustart).
"""
import json
import logging
import os

from ..settings import store
from . import pfade

log = logging.getLogger('piager.kalibrierung')

TEMPO = max(1.0, float(os.environ.get('PIAGER_TEMPO', '1') or 1))
FENSTER, MINDEST, HOECHST = 15 * 60, 30 * 60, 180 * 60
ANSTIEG, STREUUNG = 0.5, 3.0


def letzte_lesen():
    """letztes fertiges Ergebnis oder None"""
    try:
        with open(os.path.join(pfade.var(), 'feuchtemessung.json'), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get('ende') and d.get('feuchte') is not None else None
    except (OSError, ValueError):
        return None


def letzte_schreiben(ergebnis):
    try:
        pfad = pfade.datei(pfade.var(), 'feuchtemessung.json')
        with open(pfad + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(ergebnis, f)
        os.replace(pfad + '.tmp', pfad)
    except OSError as e:
        log.warning('Ergebnis der Feuchtemessung nicht gespeichert: %s', e)


class Kalibrierung:
    def __init__(self):
        self.letzte = letzte_lesen()
        self.aktiv = False
        self.start = 0.0
        self.proben = []
        self.hoechst = None         # hoechster Einzelwert der Messung
        self.ergebnis = None        # dict nach Ende

    def starten(self, jetzt):
        self.aktiv, self.start, self.proben, self.ergebnis = True, jetzt, [], None
        self.hoechst = None

    def abbrechen(self, jetzt, grund='abgebrochen'):
        if self.aktiv:
            self.aktiv = False
            self.ergebnis = {'status': 'abgebrochen', 'grund': grund, 'ende': jetzt}

    def schritt(self, jetzt, rh, t):
        """True, solange die Messung laeuft"""
        if not self.aktiv:
            return False
        if rh is None or t is None:
            return True
        self.proben.append((jetzt, rh, t))
        self.hoechst = rh if self.hoechst is None else max(self.hoechst, rh)
        self.proben = [p for p in self.proben if p[0] >= jetzt - 2 * FENSTER - 60]
        letzte = [p for p in self.proben if p[0] >= jetzt - FENSTER]
        davor = [p for p in self.proben if jetzt - 2 * FENSTER <= p[0] < jetzt - FENSTER]
        mittel = lambda xs: sum(xs) / len(xs)
        dauer = jetzt - self.start
        if letzte and mittel([p[1] for p in letzte]) >= 99.0:
            return self._fertig(jetzt, 100.0, mittel([p[2] for p in letzte]), 'fertig')
        if dauer >= MINDEST and letzte and davor:
            f = [p[1] for p in letzte]
            if mittel(f) - mittel([p[1] for p in davor]) < ANSTIEG and max(f) - min(f) <= STREUUNG:
                return self._fertig(jetzt, mittel(f), mittel([p[2] for p in letzte]), 'fertig')
        if dauer >= HOECHST:
            return self._fertig(jetzt, mittel([p[1] for p in letzte]) if letzte else rh,
                                mittel([p[2] for p in letzte]) if letzte else t, 'zeitlimit')
        return True

    def _fertig(self, jetzt, rh, t, status):
        alt = store.laden()['feuchte']['saettigung']
        neu = int(min(100, max(50, round(rh))))
        store.aendern({'feuchte': {'saettigung': neu}})
        self.aktiv = False
        self.ergebnis = {'status': status, 'feuchte': round(rh, 1), 'hoechst': round(max(rh, self.hoechst or 0), 1), 'temperatur': round(t, 1), 'alt': alt, 'neu': neu,
                         'ende': jetzt, 'start': self.start}
        self.letzte = self.ergebnis
        letzte_schreiben(self.ergebnis)
        return False

    def info(self, jetzt):
        return {'aktiv': self.aktiv, 'seit_min': round((jetzt - self.start) / 60) if self.aktiv else None,
                'ergebnis': self.ergebnis, 'letzte': self.letzte}
