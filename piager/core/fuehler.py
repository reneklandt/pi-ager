# -*- coding: utf-8 -*-
"""
Fleischfuehler und Stromsensor am MCP3204 (wie Original pi_ager_mcp3204.py / mcp3204.py).

Der MCP3204 haengt am SPI1 (dtoverlay=spi1-1cs,cs0_pin=16: MISO 19, MOSI 20, SCLK 21, CS 16),
spidev(1, 0) mit 100 kHz. Fuehler 1-4 = Kanal 0-3. Am Fuehler 4 kann statt eines Thermometers
der Stromsensor LEM HO 6-P (AC oder DC) stecken - er misst den Strom des Kompressors.

Umrechnung wie im Original:
  Thermometer: roh = Mittel; ungueltig < 15 oder > 4080; roh = 4095 - roh
               R = 47 * (4096 / roh - 1); v = ln(R / Rn); T = 1 / (a + b*v + c*v^2) - 273
  Strom AC:    nAverage Messungen, v = roh * 3,3 / 4095 - Referenzspannung,
               I = v / Empfindlichkeit / Windungen * 1000, Effektivwert
  Strom DC:    Mittel, gleiche Umrechnung
"""
import collections
import math
import threading

# (Nummer, Name, a, b, c, Rn) bzw. (Nummer, Name, Art, Referenzspannung, Empfindlichkeit, Windungen, Messungen)
THERMOMETER = (
    (1, 'Fantast', 0.003355834, 0.00025698192, 1.6391056e-06, 50.08),
    (2, 'MAVERICK', 0.003356158, 0.00022237925, 2.652016e-06, 1004.0),
    (3, 'iGrill2', 0.0033562424, 0.00025319218, 2.7988397e-06, 99.61),
    (4, 'ThermoWorks', 0.0033556417, 0.0002519145, 2.360696e-06, 97.31),
    (5, 'ET-73', 0.00335672, 0.000291888, 4.39054e-06, 200.0),
    (6, 'PERFEKTION', 0.003356199, 0.00024352911, 3.4519389e-06, 200.1),
    (7, '100K6A1B', 0.00335639, 0.000241116, 2.43362e-06, 100.0),
    (8, 'FANTAST_NEU', 0.00334519, 0.000243825, 2.61726e-06, 220.0),
    (9, '100K3950', 0.0033527432, 0.00025977101, 3.693425e-06, 100.0),
    (10, 'Inkbird', 0.0033552456, 0.00025608666, 1.9317204e-06, 48.59),
    (11, '5K3A1B', 0.0033555, 0.000257, 2.43e-06, 5.0),
    (12, 'ET-735', 0.0033566373, 0.00019664428, 9.6248678e-07, 998.9),
    (13, 'Acurite', 0.0033555291, 0.00025249073, 2.5667292e-06, 50.21),
    (14, 'ODC', 0.0033538614, 0.00022352517, 2.4382337e-06, 1000.0),
    (15, 'Santos', 0.0033561093, 0.00023552814, 2.1375541e-06, 200.82),
    (16, 'SmokeMAX', 0.0033561946, 0.0002550005, 2.5976258e-06, 99.645),
    (17, 'Weber_6743', 0.0033558796, 0.00027111149, 3.1838428e-06, 102.315),
)
STROM = (
    (18, 'LEM-HO6P-AC', 'AC', 1.651, 82.9, 3, 100),
    (19, 'LEM-HO6P-DC', 'DC', 1.6672, 76.67, 3, 50),
)
TYPEN = {0: '------'} | {t[0]: t[1] for t in THERMOMETER} | {t[0]: t[1] for t in STROM}
AUSWAHL = tuple((n, name if n else 'kein Fühler') for n, name in sorted(TYPEN.items()))
AUSWAHL_STROM = AUSWAHL                         # Fuehler 4: auch Stromsensor
AUSWAHL_THERMO = tuple(a for a in AUSWAHL if a[0] < 18)
_TH = {t[0]: t[2:] for t in THERMOMETER}
_ST = {t[0]: t[2:] for t in STROM}
MITTEL_THERMO = 8               # Original readAverage


def ist_strom(typ):
    return int(typ) in _ST


def temperatur(roh, typ):
    """Rohwert (0-4095, Mittel) -> °C oder None (Fuehler fehlt / Kurzschluss)"""
    if int(typ) not in _TH or roh is None:
        return None
    if roh < 15 or roh > 4080:
        return None
    a, b, c, rn = _TH[int(typ)]
    roh = 4095 - roh
    try:
        r = 47.0 * (4096.0 / roh - 1)
        v = math.log(r / rn)
        return round(1.0 / (a + b * v + c * v * v) - 273, 1)
    except (ValueError, ZeroDivisionError):
        return None


def strom(rohwerte, typ):
    """Liste von Rohwerten -> Strom in A (AC: Effektivwert, DC: Mittel)"""
    if int(typ) not in _ST or not rohwerte:
        return None
    art, ref, empf, windungen, _ = _ST[int(typ)]
    werte = [(r * 3.3 / 4095 - ref) / empf / windungen * 1000 for r in rohwerte]
    if art == 'AC':
        return round(math.sqrt(sum(w * w for w in werte) / len(werte)), 2)
    return round(sum(werte) / len(werte), 2)


