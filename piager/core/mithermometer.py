# -*- coding: utf-8 -*-
"""
Empfaenger fuer Xiaomi MiThermometer (LYWSD03MMC u. a.) mit ATC-/pvvx-Firmware ueber Bluetooth LE.

Wie im Original (/opt/ATC_MiThermometer/ATC_xxxxxx.py): Der Sensor sendet seine Werte als Werbedaten
(Service-Data UUID 0x181A), es wird nichts verbunden. Erkannt wird der Sensor an seinem Namen ATC_xxxxxx
(die letzten drei Bytes der MAC, die mit A4:C1:38 beginnt) oder direkt an der MAC.

Formate der Service-Data 0x181A:
  pvvx "custom" (15 Byte): MAC (6, umgekehrt) | Temp int16 LE /100 | Feuchte uint16 LE /100 | Akku mV uint16 LE |
                           Akku % | Zaehler | Flags      <- Standard der pvvx-Firmware, wie im Original ausgewertet
  ATC1441       (13 Byte): MAC (6) | Temp int16 BE /10 | Feuchte % | Akku % | Akku mV uint16 BE | Zaehler
Zusaetzlich (neu, nicht im Original): BTHome v2 unverschluesselt (Service-Data UUID 0xFCD2) - neuere
pvvx-Firmware sendet das ab Werk. Teilpakete werden je Sensor zusammengefuehrt.

Die Werte landen in /run/pi-ager/mithermometer.json; der Regeldienst liest sie dort (sensoren.MiThermometer).
Der Dienst wartet still, solange kein Sensor auf "mithermometer" steht.

Aufruf:  python3 -m piager.core.mithermometer            Dienst
         python3 -m piager.core.mithermometer --suchen   30 s lang alle ATC-Sensoren in Reichweite anzeigen
"""
import asyncio
import json
import logging
import os
import struct
import sys
import time

from . import pfade

log = logging.getLogger('piager.mithermometer')
UUID_181A = '0000181a-0000-1000-8000-00805f9b34fb'
UUID_FCD2 = '0000fcd2-0000-1000-8000-00805f9b34fb'
# BTHome-Objekte: Kennung -> (Laenge, Feld, Format, Faktor)
_BTHOME = {0x00: (1, None, '<B', 1), 0x01: (1, 'akku_prozent', '<B', 1), 0x02: (2, 'temperatur', '<h', 0.01),
           0x03: (2, 'feuchte', '<H', 0.01), 0x0C: (2, 'akku_v', '<H', 0.001), 0x2E: (1, 'feuchte', '<B', 1),
           0x45: (2, 'temperatur', '<h', 0.1), 0x10: (1, None, '<B', 1), 0x11: (1, None, '<B', 1),
           0x2D: (1, None, '<B', 1), 0x3A: (1, None, '<B', 1)}


def adresse(name):
    """'ATC_C4C134' -> 'A4:C1:38:C4:C1:34'; eine MAC wird nur normalisiert; sonst None"""
    name = (name or '').strip()
    if len(name) == 17 and name.count(':') == 5:
        return name.upper()
    if name.upper().startswith('ATC_') and len(name) == 10:
        r = name[4:].upper()
        return f'A4:C1:38:{r[0:2]}:{r[2:4]}:{r[4:6]}'
    return None


def auswerten(daten):
    """Service-Data 0x181A -> dict oder None"""
    d = bytes(daten)
    if len(d) >= 15:                                     # pvvx custom
        mac = ':'.join(f'{b:02X}' for b in reversed(d[0:6]))
        t, rh, mv, proz = struct.unpack_from('<hHHB', d, 6)
        return {'mac': mac, 'temperatur': t / 100.0, 'feuchte': rh / 100.0, 'akku_v': mv / 1000.0, 'akku_prozent': proz}
    if len(d) == 13:                                     # ATC1441
        mac = ':'.join(f'{b:02X}' for b in d[0:6])
        t, rh, proz, mv = struct.unpack_from('>hBBH', d, 6)
        return {'mac': mac, 'temperatur': t / 10.0, 'feuchte': float(rh), 'akku_v': mv / 1000.0, 'akku_prozent': proz}
    return None


