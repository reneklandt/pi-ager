# -*- coding: utf-8 -*-
"""
Waagen 1 und 2 mit HX711 (wie Original sensors/pi_ager_cl_sensor_hx711.py und pi_ager_cl_scale.py).

Waage 1: Daten GPIO 5, Takt GPIO 6. Waage 2: Daten GPIO 10, Takt GPIO 9 (BCM).
Jede Waage liest in einem eigenen Faden alle 2 s (Original), gefiltert ueber die letzten
'messungen' Werte: groesster und kleinster Wert weg, nur Werte innerhalb 1 Sigma, Mittel.

Tara: Nullpunkt (offset) = gefilterter Wert ohne Nullpunkt.
Kalibrieren (Original calibrate_scale 1..5):
  1 = leer messen -> 2 = wartet auf das Gewicht -> 3 = mit Gewicht messen, neue Referenz
  = (mit - ohne) / Gewicht * alte Referenz -> 4 = fertig bzw. 5 = Fehler (kein Unterschied)
Startgewicht (Original take_off_weight): daraus der Gewichtsverlust in Prozent.
"""
import statistics
import threading
import time

PINS = {1: (5, 6), 2: (10, 9)}                  # (Daten, Takt)
GAIN_PULSE = {128: 1, 64: 3, 32: 2}
SCHRITT = {0: 'bereit', 1: 'leer messen …', 2: 'Gewicht auflegen', 3: 'mit Gewicht messen …', 4: 'fertig', 5: 'Fehler'}


class Hx711:
    """Bit-Bang wie im Original: 24 Bit + Gain-Pulse, Zeitpruefung 100 µs, bis zu 10 Versuche"""

    def __init__(self, daten, takt, gain=128):
        import RPi.GPIO as gpio
        self.gpio = gpio
        gpio.setwarnings(False)
        gpio.setmode(gpio.BCM)
        gpio.setup(takt, gpio.OUT)
        gpio.setup(daten, gpio.IN)
        self.daten, self.takt = daten, takt
        self.pulse = GAIN_PULSE.get(int(gain), 1)
        self._aus()
        gpio.output(takt, False)
        self.roh()                                  # Gain setzen

    def _aus(self):
        self.gpio.output(self.takt, True)
        time.sleep(0.0001)

    def roh(self):
        g = self.gpio
        for _ in range(11):
            g.output(self.takt, False)
            n = 0
            while g.input(self.daten) != 0 and n < 500:
                n += 1
                time.sleep(0.001)
            wert, zeitfehler = 0, False
            for _ in range(24 + self.pulse):
                t0 = time.perf_counter()
                g.output(self.takt, True)
                g.output(self.takt, False)
                bit = g.input(self.daten)
                if time.perf_counter() - t0 >= 0.0001:
                    zeitfehler = True
                if _ < 24:
                    wert = (wert << 1) | bit
            if zeitfehler:
                self._aus()
                continue
            if wert >= 1 << 23:
                wert -= 1 << 24
            if wert == -1:
                self._aus()
                continue
            self._aus()
            return wert
        return 0

    def schliessen(self):
        pass


def gefiltert(werte):
    """Original getWeightFiltered: Ausreisser weg, 1 Sigma, Mittel"""
    if not werte:
        return None
    w = sorted(werte)[1:-1] if len(werte) > 3 else list(werte)
    mittel = statistics.mean(w)
    if len(w) < 2:
        return mittel
    s = statistics.stdev(w)
    gueltig = [x for x in w if abs(x - mittel) <= s]
    return statistics.mean(gueltig) if gueltig else mittel


