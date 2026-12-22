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

Die Werte landen in /run/pi-ager/mithermometer.json (außen) und mithermometer_innen.json; der Regeldienst liest sie dort (sensoren.MiThermometer).
Der Dienst wartet still, solange kein Sensor auf "mithermometer" steht.

Geraeteliste (neu, im Original nur ueber die Kommandozeile): Waehrend der Dienst lauscht, merkt er sich alle
Bluetooth-Geraete mit Namen oder MiThermometer-Werten in /run/pi-ager/bluetooth.json. Die Weboberflaeche
fordert ueber /run/pi-ager/bluetooth_suchen eine Suche von 30 s an, auch wenn noch kein Sensor eingestellt ist.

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


def _schreiben(werte, name='mithermometer.json'):
    pfad = pfade.datei(pfade.run(), name)
    tmp = pfad + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(werte, f)
    os.chmod(tmp, 0o664)
    os.replace(tmp, pfad)


def _gesucht():
    """{MAC: [Dateien]} der eingestellten Sensoren (innen und außen), leer ohne MiThermometer"""
    try:
        from ..settings import store
        s = store.laden()['sensoren']
    except Exception as e:                               # Einstellungen kurz nicht lesbar
        log.warning('Einstellungen nicht lesbar: %s', e)
        return {}
    ziele = {}
    for ort, feld, datei in (('innen', 'mithermometer_innen', 'mithermometer_innen.json'),
                             ('aussen', 'mithermometer', 'mithermometer.json')):
        mac = adresse(s.get(feld, '')) if s.get(ort) == 'mithermometer' else None
        if mac:
            ziele.setdefault(mac, []).append(datei)
    return ziele


SUCHDAUER = 30
LISTE_MAX = 40
XIAOMI_WERK = ('LYWSD03MMC', 'MJWSD05MMC', 'LYWSD02', 'MHO-C401', 'CGG1')   # bekannte Modelle mit Werksfirmware


def suche_anfordern(jetzt=None):
    """von der Weboberflaeche: Suche fuer SUCHDAUER Sekunden anfordern"""
    pfad = pfade.datei(pfade.run(), 'bluetooth_suchen')
    with open(pfad + '.tmp', 'w') as f:
        f.write(str(jetzt or time.time()))
    os.replace(pfad + '.tmp', pfad)