def roh_aus_temperatur(t, typ):
    """Umkehrung fuer Simulation und Tests"""
    a, b, c, rn = _TH[int(typ)]
    tk = t + 273
    # 1/T = a + b v + c v^2  ->  c v^2 + b v + (a - 1/T) = 0
    d = b * b - 4 * c * (a - 1 / tk)
    v = (-b + math.sqrt(d)) / (2 * c)
    r = rn * math.exp(v)
    roh = 4096.0 / (r / 47.0 + 1)
    return max(0, min(4095, int(round(4095 - roh))))


def roh_aus_strom(i, typ, phase=0.0):
    art, ref, empf, windungen, _ = _ST[int(typ)]
    if art == 'AC':
        i = i * math.sqrt(2) * math.sin(phase)
    return max(0, min(4095, int(round((i / 1000 * empf * windungen + ref) * 4095 / 3.3))))


class Mcp3204:
    """MCP3204 an SPI1 wie im Original (spidev, Mode 0, 100 kHz)"""

    def __init__(self, bus=1, geraet=0):
        import spidev
        self.spi = spidev.SpiDev()
        self.spi.open(bus, geraet)
        self.spi.max_speed_hz = 100000
        self.spi.mode = 0
        self._lock = threading.Lock()

    def lesen(self, kanal):
        cmd1 = 4 | 2 | ((kanal & 4) >> 2)
        cmd2 = (kanal & 3) << 6
        with self._lock:
            r = self.spi.xfer2([cmd1, cmd2, 0])
        return ((r[1] & 15) << 8) + r[2]

    def schliessen(self):
        try:
            self.spi.close()
        except Exception:
            pass


class Fuehler:
    """liest die vier Kanaele; Fehler beim Oeffnen = keine Fuehler (kein Abbruch der Regelung)"""

    def __init__(self, adc=None):
        self.adc = adc
        self.fehler = None

    def _adc(self):
        if self.adc is None and self.fehler is None:
            try:
                self.adc = Mcp3204()
            except Exception as e:                 # spidev fehlt, SPI1 nicht eingeschaltet
                self.fehler = f'MCP3204 nicht ansprechbar ({type(e).__name__}: {e}) – SPI1 eingeschaltet?'
        return self.adc

    def lesen(self, typen):
        """typen: [typ1..typ4] -> {'fleisch1'..'fleisch4': °C/None, 'strom': A/None}"""
        erg = {f'fleisch{i + 1}': None for i in range(4)}
        erg['strom'] = None
        if not any(int(t) for t in typen):
            return erg
        adc = self._adc()
        if adc is None:
            return erg
        for i, typ in enumerate(typen):
            typ = int(typ)
            if not typ:
                continue
            try:
                if ist_strom(typ):
                    n = _ST[typ][4]
                    erg['strom'] = strom([adc.lesen(i) for _ in range(n)], typ)
                else:
                    roh = sum(adc.lesen(i) for _ in range(MITTEL_THERMO)) / MITTEL_THERMO
                    erg[f'fleisch{i + 1}'] = temperatur(roh, typ)
            except Exception as e:
                self.fehler = f'Fühler {i + 1}: {type(e).__name__}: {e}'
        return erg


class KuehlerUeberwachung:
    """Original pi_ager_loop: die letzten 3 Schaltzustaende des Kompressors.
    Alle aus, aber Strom > Schwelle  -> 'kuehler_aus' (Kompressor laeuft, obwohl aus: Relais klebt)
    Alle an,  aber Strom <= Schwelle -> 'kuehler_an'  (Kompressor laeuft nicht: Sicherung, Thermostat, Kabel)
    Wiederholung alle 'wiederholen' Minuten, solange der Fehler besteht."""

    def __init__(self):
        self.fifo = collections.deque(maxlen=3)
        self.letzte = {'kuehler_aus': None, 'kuehler_an': None}

    def pruefen(self, jetzt, kuehlen, strom_a, schwelle, wiederholen_min):
        """-> Liste [(art, aktiv, text, erneut)]"""
        self.fifo.append(1 if kuehlen else -1)
        aus = an = False
        if strom_a is not None and len(self.fifo) == 3:
            aus = all(x == -1 for x in self.fifo) and strom_a > schwelle
            an = all(x == 1 for x in self.fifo) and strom_a <= schwelle
        erg = []
        a = '–' if strom_a is None else f'{strom_a:.1f}'.replace('.', ',')
        for art, aktiv, text in (
                ('kuehler_aus', aus, f'Kompressor ist aus, aber es fließen {a} A (Relais klebt?)'),
                ('kuehler_an', an, f'Kompressor ist an, aber es fließen nur {a} A – Kühlung läuft nicht')):
            erneut = False
            if aktiv:
                if self.letzte[art] is None:
                    self.letzte[art] = jetzt
                elif wiederholen_min and jetzt - self.letzte[art] >= wiederholen_min * 60:
                    self.letzte[art] = jetzt
                    erneut = True
            else:
                self.letzte[art] = None
            erg.append((art, aktiv, text, erneut))
        return erg
