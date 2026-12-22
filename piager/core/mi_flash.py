# -*- coding: utf-8 -*-
"""
MiThermometer mit pvvx-Firmware vom Pi aus pruefen, einstellen und auf die neueste Firmware aktualisieren.

Vor dem Pruefen und Flashen wird die Versionsliste des Herstellers (firmware.json auf GitHub) abgefragt und eine neuere
Firmware geladen. Ohne Internet oder bei einer ungueltigen Datei gilt die mitgelieferte.

Neu, nicht im Original (dort nur ueber den Browser-Flasher TelinkMiFlasher.html von pvvx). Das Protokoll ist
dem Flasher entnommen (github.com/pvvx/ATC_MiThermometer, freie Lizenz):

  Konfiguration  Dienst 0x1F10, Merkmal 0x1F1F: Schreiben 0x55 -> Benachrichtigung 0x55 + Konfiguration
                 Schreiben 0x55 + Konfiguration -> uebernehmen
  Telink-OTA     Merkmal 00010203-0405-0607-0809-0a0b0c0d2b12:
                 00ff, 01ff, dann je 16 Byte: Blocknummer (LE16) + Daten + CRC16/Modbus (LE16),
                 nach je 8 Bloecken Status lesen (0 = gut), zum Schluss 02ff + letzte Nr. + ~letzte Nr.
                 Die Firmware startet danach von selbst neu.

Sensoren mit Xiaomi-Werksfirmware brauchen vor dem ersten Flashen eine „Aktivierung“ mit Xiaomi-Kryptografie.
Die macht der Pi-Ager nicht; dafuer bleibt der Browser-Flasher (Anleitung unter Einstellungen → Sensoren).

Auftraege kommen von der Weboberflaeche ueber /run/pi-ager/mi_auftrag.json, der Stand steht in
/run/pi-ager/mi_status.json (Phase, Text, Fortschritt in Prozent, Ergebnis der Pruefung).
"""
import asyncio
import json
import logging
import os
import re
import struct
import threading
import time
import urllib.request
import zlib

from . import pfade

log = logging.getLogger('piager.mi_flash')
CUSTOM_DIENST = '00001f10-0000-1000-8000-00805f9b34fb'
CUSTOM_MERKMAL = '00001f1f-0000-1000-8000-00805f9b34fb'
OTA_DIENST = '00010203-0405-0607-0809-0a0b0c0d1912'
OTA_MERKMAL = '00010203-0405-0607-0809-0a0b0c0d2b12'
MI_DIENST = 'ebe0ccb0-7a0a-4b0c-8a1a-6ff2997da3a6'

FIRMWARE_VERSION = 0x59                    # mitgelieferte pvvx-Firmware 5.9 (Dezember 2026)
FIRMWARE_ORDNER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'firmware', 'mi')
FIRMWARE_QUELLE = 'https://raw.githubusercontent.com/pvvx/ATC_MiThermometer/master/'
# Hardware-Kennung (aus der Konfiguration) -> Firmware-Datei; nur LYWSD03MMC, das Modell des Originals
FIRMWARE_DATEI = {0: 'ATC_v59.bin', 3: 'ATC_v59.bin', 4: 'ATC_v59.bin', 5: 'ATC_v59.bin', 10: 'ATC_v59.bin',
                  14: 'ATC_v59.bin'}
HARDWARE = ['LYWSD03MMC B1.4', 'MHO-C401', 'CGG1-M', 'LYWSD03MMC B1.9', 'LYWSD03MMC B1.6', 'LYWSD03MMC B1.7',
            'CGDK2', 'CGG1-M 2022', 'MHO-C401 2022', 'MJWSD05MMC', 'LYWSD03MMC B1.5', 'MHO-C122', 'MJWSD05MMC en',
            'MJWSD06MMC', 'LYWSD03MMC B1.6 2025']
