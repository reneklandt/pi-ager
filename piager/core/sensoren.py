# -*- coding: utf-8 -*-
"""
Klimasensoren (Temperatur und Feuchte) - neu geschriebene Treiber.

I2C (smbus2, Bus 3 = GPIO 17/27 wie im Original): SHT3x/SHT85 (0x44/0x45), SHT4x (0x44/0x45/0x46), AHT10/AHT2x/AHT30 (0x38/0x39).
Andere: DHT11/DHT22 (adafruit_dht), SHT75 (pi_sht1x), Sim (Schrankmodell), MiThermometer
(Werte aus /run/pi-ager/mithermometer.json, geschrieben vom BLE-Empfaenger).

Jeder Sensor liefert (temperatur, feuchte) oder wirft SensorFehler. Messer() glaettet
Ausreisser (Median der letzten 3 Messungen) und meldet Ausfall erst nach mehreren Fehlern.
"""
import json
import os
import time

from . import pfade

TYPEN = (
    ('sht3x', 'SHT3x (0x44)'), ('sht3x_45', 'SHT3x (0x45)'), ('sht85', 'SHT85'),
    ('sht4x_a', 'SHT4x-A (0x44)'), ('sht4x_b', 'SHT4x-B (0x45)'), ('sht4x_c', 'SHT4x-C (0x46)'),
    ('aht1x', 'AHT1x (0x38)'), ('aht1x_39', 'AHT1x (0x39)'), ('aht2x', 'AHT2x'), ('aht30', 'AHT30'),
    ('dht11', 'DHT11'), ('dht22', 'DHT22'), ('sht75', 'SHT75'), ('mithermometer', 'Xiaomi MiThermometer (BLE)'),
)
# Nummern aus Pi-Ager 4.x (config.sensortype / secondsensortype)
ALT_NUMMERN = {1: 'dht11', 2: 'dht22', 3: 'sht75', 4: 'sht85', 5: 'sht3x', 6: 'sht3x_45', 7: 'aht1x', 8: 'aht1x_39',
               9: 'aht2x', 10: 'aht30', 11: 'sht4x_a', 12: 'sht4x_b', 13: 'sht4x_c', 14: 'mithermometer'}


class SensorFehler(Exception):
    pass


def _crc8(daten):
    crc = 0xFF
    for b in daten:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) if crc & 0x80 else (crc << 1)
        crc &= 0xFF
    return crc


# Wie im Original: Sensorbus ist ein Software-I2C (Bus 3) an GPIO 17 (SDA) / 27 (SCL), Stecker "Sensor" der Platine.
# /boot/firmware/config.txt: dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27
# Der Hardware-Bus 1 (GPIO 2/3) bleibt aus - GPIO 3 schaltet das Heizungsrelais.
I2C_BUS = int(os.environ.get('PIAGER_I2C_BUS', '3'))


class _I2C:
    def __init__(self, adresse, bus=None):
        from smbus2 import i2c_msg
        self.nummer = I2C_BUS if bus is None else bus
        self.adresse, self.msg = adresse, i2c_msg
        self.bus = None
        try:
            self._offen()
        except (OSError, SensorFehler):
            pass                    # Bus fehlt (noch): beim Lesen erneut versuchen, Fehler zeigt der Messer

    def _offen(self):
        # Erst beim Lesen oeffnen: fehlt /dev/i2c-3 (Overlay oder i2c-dev nicht geladen), darf der Regeldienst
        # nicht abbrechen - er meldet dann „Schranksensor liefert keine Werte“ und geht in den Notbetrieb.
        if self.bus is None:
            from smbus2 import SMBus
            if not os.path.exists(f'/dev/i2c-{self.nummer}'):
                raise SensorFehler(f'/dev/i2c-{self.nummer} fehlt (Sensorbus in config.txt und Modul i2c-dev prüfen)')
            self.bus = SMBus(self.nummer)
        return self.bus

    def schreiben(self, daten):
        self._offen().i2c_rdwr(self.msg.write(self.adresse, daten))

    def lesen(self, laenge):
        m = self.msg.read(self.adresse, laenge)
        self._offen().i2c_rdwr(m)
        return list(m)