class Waage:
    """eine Waage mit eigenem Lesefaden. 'quelle' liefert Rohwerte (Hx711 oder Simulation)."""

    def __init__(self, nr, quelle_fabrik, uhr=time.time, pause=2.0):
        self.nr = nr
        self.fabrik = quelle_fabrik
        self.quelle = None
        self.uhr = uhr
        self.pause = pause
        self.einst = {}
        self.verlauf = []
        self.wert = None
        self.zeit = None
        self.fehler = None
        self.kal_schritt = 0
        self.kal_ohne = None
        self.kal_gewicht = None
        self.tara_laeuft = False
        self.neue_werte = {}               # fuer die Einstellungen: {'nullpunkt': .., 'referenz': ..}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._faden = None

    # ---- Steuerung aus dem Regeldienst
    def einstellen(self, e):
        self.einst = dict(e, **self.neue_werte)       # noch nicht gespeicherte Tara/Kalibrierung behalten
        if e.get('aktiv') and self._faden is None:
            self._stop.clear()
            self._faden = threading.Thread(target=self._laufen, name=f'waage{self.nr}', daemon=True)
            self._faden.start()
        elif not e.get('aktiv') and self._faden is not None:
            self.beenden()

    def beenden(self):
        self._stop.set()
        if self._faden is not None:
            self._faden.join(timeout=10)
        self._faden = None
        self.wert = None

    def tara(self):
        with self._lock:
            self.tara_laeuft = True

    def kalibrieren(self, schritt, gewicht=None):
        """schritt 'start' (leer messen), 'gewicht' (Gewicht in g liegt auf), 'abbruch'"""
        with self._lock:
            if schritt == 'start':
                self.kal_schritt, self.kal_ohne = 1, None
            elif schritt == 'gewicht' and self.kal_schritt == 2 and gewicht and float(gewicht) > 0:
                self.kal_gewicht, self.kal_schritt = float(gewicht), 3
            elif schritt == 'abbruch':
                self.kal_schritt = 0

    def info(self):
        e = self.einst
        start = e.get('startgewicht') or 0
        verlust = (round((start - self.wert) / start * 100, 1) or 0.0) if start and self.wert is not None else None
        return {'aktiv': bool(e.get('aktiv')), 'wert': None if self.wert is None else round(self.wert, 1),
                'zeit': self.zeit, 'fehler': self.fehler, 'startgewicht': start, 'verlust': verlust,
                'kalibrierung': self.kal_schritt, 'kalibrierung_text': SCHRITT.get(self.kal_schritt, ''),
                'tara': self.tara_laeuft, 'referenz': round(e.get('referenz') or 1, 3),
                'gewicht_kalibrierung': self.kal_gewicht}

    # ---- Lesefaden
    def _messen(self, n, nullpunkt=None, referenz=None):
        e = self.einst
        ref = referenz if referenz is not None else (e.get('referenz') or 1)
        null = nullpunkt if nullpunkt is not None else (e.get('nullpunkt') or 0)
        ref = ref or 1
        werte = []
        for _ in range(int(n)):
            werte.append(self.quelle.roh() / ref - null)
            time.sleep(min(0.5, float(e.get('pause_messung', 0.1))))
        return werte

    def _laufen(self):
        try:
            self.quelle = self.fabrik(self.nr, int(self.einst.get('gain', 128)))
            self.fehler = None
        except Exception as e:
            self.fehler = f'HX711 nicht ansprechbar ({type(e).__name__}: {e})'
            self._faden = None
            return
        while not self._stop.is_set():
            try:
                self._eine_runde()
                self.fehler = None
            except Exception as e:
                self.fehler = f'{type(e).__name__}: {e}'
            self._stop.wait(self.pause)

    def _eine_runde(self):
        n = int(self.einst.get('messungen', 20))
        with self._lock:
            tara, kal = self.tara_laeuft, self.kal_schritt
        if tara:
            null = gefiltert(self._messen(n, nullpunkt=0))
            self.neue_werte['nullpunkt'] = round(null, 3)
            self.einst['nullpunkt'] = null
            self.verlauf = []
            with self._lock:
                self.tara_laeuft = False
            return
        if kal == 1:
            self.kal_ohne = gefiltert(self._messen(n))
            with self._lock:
                self.kal_schritt = 2
            return
        if kal == 3:
            mit = gefiltert(self._messen(n))
            alt = self.einst.get('referenz') or 1
            neu = (mit - self.kal_ohne) / self.kal_gewicht * alt if self.kal_gewicht else 0
            with self._lock:
                if abs(neu) < 1e-9:
                    self.kal_schritt = 5
                else:
                    # Nullpunkt gilt in Einheiten des alten Referenzwerts: aus der Leermessung umrechnen, sonst
                    # zeigt die Waage nach dem Kalibrieren falsch bis zum naechsten Tara (Original: Tara danach)
                    null_alt = self.einst.get('nullpunkt') or 0
                    null = (self.kal_ohne + null_alt) * alt / neu
                    self.neue_werte['referenz'] = round(neu, 6)
                    self.neue_werte['nullpunkt'] = round(null, 3)
                    self.einst['referenz'] = neu
                    self.einst['nullpunkt'] = null
                    self.verlauf = []
                    self.kal_schritt = 4
            return
        if kal == 2:                                     # wartet auf das Gewicht; 4/5 (fertig/Fehler) misst weiter
            return
        self.verlauf.extend(self._messen(1))
        self.verlauf = self.verlauf[-n:]
        while len(self.verlauf) < min(3, n):
            self.verlauf.extend(self._messen(1))
        self.wert, self.zeit = gefiltert(self.verlauf), self.uhr()


def hx711_fabrik(nr, gain):
    daten, takt = PINS[nr]
    return Hx711(daten, takt, gain)


class SimQuelle:
    """Simulation: Ware verliert langsam Gewicht (Rohwert = Gramm bei Referenz 1 und Nullpunkt 0)"""

    def __init__(self, nr, uhr, start=2000.0):
        self.nr, self.uhr, self.start, self.t0 = nr, uhr, start * (1 if nr == 1 else 0.8), uhr()
        self.zusatz = 0.0                       # Kalibriergewicht in g (Tests)

    def roh(self):
        tage = (self.uhr() - self.t0) / 86400
        gramm = self.start * (1 - min(0.35, 0.012 * tage)) + self.zusatz
        import random
        return gramm + random.uniform(-0.3, 0.3)