WERBEFORMATE = {0: 'atc1441', 1: 'pvvx (custom)', 2: 'Mi (MiHome)', 3: 'BTHome'}
WERBEFORMAT_PIAGER = 1                     # pvvx custom, wie im Original ausgewertet
OTA_FEHLER = ['', 'Pakete verloren', 'CRC-Fehler in den Daten', 'Fehler beim Schreiben in den Flash',
              'letzte Pakete verloren', 'Zeitüberschreitung', 'Prüfsumme der Firmware falsch']


class Fehler(Exception):
    pass


# ------------------------------------------------------------------ Firmware und Pakete

def crc16_modbus(daten):
    crc = 0xFFFF
    for b in daten:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def firmware_pruefen(daten):
    """Telink-OTA-Datei pruefen wie der Flasher (Kennung TLNK, Groesse im Kopf, CRC32 ohne Schluss-XOR)"""
    if len(daten) < 1024:
        raise Fehler('Firmware-Datei zu klein')
    if len(daten) > 0x20000:
        raise Fehler('Firmware größer als 128 KB – nur über den Browser-Flasher')
    if struct.unpack_from('<I', daten, 8)[0] != 0x544C4E4B:
        raise Fehler('keine Telink-Firmware (Kennung fehlt)')
    groesse = struct.unpack_from('<I', daten, 0x18)[0]
    if groesse > len(daten) or groesse & 0x0F != 4:
        raise Fehler('Größenangabe in der Firmware ungültig')
    soll = struct.unpack_from('<I', daten, groesse - 4)[0]
    if (~zlib.crc32(daten[:groesse - 4])) & 0xFFFFFFFF != soll:
        raise Fehler('Prüfsumme der Firmware-Datei falsch')
    return True


