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

    def gesehen(geraet, werbung):
        roh = (werbung.service_data or {}).get(UUID_181A)
        if roh is None:
            return
        w = auswerten(roh)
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


def suchen(sekunden=30):
    gefunden = {}

    def merken(mac, w):
        if mac not in gefunden:
            print(f"{w['name'] or '?':12} {mac}  {w['temperatur']:5.1f} °C  {w['feuchte']:5.1f} %  "
                  f"Akku {w['akku_v']:.2f} V  {w['rssi']} dBm", flush=True)
        gefunden[mac] = w
    print(f'Suche {sekunden} s nach MiThermometern mit ATC/pvvx-Firmware ...', flush=True)
    asyncio.run(_lauschen(sekunden, merken))
    if not gefunden:
        print('Nichts gefunden. Bluetooth an (bluetoothctl show)? Firmware ATC/pvvx mit Werbeformat "custom" oder "atc1441"?')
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
                log.info('MiThermometer %s: %.1f °C, %.1f %%, Akku %.2f V', mac, w['temperatur'], w['feuchte'], w['akku_v'])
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
