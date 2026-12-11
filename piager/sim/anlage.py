# -*- coding: utf-8 -*-
"""
Physikalisches Schrankmodell fuer Simulation und Emulator.

Bewusst mit den Traegheiten, die im echten Kuehlschrank das "Nachlaufen" verursachen:
- Verdampfer: kuehlt nach dem Abschalten des Kompressors noch nach (gespeicherte Kaelte),
- Heizelement: gibt nach dem Abschalten Restwaerme ab,
- Fleisch/Waende: grosse Waermekapazitaet, gekoppelt an die Luft,
- Sensor: traege (Zeitkonstante 40 s),
- Feuchte als absolute Feuchte: Kuehlen erhoeht kurz die relative Feuchte, der Verdampfer
  kondensiert Wasser aus, das Fleisch gibt Wasser ab, der Befeuchter vernebelt mit Nachlauf,
  die Abluft tauscht mit der Aussenluft.
- Vereisung: Was unter 0 °C am Verdampfer kondensiert, friert dort an. Eis isoliert, die Kuehlleistung sinkt
  (Faktor 1 / (1 + eis / EIS_REF)). Abgetaut wird nur, wenn der Verdampfer waermer als 0 °C ist - die
  Schmelzwaerme kuehlt dabei die Luft. Bei 2-4 °C Solltemperatur reichen die Kompressorpausen dafuer kaum.
"""
import math
import os
from dataclasses import dataclass

# Schrankprofile: (Waermeeintrag durch die Waende, Kaelteleistung Verdampfer->Luft), beide je K und Minute.
# 'einfach': schlecht gedaemmt, schwacher Verdampfer - kuehlt oft (bisheriges Modell).
# 'gut': gut gedaemmter Kuehlschrank - kuehlt selten und kurz, wie es Pi-Ager-Schraenke in der Praxis tun.
# Auswahl ueber PIAGER_SIM_SCHRANK oder Schrank(profil=...).
PROFILE = {'einfach': (0.004, 0.020), 'gut': (0.0022, 0.028)}

from ..control.feuchte import abs_feuchte


def saettigung_abs(t):
    return abs_feuchte(t, 100.0)


@dataclass
class Aussen:
    mittel: float = 20.0
    amplitude: float = 4.0          # Tag/Nacht
    rh: float = 55.0

    def temperatur(self, sek):
        return self.mittel + self.amplitude * math.sin(2 * math.pi * (sek / 86400.0 - 0.375))


@dataclass
class Schrank:
    t: float = 14.0                  # Luft
    t_masse: float = 14.0            # Fleisch + Waende
    t_verdampfer: float = 14.0
    t_heizung: float = 14.0
    ah: float = 9.0                  # absolute Feuchte g/m3
    nebel: float = 0.0               # Nebel im Schrank (Nachlauf Befeuchter)
    t_sensor: float = 14.0
    rh_sensor: float = 80.0
    rh_max: float = 95.0             # mehr schafft der Befeuchter nicht (Verluste)
    leistung_befeuchter: float = 0.6  # g/m3 je Minute
    eis: float = 0.0                 # Eis am Verdampfer (g/m3 Schrankvolumen)
    vereisung: bool = True
    profil: str = ''                 # '' = PIAGER_SIM_SCHRANK bzw. 'einfach'

    EIS_REF = 60.0                  # ~1 Tag Kuehlbetrieb bei 3 °C bis zu einem Drittel weniger Leistung

    def __post_init__(self):
        self.profil = self.profil or os.environ.get('PIAGER_SIM_SCHRANK', 'einfach')
        self.waermeeintrag, self.kaelteleistung = PROFILE.get(self.profil, PROFILE['einfach'])

    def eisfaktor(self):
        return 1.0 / (1.0 + self.eis / self.EIS_REF) if self.vereisung else 1.0

    def rh(self):
        return min(100.0, 100.0 * self.ah / saettigung_abs(self.t))

    def schritt(self, dt, aussen_t, aussen_rh, kuehlen, heizen, befeuchten, abluft, entfeuchter, umluft=True):
        m = dt / 60.0                                   # Minuten
        # Verdampfer / Heizelement (Traegheit)
        ziel_v = -8.0 if kuehlen else self.t
        self.t_verdampfer += (ziel_v - self.t_verdampfer) * min(1, m / (2.0 if kuehlen else 6.0))
        f_eis = self.eisfaktor()
        schmelzen = 0.0
        if self.eis > 0 and not kuehlen and self.t_verdampfer > -0.5:
            # Eis haelt den Verdampfer bei 0 °C, bis es geschmolzen ist. Die Waerme kommt aus der Luft (mit Umluft
            # deutlich mehr) und von der Heizung, die im Pi-Ager nahe am Verdampfer sitzt.
            q = 0.05 * max(0.0, self.t) * (1.0 if umluft else 0.1)
            if heizen:
                q += 0.02 * max(0.0, self.t_heizung)
            schmelzen = min(self.eis, q * m)
            self.eis -= schmelzen
            if self.eis > 0.05:
                self.t_verdampfer = min(self.t_verdampfer, 0.3)
        ziel_h = 70.0 if heizen else self.t
        self.t_heizung += (ziel_h - self.t_heizung) * min(1, m / (1.5 if heizen else 4.0))
        luefter = 1.0 if (umluft or kuehlen or heizen) else 0.4
        # Waermestroeme (K/min auf die Luft)
        dT = (self.kaelteleistung * f_eis * (self.t_verdampfer - self.t) * luefter
              - 0.05 * schmelzen / max(m, 1e-9)
              + 0.006 * (self.t_heizung - self.t) * luefter
              + 0.050 * (self.t_masse - self.t)
              + self.waermeeintrag * (aussen_t - self.t)
              + (0.08 * (aussen_t - self.t) if abluft else 0.0))
        self.t += dT * m
        self.t_masse += 0.006 * (self.t - self.t_masse) * m
        # Feuchte
        sat = saettigung_abs(self.t)
        rh = self.ah / sat
        d_ah = 0.010 * (1.0 - rh) * sat                 # Fleisch gibt Wasser ab (mehr bei trockener Luft)
        if befeuchten:
            self.nebel += self.leistung_befeuchter * max(0.0, (self.rh_max / 100.0 - rh) * 8) * m
        verdunstet = self.nebel * min(1, m / 1.5)       # Nebel verdunstet mit ~1,5 min Verzoegerung
        self.nebel -= verdunstet
        d_ah_neb = verdunstet / max(m, 1e-9)
        sat_v = saettigung_abs(self.t_verdampfer)
        if self.ah > sat_v:                             # Kondensation am kalten Verdampfer
            kond = 0.03 * f_eis * (self.ah - sat_v) * luefter
            d_ah -= kond
            if self.t_verdampfer < 0 and self.vereisung:
                self.eis += kond * m                    # friert an
        d_ah += 0.05 * schmelzen / max(m, 1e-9)         # wenig Schmelzwasser verdunstet, der Rest laeuft ab
        if entfeuchter:
            d_ah -= 0.04 * self.ah
        if abluft:
            d_ah += 0.10 * (abs_feuchte(aussen_t, aussen_rh) - self.ah)
        d_ah -= 0.002 * (self.ah - abs_feuchte(aussen_t, aussen_rh))   # Undichtigkeit
        self.ah = max(0.5, min(sat * 1.0, self.ah + (d_ah + d_ah_neb) * m))
        # traege Sensoren
        a = min(1, dt / 40.0)
        self.t_sensor += (self.t - self.t_sensor) * a
        self.rh_sensor += (self.rh() - self.rh_sensor) * a
        return self.t_sensor, self.rh_sensor
