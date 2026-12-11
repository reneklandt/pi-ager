# -*- coding: utf-8 -*-
"""
Hardware: Relais, Eingaenge, Summer.

Pinbelegung wie das Original-Platinenlayout (BCM). Relais sind aktiv LOW
(Pin 0 = Relais an), der Summer aktiv HIGH.

Zwei Umsetzungen mit gleicher Schnittstelle:
  GpioHardware  echter Raspberry Pi (RPi.GPIO oder lgpio)
  SimHardware   Schrankmodell aus piager.sim (Emulator, Tests) - PIAGER_HARDWARE=sim
"""
import os
import threading
import time

RELAIS = {'heizung': 3, 'kuehlen': 4, 'befeuchter': 18, 'abluft': 23, 'umluft': 24,
          'uv': 25, 'licht': 8, 'entfeuchter': 7}
SUMMER = 13
EINGAENGE = {'akku_ok': 11, 'netz_ok': 26, 'schalter_zu': 22}   # Schalter (Original: "manueller Schalter") nach Masse = zu


class GpioHardware:
    def __init__(self):
        import RPi.GPIO as gpio      # auf Bookworm: python3-rpi-lgpio stellt diese Schnittstelle bereit
        self.gpio = gpio
        gpio.setwarnings(False)
        gpio.setmode(gpio.BCM)
        for pin in RELAIS.values():
            gpio.setup(pin, gpio.OUT, initial=gpio.HIGH)
        gpio.setup(SUMMER, gpio.OUT, initial=gpio.LOW)
        for name, pin in EINGAENGE.items():
            gpio.setup(pin, gpio.IN, pull_up_down=gpio.PUD_UP)
        self.zustand = {n: False for n in RELAIS}

    def setze(self, name, an):
        if self.zustand.get(name) != an:
            self.gpio.output(RELAIS[name], self.gpio.LOW if an else self.gpio.HIGH)
            self.zustand[name] = an

    def summer(self, an):
        self.gpio.output(SUMMER, self.gpio.HIGH if an else self.gpio.LOW)

    def eingaenge(self):
        lies = lambda n: self.gpio.input(EINGAENGE[n])
        return {'akku_ok': lies('akku_ok') == 1, 'netz_ok': lies('netz_ok') == 1, 'schalter_zu': lies('schalter_zu') == 0}

    def alles_aus(self):
        for n in RELAIS:
            self.setze(n, False)
        self.summer(False)

    def schliessen(self):
        self.alles_aus()
        self.gpio.cleanup()


class SimHardware:
    """Relais wirken auf das Schrankmodell; Sensoren lesen daraus. PIAGER_TEMPO = Zeitraffer."""

    def __init__(self, manuell=False, aussen_mittel=None, start_t=None, start_zeit=None, rh_aussen=55.0):
        from ..sim.anlage import Aussen, Schrank
        from ..control.feuchte import abs_feuchte
        self.manuell = manuell              # True: Modellzeit laeuft nur per vorspulen() (Simulation, Tests)
        self.tempo = float(os.environ.get('PIAGER_TEMPO', '1'))
        self.aussen = Aussen(mittel=aussen_mittel if aussen_mittel is not None else
                             float(os.environ.get('PIAGER_SIM_AUSSEN', '18')), amplitude=4.0, rh=rh_aussen)
        if start_t is None:
            start_t = float(os.environ.get('PIAGER_SIM_START', '16'))
        self.schrank = Schrank(t=start_t, t_masse=start_t, t_verdampfer=start_t, t_heizung=start_t, t_sensor=start_t,
                               rh_max=float(os.environ.get('PIAGER_SIM_RH_MAX', '93')))
        self.schrank.ah = abs_feuchte(start_t, 75)
        self.schrank.rh_sensor = self.schrank.rh()
        self.zustand = {n: False for n in RELAIS}
        self.summer_an = False
        self.ueberschreiben = {}          # Eingaenge fuer Tests, z. B. {'netz_ok': False}
        self._sim_zeit = start_zeit if start_zeit is not None else time.time()
        self._echt = time.monotonic()
        self._lock = threading.Lock()

    def jetzt(self):
        """Modellzeit (Unix-Sekunden, im Zeitraffer)"""
        with self._lock:
            return self._sim_zeit

    def zeit_setzen(self, zeit):
        """Modellzeit vorstellen (Emulator-Neustart): ohne das Schrankmodell durchzurechnen"""
        with self._lock:
            self._sim_zeit = float(zeit)
            self._echt = time.monotonic()

    def fortschreiben(self):
        if self.manuell:
            return
        with self._lock:
            echt = time.monotonic()
            dt = (echt - self._echt) * self.tempo
            self._echt = echt
            self._weiter(dt)

    def vorspulen(self, dt):
        with self._lock:
            self._weiter(dt)

    def _weiter(self, dt):
            while dt > 0:
                schritt = min(5.0, dt)
                self._sim_zeit += schritt
                ta = self.aussen.temperatur(self._sim_zeit % 86400)
                self.schrank.schritt(schritt, ta, self.aussen.rh, self.zustand['kuehlen'], self.zustand['heizung'],
                                     self.zustand['befeuchter'], self.zustand['abluft'], self.zustand['entfeuchter'],
                                     self.zustand['umluft'])
                dt -= schritt

    def messen_innen(self):
        self.fortschreiben()
        return round(self.schrank.t_sensor, 2), round(self.schrank.rh_sensor, 1)

    def messen_aussen(self):
        return round(self.aussen.temperatur(self.jetzt() % 86400), 2), self.aussen.rh

    def setze(self, name, an):
        self.fortschreiben()
        self.zustand[name] = an

    def summer(self, an):
        self.summer_an = an

    def eingaenge(self):
        e = {'akku_ok': True, 'netz_ok': True, 'schalter_zu': True}
        e.update(self.ueberschreiben)
        return e

    def alles_aus(self):
        for n in RELAIS:
            self.zustand[n] = False
        self.summer_an = False

    def schliessen(self):
        self.alles_aus()


def erzeugen():
    if os.environ.get('PIAGER_HARDWARE', '') == 'sim':
        return SimHardware()
    return GpioHardware()