def auswerten_bthome(daten):
    """Service-Data 0xFCD2 (BTHome v2, unverschluesselt) -> dict mit den enthaltenen Werten oder None"""
    d = bytes(daten)
    if not d or d[0] & 0x01 or (d[0] >> 5) != 2:          # verschluesselt oder nicht Version 2
        return None
    w, i = {}, 1
    while i < len(d):
        art = _BTHOME.get(d[i])
        if not art or i + 1 + art[0] > len(d):           # unbekanntes Objekt: Rest nicht auswertbar
            break
        laenge, feld, fmt, faktor = art
        if feld:
            wert = struct.unpack_from(fmt, d, i + 1)[0] * faktor
            w[feld] = round(wert, 3) if isinstance(faktor, float) else wert
        i += 1 + laenge
    return w or None


def _schreiben(werte):
    pfad = pfade.datei(pfade.run(), 'mithermometer.json')
    tmp = pfad + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(werte, f)
    os.chmod(tmp, 0o664)
    os.replace(tmp, pfad)


def _gesucht():
    """MAC des eingestellten Sensors oder None (kein Sensor auf mithermometer)"""
    try:
        from ..settings import store
        s = store.laden()['sensoren']
    except Exception as e:                               # Einstellungen kurz nicht lesbar
        log.warning('Einstellungen nicht lesbar: %s', e)
        return None
    if 'mithermometer' not in (s.get('innen'), s.get('aussen')):
        return None
    return adresse(s.get('mithermometer', ''))


async def _lauschen(sekunden, rueckruf):
    from bleak import BleakScanner

    teile = {}                                           # BTHome: Teilpakete je Sensor

    def gesehen(geraet, werbung):
        daten = werbung.service_data or {}
        if UUID_181A in daten:
            w = auswerten(daten[UUID_181A])
        elif UUID_FCD2 in daten:
            t = auswerten_bthome(daten[UUID_FCD2])
            if not t:
                return
            w = teile.setdefault(geraet.address.upper(), {'akku_v': None, 'akku_prozent': None})
            w.update(t)
            if 'temperatur' not in w or 'feuchte' not in w:
                return
            w = dict(w, mac=geraet.address.upper())
        else:
            return
        if w:
            w['name'] = werbung.local_name or geraet.name or ''
            w['rssi'] = werbung.rssi
            rueckruf(geraet.address.upper(), w)

    scanner = BleakScanner(detection_callback=gesehen)
    await scanner.start()
    try:
        await asyncio.sleep(sekunden)
    finally:
        await scanner.stop()


def _akku(w):
    if w.get('akku_v'):
        return f"{w['akku_v']:.2f} V"
    return f"{w['akku_prozent']} %" if w.get('akku_prozent') is not None else '?'


def suchen(sekunden=30):
    gefunden = {}

    def merken(mac, w):
        if mac not in gefunden:
            print(f"{w['name'] or '?':12} {mac}  {w['temperatur']:5.1f} °C  {w['feuchte']:5.1f} %  "
                  f"Akku {_akku(w)}  {w['rssi']} dBm", flush=True)
        gefunden[mac] = w
    print(f'Suche {sekunden} s nach MiThermometern mit ATC/pvvx-Firmware ...', flush=True)
    asyncio.run(_lauschen(sekunden, merken))
    if not gefunden:
        print('Nichts gefunden. Bluetooth an (bluetoothctl show)? Firmware ATC/pvvx mit Werbeformat "custom", "atc1441" oder "BTHome" (unverschlüsselt)?')
    else:
        print('Den Namen (z. B. ATC_C4C134) unter Einstellungen → Sensoren → „MiThermometer“ eintragen.')


def dienst():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    letzte = {'zeit': 0}

    def empfangen(mac, w):
        if mac == ziel[0]:
            w['zeit'] = time.time()
            _schreiben(w)
            if time.time() - letzte['zeit'] > 600:
                log.info('MiThermometer %s: %.1f °C, %.1f %%, Akku %s', mac, w['temperatur'], w['feuchte'], _akku(w))
                letzte['zeit'] = time.time()

    ziel = [None]
    fehler = 0
    while True:
        ziel[0] = _gesucht()
        if not ziel[0]:
            time.sleep(60)                               # kein MiThermometer eingestellt
            continue
        try:
            asyncio.run(_lauschen(60, empfangen))        # alle 60 s Einstellungen neu lesen
            fehler = 0
        except Exception as e:                           # Bluetooth aus, Adapter belegt ...
            fehler += 1
            log.warning('Bluetooth: %s', e)
            time.sleep(min(300, 10 * fehler))


if __name__ == '__main__':
    if '--suchen' in sys.argv:
        suchen()
    else:
        dienst()