def liste_lesen():
    """{'zeit': .., 'suche_bis': .., 'geraete': [..]} oder None"""
    try:
        with open(os.path.join(pfade.run(), 'bluetooth.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _suche_bis():
    """Ende einer angeforderten Suche (Zeitstempel) oder 0"""
    try:
        with open(os.path.join(pfade.run(), 'bluetooth_suchen')) as f:
            return float(f.read().strip() or 0) + SUCHDAUER
    except (OSError, ValueError):
        return 0


def einordnen(name, werte):
    """'mi' = sendet Werte (geflasht), 'werk' = Xiaomi-Sensor mit Werksfirmware, sonst 'sonstig'"""
    if werte:
        return 'mi'
    if any((name or '').upper().startswith(m) for m in XIAOMI_WERK):
        return 'werk'
    return 'sonstig'


class Liste:
    """alle gesehenen Geraete; schreibt bluetooth.json hoechstens alle 2 s"""

    def __init__(self, uhr=time.time, schreiben=True):
        self.uhr, self.schreiben = uhr, schreiben
        self.geraete, self.geschrieben, self.suche_bis, self.fehler = {}, 0, 0, None
        alt = liste_lesen() if schreiben else None
        for g in (alt or {}).get('geraete', []):
            self.geraete[g['mac']] = g

    def merken(self, mac, name, rssi, werte=None):
        g = self.geraete.get(mac, {})
        name = name or g.get('name') or ''
        if not name and not werte and not g:
            return                                       # namenlose Geraete (Handys, Uhren ...) weglassen
        g.update(mac=mac, name=name, rssi=rssi, zeit=self.uhr())
        if werte:
            g.update(temperatur=werte.get('temperatur'), feuchte=werte.get('feuchte'),
                     akku=_akku(werte) if (werte.get('akku_v') or werte.get('akku_prozent') is not None) else None)
        g['art'] = einordnen(name, werte) if werte or g.get('art') != 'mi' else 'mi'
        self.geraete[mac] = g
        self.ablegen()

    def ablegen(self, sofort=False):
        if not self.schreiben or (not sofort and self.uhr() - self.geschrieben < 2):
            return
        grenze = self.uhr() - 3600                       # eine Stunde nicht gesehen: aus der Liste
        alle = [g for g in self.geraete.values() if g.get('zeit', 0) >= grenze]
        alle.sort(key=lambda g: ({'mi': 0, 'werk': 1}.get(g.get('art'), 2), -(g.get('rssi') or -999)))
        self.geraete = {g['mac']: g for g in alle[:LISTE_MAX]}
        _schreiben({'zeit': self.uhr(), 'suche_bis': self.suche_bis, 'fehler': self.fehler,
                    'geraete': alle[:LISTE_MAX]}, 'bluetooth.json')
        self.geschrieben = self.uhr()


async def _lauschen(sekunden, rueckruf, alle=None, abbruch=None):
    from bleak import BleakScanner

    teile = {}                                           # BTHome: Teilpakete je Sensor

    def gesehen(geraet, werbung):
        daten = werbung.service_data or {}
        if alle:
            alle(geraet.address.upper(), werbung.local_name or geraet.name or '', werbung.rssi)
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
            if alle:
                alle(geraet.address.upper(), w['name'], werbung.rssi, w)

    from . import mi_flash
    scanner = BleakScanner(detection_callback=gesehen)
    await scanner.start()
    try:
        ende = time.monotonic() + sekunden
        while time.monotonic() < ende and not mi_flash.auftrag_wartet():   # Flash-/Einstellauftrag: Adapter frei machen
            if abbruch and abbruch():
                break
            await asyncio.sleep(min(1.0, max(0.0, ende - time.monotonic())))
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


SCAN_DAUER = 1800        # s ununterbrochen suchen (bisher 60 s: jeder Neustart der Suche kostet BlueZ/Kernel Fehler)
EINSTELLUNG_PRUEFEN = 30 # s - Sensorname/Auswahl geändert?
FUNKSTILLE = 300         # s ohne Werte vom Sensor: Suche neu starten


CONTROLLER_RESET_NACH = 3  # Fehlversuche in Folge, dann den Bluetooth-Controller zurücksetzen


def controller_zuruecksetzen(run=None):
    """Der Bluetooth-Chip des Pi (UART) bleibt gelegentlich im LE-Scan hängen: Kernel „Unable to disable scanning:
    -16“, BlueZ antwortet dann auf jede Suche „InProgress“ - bis zum Neustart. bluetoothctl power off/on hilft nicht,
    ein HCI-Reset schon (am Gerät 20.12.2026 so geprüft)."""
    import shutil
    import subprocess
    run = run or subprocess.run
    if not shutil.which('hciconfig'):
        log.warning('Bluetooth hängt, hciconfig fehlt - Neustart des Pi hilft')
        return False
    try:
        r = run(['hciconfig', 'hci0', 'reset'], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning('Bluetooth-Controller zurücksetzen: %s', e)
        return False
    log.warning('Bluetooth hing - Controller zurückgesetzt (%s)', 'ok' if r.returncode == 0 else r.stderr.strip())
    time.sleep(3)
    return r.returncode == 0


class _Abbruch:
    """beendet eine laufende Suche vorzeitig: neuer Suchauftrag, geänderter Sensor oder lange Funkstille"""

    def __init__(self, ziel, suche, uhr=time.time, gesucht=None, suche_bis=None):
        self.ziel, self.suche, self.uhr = ziel, suche, uhr
        self.gesucht, self.suche_bis = gesucht or _gesucht, suche_bis or _suche_bis
        self.beginn = self.geprueft = uhr()
        self.empfangen = None

    def __call__(self):
        jetzt = self.uhr()
        if self.suche_bis() > max(self.suche, jetzt):     # neue Suche angefordert
            return True
        if jetzt - self.geprueft >= EINSTELLUNG_PRUEFEN:
            self.geprueft = jetzt
            if self.gesucht() != self.ziel:
                return True
        if self.ziel and jetzt - max(self.beginn, self.empfangen or 0) >= FUNKSTILLE:
            return True
        return False


def dienst():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    letzte = {}                                          # MAC -> Zeit der letzten Protokollzeile
    liste = Liste()
    # EIN Event-Loop für die ganze Laufzeit: bleak hält je Loop eine D-Bus-Verbindung. Mit asyncio.run() je Suche
    # blieb jede Minute eine Verbindung offen, und dbus-daemon staute die Bluetooth-Meldungen dafür (>200 MB).
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    abbruch = [None]

    def empfangen(mac, w):
        if mac in ziel[0]:
            if abbruch[0]:
                abbruch[0].empfangen = time.time()
            w['zeit'] = time.time()
            for datei in ziel[0][mac]:
                _schreiben(w, datei)
            if time.time() - letzte.get(mac, 0) > 600:
                log.info('MiThermometer %s: %.1f °C, %.1f %%, Akku %s', mac, w['temperatur'], w['feuchte'], _akku(w))
                letzte[mac] = time.time()

    ziel = [{}]
    fehler = 0
    from . import mi_flash
    while True:
        a = mi_flash.auftrag_holen()                     # Pruefen, Einstellen, Firmware (Weboberflaeche)
        if a:
            mi_flash.ausfuehren(a, loop)
            continue
        ziel[0] = _gesucht()
        suche = _suche_bis()
        if not ziel[0] and suche <= time.time():
            time.sleep(3)                                # kein Sensor eingestellt: nur auf Suchauftraege achten
            continue
        dauer = SCAN_DAUER if ziel[0] else max(1.0, suche - time.time())
        if ziel[0] and suche > time.time():
            dauer = max(1.0, suche - time.time())         # nach einer Suche gleich wieder normal weiter
        liste.suche_bis = suche if suche > time.time() else 0
        liste.fehler = None
        liste.ablegen(sofort=True)
        try:
            abbruch[0] = _Abbruch(ziel[0], suche)
            loop.run_until_complete(_lauschen(dauer, empfangen, liste.merken, abbruch[0]))
            fehler = 0
        except Exception as e:                           # Bluetooth aus, Adapter belegt ...
            fehler += 1
            log.warning('Bluetooth: %s', e)
            liste.fehler = f'Bluetooth: {e}'
            liste.suche_bis = 0
            liste.ablegen(sofort=True)
            if suche > time.time():                      # Suchauftrag nicht endlos wiederholen
                try:
                    os.remove(os.path.join(pfade.run(), 'bluetooth_suchen'))
                except OSError:
                    pass
            if fehler % CONTROLLER_RESET_NACH == 0:
                controller_zuruecksetzen()
            time.sleep(min(300, 10 * fehler))
            continue
        if liste.suche_bis and time.time() >= liste.suche_bis:
            liste.suche_bis = 0
        liste.ablegen(sofort=True)

if __name__ == '__main__':
    if '--suchen' in sys.argv:
        suchen()
    else:
        dienst()