class SHT3x(_I2C):
    def lesen_werte(self):
        self.schreiben([0x2C, 0x06])            # Einzelmessung, hohe Wiederholgenauigkeit
        time.sleep(0.02)
        d = self.lesen(6)
        if _crc8(d[0:2]) != d[2] or _crc8(d[3:5]) != d[5]:
            raise SensorFehler('CRC')
        t = -45 + 175 * ((d[0] << 8) | d[1]) / 65535.0
        rh = 100 * ((d[3] << 8) | d[4]) / 65535.0
        return t, rh


class SHT4x(_I2C):
    def lesen_werte(self):
        self.schreiben([0xFD])
        time.sleep(0.02)
        d = self.lesen(6)
        if _crc8(d[0:2]) != d[2] or _crc8(d[3:5]) != d[5]:
            raise SensorFehler('CRC')
        t = -45 + 175 * ((d[0] << 8) | d[1]) / 65535.0
        rh = -6 + 125 * ((d[3] << 8) | d[4]) / 65535.0
        return t, min(100.0, max(0.0, rh))


class AHT(_I2C):
    def __init__(self, adresse, aht10=False):
        super().__init__(adresse)
        self.aht10 = aht10
        self._init()

    def _init(self):
        self.schreiben([0xBA])                   # Soft-Reset
        time.sleep(0.02)
        self.schreiben([0xE1, 0x08, 0x00] if self.aht10 else [0xBE, 0x08, 0x00])
        time.sleep(0.02)

    def lesen_werte(self):
        self.schreiben([0xAC, 0x33, 0x00])
        time.sleep(0.08)
        d = self.lesen(7)
        if d[0] & 0x80:
            raise SensorFehler('beschäftigt')
        if not self.aht10 and _crc8(d[0:6]) != d[6]:
            raise SensorFehler('CRC')
        h = (d[1] << 12) | (d[2] << 4) | (d[3] >> 4)
        tt = ((d[3] & 0x0F) << 16) | (d[4] << 8) | d[5]
        return tt / 1048576.0 * 200 - 50, h / 1048576.0 * 100


class DHT:
    def __init__(self, typ, pin=17):
        import adafruit_dht
        import board
        self.geraet = (adafruit_dht.DHT11 if typ == 'dht11' else adafruit_dht.DHT22)(getattr(board, f'D{pin}'))

    def lesen_werte(self):
        for _ in range(3):
            try:
                t, rh = self.geraet.temperature, self.geraet.humidity
                if t is not None and rh is not None:
                    return float(t), float(rh)
            except RuntimeError:
                time.sleep(2)
        raise SensorFehler('keine Antwort')


class SHT75:
    def __init__(self, daten=17, takt=27):
        from pi_sht1x import SHT1x
        import RPi.GPIO as gpio
        self.klasse, self.gpio, self.pins = SHT1x, gpio, (daten, takt)

    def lesen_werte(self):
        with self.klasse(*self.pins, gpio_mode=self.gpio.BCM) as s:
            return float(s.read_temperature()), float(s.read_humidity())


MI_ZEITGRENZE = 120          # s ohne neue Werbedaten = Sensor ausgefallen (Original Mi_Timeout)


# Knopfzelle CR2032: neu etwa 3,0 V, die pvvx-Firmware zeigt ab 2,2 V 0 %. Warnung unter 2,3 V (oder <= 10 %),
# Ende der Warnung erst ueber 2,5 V, damit sie bei Kaelte/Funklast nicht flattert.
MI_AKKU_SCHWACH_V, MI_AKKU_GUT_V, MI_AKKU_SCHWACH_PROZENT = 2.3, 2.5, 10


def mi_akku_schwach(akku, bisher=False):
    """True/False fuer die Meldung 'mi_akku', None wenn unbekannt"""
    if not akku:
        return None
    v, p = akku.get('v'), akku.get('prozent')
    if v:
        return v < (MI_AKKU_GUT_V if bisher else MI_AKKU_SCHWACH_V)
    if p is not None:
        return p <= (MI_AKKU_SCHWACH_PROZENT + 10 if bisher else MI_AKKU_SCHWACH_PROZENT)
    return None