def ota_pakete(daten):
    """Firmware -> Liste der OTA-Pakete (je 20 Byte); letzter Block mit 0xFF aufgefuellt"""
    if len(daten) % 16:
        daten = daten + b'\xff' * (16 - len(daten) % 16)
    pakete = []
    for nr in range(len(daten) // 16):
        kopf = struct.pack('<H', nr) + daten[nr * 16:nr * 16 + 16]
        pakete.append(kopf + struct.pack('<H', crc16_modbus(kopf)))
    return pakete


def ota_ende(anzahl):
    letzte = anzahl - 1
    return b'\x02\xff' + struct.pack('<HH', letzte, ~letzte & 0xFFFF)


def firmware_fuer(hw):
    """(Pfad, Daten) der mitgelieferten Firmware fuer die Hardware-Kennung oder Fehler"""
    name = FIRMWARE_DATEI.get(hw)
    if not name:
        raise Fehler(f'Für {hardware_name(hw)} ist keine Firmware mitgeliefert – bitte den Browser-Flasher nehmen')
    pfad = os.path.join(FIRMWARE_ORDNER, name)
    with open(pfad, 'rb') as f:
        daten = f.read()
    firmware_pruefen(daten)
    return pfad, daten


def hardware_name(hw):
    return HARDWARE[hw] if hw is not None and 0 <= hw < len(HARDWARE) else f'Hardware {hw}'


# ------------------------------------------------------------------ Konfiguration (pvvx)

def konfiguration_lesen(antwort):
    """Benachrichtigung 0x55 (ohne oder mit fuehrendem 0x55) -> dict"""
    d = bytes(antwort)
    if d[:1] == b'\x55':
        d = d[1:]
    if len(d) < 9:
        raise Fehler('Konfiguration zu kurz – keine pvvx-Firmware?')
    k = {'ver': d[0], 'flg': d[1], 'flg2': d[2], 'temp_offset': struct.unpack('b', d[3:4])[0],
         'humi_offset': struct.unpack('b', d[4:5])[0], 'adv_int': d[5], 'meas_int': d[6], 'tx_power': d[7],
         'con_lat': d[8], 'lcd': d[9] if len(d) > 9 else 55, 'hver': d[10] if len(d) > 10 else None,
         'av_mem': d[11] if len(d) > 11 else 0, 'laenge': len(d)}
    if k['hver'] is None:
        k['hw'] = None
    elif k['ver'] < 0x48:
        k['hw'] = k['hver'] & 0x0F
        if k['hw'] == 0x0F and len(d) > 9:
            k['hw'] = 16 + (k['lcd'] & 0x7F)
    else:
        k['hw'] = k['hver']
    k['werbeformat'] = k['flg'] & 0x03
    k['version'] = f"{k['ver'] >> 4}.{k['ver'] & 0x0F}"
    return k


def konfiguration_bytes(k):
    """dict -> Schreibbefehl 0x55 + Konfiguration (wie der Flasher: 9 Byte bis Version 2.0, sonst 11)"""
    teile = [k['flg'], k['flg2'], k['temp_offset'] & 0xFF, k['humi_offset'] & 0xFF, k['adv_int'], k['meas_int'],
             k['tx_power'], k['con_lat'], k['lcd']]
    if k['ver'] >= 0x20:
        teile += [k['hver'] or 0, k['av_mem']]
    return bytes([0x55] + teile)


# ------------------------------------------------------------------ Status fuer die Weboberflaeche

def status_schreiben(**werte):
    werte['zeit'] = time.time()
    pfad = pfade.datei(pfade.run(), 'mi_status.json')
    with open(pfad + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(werte, f, ensure_ascii=False)
    os.chmod(pfad + '.tmp', 0o664)
    os.replace(pfad + '.tmp', pfad)


def status_lesen():
    try:
        with open(os.path.join(pfade.run(), 'mi_status.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def auftrag_ablegen(aktion, mac):
    if aktion not in ('pruefen', 'einstellen', 'flashen'):
        raise ValueError('unbekannte Aktion')
    mac = (mac or '').upper()
    if len(mac) != 17 or mac.count(':') != 5:
        raise ValueError('MAC ungültig')
    s = status_lesen() or {}
    if s.get('laeuft') and time.time() - s.get('zeit', 0) < 120:
        raise ValueError('Es läuft bereits ein Auftrag für ein MiThermometer.')
    pfad = pfade.datei(pfade.run(), 'mi_auftrag.json')
    with open(pfad + '.tmp', 'w') as f:
        json.dump({'aktion': aktion, 'mac': mac, 'zeit': time.time()}, f)
    os.chmod(pfad + '.tmp', 0o664)
    os.replace(pfad + '.tmp', pfad)
    status_schreiben(mac=mac, aktion=aktion, laeuft=True, phase='warten', text='Auftrag angenommen, Bluetooth wird frei …',
                     fortschritt=None)


def auftrag_holen():
    pfad = os.path.join(pfade.run(), 'mi_auftrag.json')
    if not os.path.exists(pfad):
        return None
    try:
        with open(pfad) as f:
            a = json.load(f)
    except (OSError, ValueError):
        a = None
    try:
        os.remove(pfad)
    except OSError:
        pass
    if not a or time.time() - a.get('zeit', 0) > 600:
        return None
    return a


def _laden(pfad, hoechstens):
    a = urllib.request.Request(FIRMWARE_QUELLE + pfad, headers={'User-Agent': 'pi-ager'})
    with urllib.request.urlopen(a, timeout=15) as r:
        daten = r.read(hoechstens + 1)
    if len(daten) > hoechstens:
        raise Fehler('Datei zu groß')
    return daten


def neueste_version(laden=None):
    """(Version, {hw: Pfad}) laut Hersteller, nur fuer unterstuetzte Hardware; ohne Internet die mitgelieferte und {}"""
    try:
        d = json.loads((laden or _laden)('firmware.json', 200000))
        version, dateien = int(d['version']), d['custom']
        pfade_hw = {hw: dateien[hw] for hw in FIRMWARE_DATEI if hw < len(dateien)
                    and re.fullmatch(r'bin/ATC_v%x\.bin' % version, str(dateien[hw]))}
        if version > FIRMWARE_VERSION and pfade_hw:
            return version, pfade_hw
    except Exception as e:
        log.warning('Firmware-Liste nicht abrufbar, nehme die mitgelieferte: %s', e)
    return FIRMWARE_VERSION, {}


def firmware_holen(hw, laden=None):
    """(Version, Daten) der neuesten Firmware: vom Hersteller, sonst die mitgelieferte"""
    version, dateien = neueste_version(laden)
    if hw in dateien:
        try:
            daten = (laden or _laden)(dateien[hw], 0x20000)
            firmware_pruefen(daten)
            return version, daten
        except Exception as e:
            log.warning('Firmware %s nicht nutzbar, nehme die mitgelieferte: %s', dateien[hw], e)
    return FIRMWARE_VERSION, firmware_fuer(hw)[1]


def version_text(v):
    return f'{v >> 4}.{v & 0x0F}'


def auftrag_wartet():
    return os.path.exists(os.path.join(pfade.run(), 'mi_auftrag.json'))


# ------------------------------------------------------------------ Bluetooth

async def _verbinden(mac, versuche=3):
    from bleak import BleakClient, BleakScanner
    letzter = None
    for i in range(versuche):
        try:
            geraet = await BleakScanner.find_device_by_address(mac, timeout=20)
            if geraet is None:
                raise Fehler('Sensor nicht gefunden – liegt er nahe am Pi und ist die Batterie gut?')
            client = BleakClient(geraet, timeout=20)
            await client.connect()
            return client
        except Fehler:
            raise
        except Exception as e:                       # Verbindungsaufbau scheitert bei BLE gelegentlich
            letzter = e
            await asyncio.sleep(2 + 2 * i)
    raise Fehler(f'Keine Verbindung: {letzter}')


def _dienste(client):
    return {str(d.uuid).lower() for d in client.services}


async def _konfig_holen(client):
    """Konfiguration ueber 0x1F1F lesen"""
    antwort = asyncio.get_running_loop().create_future()

    def benachrichtigt(_, daten):
        if daten[:1] == b'\x55' and len(daten) >= 10 and not antwort.done():
            antwort.set_result(bytes(daten))
    await client.start_notify(CUSTOM_MERKMAL, benachrichtigt)
    try:
        await client.write_gatt_char(CUSTOM_MERKMAL, b'\x55', response=True)
        daten = await asyncio.wait_for(antwort, 10)
    finally:
        try:
            await client.stop_notify(CUSTOM_MERKMAL)
        except Exception:
            pass
    return konfiguration_lesen(daten)


def _bewerten(dienste, k, neu=FIRMWARE_VERSION):
    """Ergebnis der Pruefung fuer die Weboberflaeche"""
    info = {'ota': OTA_DIENST in dienste, 'pvvx': CUSTOM_DIENST in dienste,
            'werksfirmware': MI_DIENST in dienste and CUSTOM_DIENST not in dienste}
    if k:
        info.update(version=k['version'], ver=k['ver'], hw=k['hw'], hardware=hardware_name(k['hw']),
                    werbeformat=WERBEFORMATE.get(k['werbeformat'], str(k['werbeformat'])),
                    werbeformat_ok=k['werbeformat'] == WERBEFORMAT_PIAGER,
                    firmware_neu=version_text(neu),
                    update_moeglich=info['ota'] and k['hw'] in FIRMWARE_DATEI and k['ver'] < neu,
                    aktuell=k['ver'] >= neu)
    return info


async def pruefen(mac, melden):
    melden('version', 'Suche nach neuer Firmware …')
    neu, _ = await asyncio.to_thread(neueste_version)
    melden('verbinden', 'Verbinde mit dem Sensor …')
    client = await _verbinden(mac)
    try:
        dienste = _dienste(client)
        k = await _konfig_holen(client) if CUSTOM_DIENST in dienste else None
        return _bewerten(dienste, k, neu)
    finally:
        await client.disconnect()


async def einstellen(mac, melden, neu=FIRMWARE_VERSION):
    """Werbeformat auf pvvx custom stellen (das Format des Originals); alles andere bleibt"""
    melden('verbinden', 'Verbinde mit dem Sensor …')
    client = await _verbinden(mac)
    try:
        if CUSTOM_DIENST not in _dienste(client):
            raise Fehler('Keine pvvx-Firmware – erst flashen')
        k = await _konfig_holen(client)
        if k['werbeformat'] != WERBEFORMAT_PIAGER:
            k['flg'] = (k['flg'] & 0xFC) | WERBEFORMAT_PIAGER
            melden('einstellen', 'Werbeformat wird auf pvvx (custom) gestellt …')
            await client.write_gatt_char(CUSTOM_MERKMAL, konfiguration_bytes(k), response=True)
            await asyncio.sleep(1)
            k = await _konfig_holen(client)
            if k['werbeformat'] != WERBEFORMAT_PIAGER:
                raise Fehler('Der Sensor hat die Einstellung nicht übernommen')
        return _bewerten(_dienste(client), k, neu)
    finally:
        await client.disconnect()


async def _uebertragen(mac, melden):
    """Firmware uebertragen; (Version, Info): Info gesetzt = es gab nichts zu tun"""
    melden('verbinden', 'Verbinde mit dem Sensor …')
    client = await _verbinden(mac)
    try:
        dienste = _dienste(client)
        if MI_DIENST in dienste and CUSTOM_DIENST not in dienste:
            raise Fehler('Der Sensor hat noch die Xiaomi-Werksfirmware. Das erste Flashen geht nur mit dem '
                         'Browser-Flasher (Anleitung auf dieser Seite).')
        if OTA_DIENST not in dienste or CUSTOM_DIENST not in dienste:
            raise Fehler('Keine pvvx-Firmware mit OTA gefunden – bitte den Browser-Flasher nehmen')
        k = await _konfig_holen(client)
        melden('version', 'Suche nach neuer Firmware …')
        neu, daten = await asyncio.to_thread(firmware_holen, k['hw'])
        if k['ver'] >= neu:
            return neu, dict(_bewerten(dienste, k, neu), hinweis='Firmware ist bereits aktuell')
        pakete = ota_pakete(daten)
        melden('flashen', f"Firmware {k['version']} → {version_text(neu)} wird übertragen …", 0)
        await client.write_gatt_char(OTA_MERKMAL, b'\x00\xff', response=True)
        await client.write_gatt_char(OTA_MERKMAL, b'\x01\xff', response=True)
        await asyncio.sleep(0.3)
        zuletzt = -1
        for nr, paket in enumerate(pakete):
            await client.write_gatt_char(OTA_MERKMAL, paket, response=True)
            if (nr + 1) % 8 == 0:
                st = await client.read_gatt_char(OTA_MERKMAL)
                if st and st[0] != 0:
                    raise Fehler('Übertragung abgebrochen: ' + (OTA_FEHLER[st[0]] if st[0] < len(OTA_FEHLER)
                                                                  else f'Fehler {st[0]}'))
            prozent = (nr + 1) * 100 // len(pakete)
            if prozent != zuletzt:
                melden('flashen', f'Übertragen: {nr + 1} von {len(pakete)} Blöcken', prozent)
                zuletzt = prozent
        try:
            await client.write_gatt_char(OTA_MERKMAL, ota_ende(len(pakete)), response=True)
        except Exception as e:
            # Der Sensor startet beim Schlussbefehl sofort neu und bestaetigt ihn oft nicht mehr: BlueZ meldet dann
            # „ATT error: 0x0e“, obwohl das Flashen geklappt hat (22.12.2026). Ob es stimmt, zeigt die Version danach.
            log.info('MiThermometer %s: Schlussbefehl nicht bestätigt (%s), prüfe die Version', mac, e)
        return neu, None
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def flashen(mac, melden):
    for versuch in (1, 2):
        try:
            neu, info = await _uebertragen(mac, melden)
            break
        except Fehler:
            raise
        except Exception as e:               # Funkabbruch: der Sensor behaelt die alte Firmware, von vorn beginnen
            if versuch == 2:
                raise Fehler(f'Bluetooth-Verbindung beim Übertragen abgebrochen ({e}). Der Sensor behält seine '
                             'bisherige Firmware. Bitte näher an den Pi legen und erneut versuchen.')
            log.warning('MiThermometer %s: Übertragung abgebrochen (%s), zweiter Versuch', mac, e)
            melden('verbinden', 'Verbindung abgebrochen, zweiter Versuch …')
            await asyncio.sleep(5)
    if info:
        return info
    melden('neustart', 'Übertragen. Der Sensor startet neu, Version und Werbeformat werden geprüft …', 100)
    await asyncio.sleep(15)
    try:
        info = await einstellen(mac, melden, neu)
    except Exception as e:                   # nur das Nachpruefen ging nicht
        return {'hinweis': f'Firmware übertragen. Nachprüfen ging nicht ({e}) – „Prüfen“ in einer Minute erneut drücken.'}
    if not info.get('aktuell'):
        raise Fehler(f"Der Sensor hat die neue Firmware nicht übernommen (weiter {info.get('version')}). Bitte erneut versuchen.")
    return dict(info, hinweis='Firmware aktualisiert')


AKTIONEN = {'pruefen': pruefen, 'einstellen': einstellen, 'flashen': flashen}


def ausfuehren(a, loop=None):
    """einen Auftrag im Bluetooth-Dienst ausfuehren (blockiert, bis er fertig ist); loop = Event-Loop des Dienstes"""
    mac, aktion = a['mac'], a['aktion']

    def melden(phase, text, fortschritt=None):
        status_schreiben(mac=mac, aktion=aktion, laeuft=True, phase=phase, text=text, fortschritt=fortschritt)
    try:
        info = (loop.run_until_complete if loop else asyncio.run)(AKTIONEN[aktion](mac, melden))
        text = (info or {}).get('hinweis') or {'pruefen': 'Prüfung fertig', 'einstellen': 'Einstellung übernommen',
                                                'flashen': 'Fertig'}[aktion]
        status_schreiben(mac=mac, aktion=aktion, laeuft=False, ok=True, phase='fertig', text=text, info=info,
                         fortschritt=100 if aktion == 'flashen' else None)
        log.info('MiThermometer %s: %s – %s', mac, aktion, text)
    except Exception as e:
        status_schreiben(mac=mac, aktion=aktion, laeuft=False, ok=False, phase='fehler', text=str(e), fortschritt=None)
        log.warning('MiThermometer %s: %s fehlgeschlagen: %s', mac, aktion, e)


def simulieren(a):
    """Emulator: Ablauf ohne Bluetooth nachspielen (Thread)"""
    def lauf():
        mac, aktion = a['mac'], a['aktion']
        info = {'ota': True, 'pvvx': True, 'werksfirmware': False, 'version': '4.8', 'ver': 0x48, 'hw': 4,
                'hardware': hardware_name(4), 'werbeformat': WERBEFORMATE[3], 'werbeformat_ok': False,
                'firmware_neu': '5.9', 'update_moeglich': True, 'aktuell': False}
        time.sleep(2)
        if aktion == 'flashen':
            for p in range(0, 101, 5):
                status_schreiben(mac=mac, aktion=aktion, laeuft=True, phase='flashen',
                                 text=f'Übertragen: {p * 54} von 5400 Blöcken', fortschritt=p)
                time.sleep(0.4)
            info.update(version='5.9', ver=0x59, aktuell=True, update_moeglich=False)
        if aktion in ('flashen', 'einstellen'):
            info.update(werbeformat=WERBEFORMATE[1], werbeformat_ok=True)
        status_schreiben(mac=mac, aktion=aktion, laeuft=False, ok=True, phase='fertig', info=info,
                         text={'pruefen': 'Prüfung fertig', 'einstellen': 'Einstellung übernommen',
                               'flashen': 'Firmware aktualisiert'}[aktion], fortschritt=100 if aktion == 'flashen' else None)
    threading.Thread(target=lauf, daemon=True).start()