class MiThermometer:
    def __init__(self, datei='mithermometer.json'):
        self.datei = datei

    akku = None                                  # {'v': 2.95, 'prozent': 87} aus der letzten Werbung

    def lesen_werte(self):
        try:
            with open(os.path.join(pfade.run(), self.datei)) as f:
                d = json.load(f)
        except (OSError, ValueError):
            raise SensorFehler('keine Daten')
        if time.time() - d.get('zeit', 0) > MI_ZEITGRENZE:
            raise SensorFehler('Daten zu alt')
        if d.get('akku_v') or d.get('akku_prozent') is not None:
            self.akku = {'v': d.get('akku_v') or None, 'prozent': d.get('akku_prozent')}
        return float(d['temperatur']), float(d['feuchte'])


class SimInnen:
    def __init__(self, hw):
        self.hw = hw

    def lesen_werte(self):
        return self.hw.messen_innen()


class SimAussen:
    def __init__(self, hw):
        self.hw = hw

    def lesen_werte(self):
        return self.hw.messen_aussen()


def erzeugen(typ, hw=None, aussen=False):
    if not typ or typ == 'aus':
        return None
    if os.environ.get('PIAGER_HARDWARE') == 'sim':
        return SimAussen(hw) if aussen else SimInnen(hw)
    if typ in ('sht3x', 'sht85'):
        return SHT3x(0x44)
    if typ == 'sht3x_45':
        return SHT3x(0x45)
    if typ.startswith('sht4x_'):
        return SHT4x({'a': 0x44, 'b': 0x45, 'c': 0x46}[typ[-1]])
    if typ in ('aht1x', 'aht1x_39'):
        return AHT(0x39 if typ.endswith('39') else 0x38, aht10=True)
    if typ in ('aht2x', 'aht30'):
        return AHT(0x38)
    if typ in ('dht11', 'dht22'):
        return DHT(typ)
    if typ == 'sht75':
        return SHT75()
    if typ == 'mithermometer':
        return MiThermometer() if aussen else MiThermometer('mithermometer_innen.json')
    raise ValueError(f'unbekannter Sensortyp {typ}')


class Fehlt:
    """Platzhalter, wenn sich ein Sensor nicht anlegen laesst: liefert bei jedem Lesen den Grund als Fehler"""

    def __init__(self, grund):
        self.grund = grund

    def lesen_werte(self):
        raise SensorFehler(self.grund)


def sicher_erzeugen(typ, hw=None, aussen=False):
    try:
        return erzeugen(typ, hw, aussen)
    except Exception as e:      # fehlende Bibliothek oder Bus - Regeldienst laeuft weiter
        return Fehlt(f'{typ}: {e}'[:120])


class Messer:
    """robustes Lesen: Plausibilitaet, Median aus 3, Ausfall erst nach 'grenze' Fehlern in Folge"""

    def __init__(self, sensor, grenze=6):
        self.sensor, self.grenze = sensor, grenze
        self.verlauf = []
        self.fehler_in_folge = 0
        self.letzter_fehler = ''

    def lesen(self):
        if self.sensor is None:
            return None, None
        try:
            t, rh = self.sensor.lesen_werte()
            if not (-40 < t < 85 and 0 <= rh <= 100):
                raise SensorFehler(f'unplausibel {t:.1f} °C {rh:.1f} %')
            self.verlauf = (self.verlauf + [(t, rh)])[-3:]
            self.fehler_in_folge = 0
        except Exception as e:          # Bus- und Bibliotheksfehler
            self.fehler_in_folge += 1
            self.letzter_fehler = str(e)[:120]
        if not self.verlauf or self.fehler_in_folge >= self.grenze:
            return None, None
        ts = sorted(v[0] for v in self.verlauf)
        rs = sorted(v[1] for v in self.verlauf)
        return round(ts[len(ts) // 2], 2), round(rs[len(rs) // 2], 1)
