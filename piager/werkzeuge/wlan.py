"""WLAN über NetworkManager (nmcli): Zustand, Netze suchen, verbinden, vergessen, Ländercode.

Wie im Original (Admin → WLAN-Einrichtung), aber über NetworkManager, den Raspberry Pi OS seit Bookworm verwendet.
Lesen geht als Weboberfläche, Ändern nur als root über den Auftrag der Weboberfläche (werkzeuge/update.py
→ auftrag „wlan“). Das Kennwort steht nie auf der Befehlszeile (sonst in „ps“ sichtbar), sondern nur in der
Verbindungsdatei von NetworkManager (root, 0600). Das Ergebnis landet ohne Kennwort in update/wlan.json.
"""
import json
import os
import re
import shutil
import subprocess
import time
import uuid

NM_VERZEICHNIS = '/etc/NetworkManager/system-connections'
SCHNITTSTELLE = 'wlan0'
WARTEN = 45                      # Sekunden, die nmcli auf die Verbindung wartet
LAENDER = (('DE', 'Deutschland'), ('AT', 'Österreich'), ('CH', 'Schweiz'), ('LU', 'Luxemburg'), ('NL', 'Niederlande'),
           ('BE', 'Belgien'), ('FR', 'Frankreich'), ('IT', 'Italien'), ('ES', 'Spanien'), ('PL', 'Polen'),
           ('CZ', 'Tschechien'), ('DK', 'Dänemark'), ('SE', 'Schweden'), ('NO', 'Norwegen'), ('FI', 'Finnland'),
           ('GB', 'Vereinigtes Königreich'), ('IE', 'Irland'), ('US', 'USA'), ('CA', 'Kanada'),
           ('AU', 'Australien'), ('NZ', 'Neuseeland'))


class Fehler(Exception):
    pass


def vorhanden():
    return shutil.which('nmcli') is not None


def _nmcli(*args, timeout=20, pruefen=True):
    try:
        r = subprocess.run(['nmcli', *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise Fehler('NetworkManager (nmcli) ist nicht installiert.')
    except subprocess.TimeoutExpired:
        raise Fehler('nmcli antwortet nicht.')
    if pruefen and r.returncode != 0:
        raise Fehler((r.stderr or r.stdout).strip().replace('Error: ', '') or f'nmcli Fehler {r.returncode}')
    return r


def zeilen(text):
    """nmcli -t: Felder durch ':' getrennt, ':' und '\\' im Wert mit '\\' maskiert"""
    erg = []
    for z in text.splitlines():
        if not z:
            continue
        felder, akt, i = [], '', 0
        while i < len(z):
            c = z[i]
            if c == '\\' and i + 1 < len(z):
                akt += z[i + 1]
                i += 2
                continue
            if c == ':':
                felder.append(akt)
                akt = ''
            else:
                akt += c
            i += 1
        felder.append(akt)
        erg.append(felder)
    return erg


def zustand():
    """WLAN-Geräte, aktive Verbindungen (auch der eigene Zugangspunkt) und gespeicherte WLAN-Profile"""
    geraete = []
    for dev, typ, stand, verb in zeilen(_nmcli('-t', '-f', 'DEVICE,TYPE,STATE,CONNECTION', 'device', 'status').stdout):
        if typ != 'wifi':
            continue
        g = {'geraet': dev, 'stand': stand, 'verbindung': verb if verb not in ('', '--') else ''}
        for feld, wert in (z[:2] for z in zeilen(_nmcli('-t', '-f', 'IP4.ADDRESS', 'device', 'show', dev,
                                                           pruefen=False).stdout) if len(z) >= 2):
            if feld.startswith('IP4.ADDRESS') and 'ip' not in g:
                g['ip'] = wert.split('/')[0]
        geraete.append(g)
    profile = []
    for name, typ, dev, auto in zeilen(_nmcli('-t', '-f', 'NAME,TYPE,DEVICE,AUTOCONNECT', 'connection', 'show').stdout):
        if typ != '802-11-wireless':
            continue
        p = {'name': name, 'geraet': dev if dev not in ('', '--') else '', 'auto': auto == 'yes', 'ssid': '', 'modus': ''}
        for z in zeilen(_nmcli('-t', '-f', '802-11-wireless.ssid,802-11-wireless.mode', 'connection', 'show', name,
                               pruefen=False).stdout):
            if len(z) >= 2:
                p['ssid' if z[0].endswith('ssid') else 'modus'] = z[1]
        p['zugangspunkt'] = p['modus'] == 'ap'
        profile.append(p)
    for g in geraete:
        p = next((p for p in profile if p['name'] == g['verbindung']), None)
        g['ssid'] = p['ssid'] if p else ''
        g['zugangspunkt'] = bool(p and p['zugangspunkt'])
        if g['verbindung'] and not g['zugangspunkt']:
            for z in zeilen(_nmcli('-t', '-f', 'IN-USE,SIGNAL', 'device', 'wifi', 'list', 'ifname', g['geraet'],
                                   '--rescan', 'no', pruefen=False).stdout):
                if len(z) >= 2 and z[0] == '*':
                    g['signal'] = int(z[1] or 0)
    return {'geraete': geraete, 'profile': profile, 'land': land_lesen()}


def land_lesen():
    try:
        r = subprocess.run(['iw', 'reg', 'get'], capture_output=True, text=True, timeout=5)
        m = re.search(r'country (\w\w)', r.stdout)
        return m.group(1) if m and m.group(1) != '00' else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def suchen(schnittstelle=SCHNITTSTELLE):
    """sichtbare Netze, je SSID das stärkste Signal"""
    r = _nmcli('-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY,CHAN', 'device', 'wifi', 'list', 'ifname', schnittstelle,
               '--rescan', 'yes', timeout=40)
    netze = {}
    for z in zeilen(r.stdout):
        if len(z) < 5 or not z[1]:
            continue
        n = {'ssid': z[1], 'signal': int(z[2] or 0), 'sicherheit': z[3] if z[3] not in ('', '--') else '',
             'kanal': z[4], 'verbunden': z[0] == '*'}
        alt = netze.get(n['ssid'])
        if not alt or n['signal'] > alt['signal'] or n['verbunden']:
            netze[n['ssid']] = dict(n, verbunden=n['verbunden'] or bool(alt and alt['verbunden']))
    return sorted(netze.values(), key=lambda n: (-n['verbunden'], -n['signal']))


def _maskieren(s):
    """Wert für die keyfile-Datei von NetworkManager (GLib-Schlüsseldatei)"""
    return s.replace('\\', '\\\\').replace('\n', '\\n').replace('\t', '\\t').replace(';', '\\;')


def profil_text(ssid, kennwort, schnittstelle=SCHNITTSTELLE, sae=False, versteckt=False):
    if not ssid or len(ssid.encode()) > 32 or any(c in ssid for c in '\r\n\0'):
        raise Fehler('Ungültiger Netzname (SSID).')
    if kennwort and not (8 <= len(kennwort) <= 63 or re.fullmatch(r'[0-9a-fA-F]{64}', kennwort)):
        raise Fehler('Das WLAN-Kennwort muss 8 bis 63 Zeichen lang sein.')
    if any(c in (kennwort or '') for c in '\r\n\0'):
        raise Fehler('Das Kennwort enthält ungültige Zeichen.')
    t = ['[connection]', f'id={_maskieren("pi-ager " + ssid)}', f'uuid={uuid.uuid4()}', 'type=wifi',
         f'interface-name={schnittstelle}', 'autoconnect=true', 'autoconnect-priority=10', '',
         '[wifi]', 'mode=infrastructure', f'ssid={_maskieren(ssid)}', f'hidden={"true" if versteckt else "false"}', '']
    if kennwort:
        t += ['[wifi-security]', f'key-mgmt={"sae" if sae else "wpa-psk"}', f'psk={_maskieren(kennwort)}', '']
    t += ['[ipv4]', 'method=auto', '', '[ipv6]', 'addr-gen-mode=default', 'method=auto', '']
    return '\n'.join(t)


def _dateiname(ssid):
    return os.path.join(NM_VERZEICHNIS, 'pi-ager-' + (re.sub(r'[^0-9A-Za-z_-]+', '_', ssid).strip('_') or 'wlan')
                        + '.nmconnection')


def verbinden(ssid, kennwort='', schnittstelle=SCHNITTSTELLE, sae=False, versteckt=False):
    """neues Profil anlegen und aktivieren; klappt es nicht, wieder zur vorherigen Verbindung"""
    vorher = next((g['verbindung'] for g in zustand()['geraete'] if g['geraet'] == schnittstelle), '')
    vorhanden_ = [p for p in zustand()['profile'] if p['ssid'] == ssid and not p['zugangspunkt']]
    neu = None
    if kennwort or not vorhanden_:
        neu = _dateiname(ssid)
        ersetzt = os.path.exists(neu)
        alt_inhalt = open(neu).read() if ersetzt else None
        fd = os.open(neu + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(profil_text(ssid, kennwort, schnittstelle, sae, versteckt))
        os.replace(neu + '.tmp', neu)
        _nmcli('connection', 'reload')
        name = 'pi-ager ' + ssid
    else:
        name = vorhanden_[0]['name']
    r = _nmcli('--wait', str(WARTEN), 'connection', 'up', 'id', name, 'ifname', schnittstelle,
               timeout=WARTEN + 15, pruefen=False)
    if r.returncode == 0:
        if neu:   # ältere Profile für dasselbe Netz nicht mehr automatisch verbinden (nicht löschen)
            for p in vorhanden_:
                if p['name'] != name:
                    _nmcli('connection', 'modify', 'id', p['name'], 'connection.autoconnect', 'no', pruefen=False)
        return f'Verbunden mit „{ssid}“.'
    fehler = (r.stderr or r.stdout).strip().replace('Error: ', '')
    if neu:       # missglücktes neues Profil zurücknehmen, ein vorher vorhandenes wiederherstellen
        if alt_inhalt is not None:
            with open(neu, 'w') as f:
                f.write(alt_inhalt)
        elif os.path.exists(neu):
            os.remove(neu)
        _nmcli('connection', 'reload', pruefen=False)
    if vorher and vorher != name:
        _nmcli('--wait', str(WARTEN), 'connection', 'up', 'id', vorher, timeout=WARTEN + 15, pruefen=False)
    if 'Secrets were required' in fehler or 'secrets' in fehler.lower():
        fehler = 'Kennwort falsch.'
    raise Fehler(f'Verbindung mit „{ssid}“ fehlgeschlagen: {fehler}' + (f' Zurück zu „{vorher}“.' if vorher else ''))


def vergessen(name):
    p = next((p for p in zustand()['profile'] if p['name'] == name), None)
    if p is None:
        raise Fehler(f'Profil „{name}“ gibt es nicht.')
    if p['zugangspunkt']:
        raise Fehler('Der eigene Zugangspunkt des Pi-Ager lässt sich hier nicht löschen.')
    if p['geraet']:
        raise Fehler('Diese Verbindung ist gerade aktiv. Erst mit einem anderen Netz verbinden.')
    _nmcli('connection', 'delete', 'id', name)
    return f'„{p["ssid"] or name}“ vergessen.'


def land_setzen(code):
    if code not in dict(LAENDER):
        raise Fehler('Unbekannter Ländercode.')
    if shutil.which('raspi-config'):     # dauerhaft (wie im Original über raspi-config)
        subprocess.run(['raspi-config', 'nonint', 'do_wifi_country', code], capture_output=True, timeout=60)
    subprocess.run(['iw', 'reg', 'set', code], capture_output=True, timeout=10)
    return f'Ländercode {code} gesetzt.'


# ------------------------------------------------------------------ Ergebnis für die Weboberfläche
def ergebnis_schreiben(verzeichnis, **werte):
    werte['zeit'] = time.time()
    pfad = os.path.join(verzeichnis, 'wlan.json')
    with open(pfad + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(werte, f, ensure_ascii=False)
    os.chmod(pfad + '.tmp', 0o664)
    os.replace(pfad + '.tmp', pfad)


def ergebnis_lesen(verzeichnis):
    try:
        with open(os.path.join(verzeichnis, 'wlan.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def auftrag(a, verzeichnis):
    """Auftrag der Weboberfläche als root ausführen (aus werkzeuge/update.py)"""
    alt = ergebnis_lesen(verzeichnis)
    unter = a.get('unter')
    try:
        if unter == 'suchen':
            netze = suchen(a.get('schnittstelle') or SCHNITTSTELLE)
            text, ok = f'{len(netze)} Netze gefunden.', True
        else:
            netze = alt.get('netze', [])
            if unter == 'verbinden':
                text = verbinden(a.get('ssid', ''), a.get('kennwort', ''), a.get('schnittstelle') or SCHNITTSTELLE,
                                 sae=bool(a.get('sae')), versteckt=bool(a.get('versteckt')))
            elif unter == 'vergessen':
                text = vergessen(a.get('name', ''))
            elif unter == 'land':
                text = land_setzen(a.get('land', ''))
            else:
                raise Fehler('Unbekannter WLAN-Auftrag.')
            ok = True
    except Fehler as e:
        netze, text, ok = alt.get('netze', []), str(e), False
    try:
        z = zustand()
    except Fehler:
        z = None
    ergebnis_schreiben(verzeichnis, unter=unter, laeuft=False, ok=ok, text=text, netze=netze, zustand=z)


def simulation():
    """Beispieldaten für den Emulator (kein WLAN im Container)"""
    return {'geraete': [{'geraet': 'wlan0', 'stand': 'connected', 'verbindung': 'pi-ager Heimnetz', 'ssid': 'Heimnetz',
                         'ip': '192.168.178.60', 'signal': 72, 'zugangspunkt': False},
                        {'geraet': 'wlan1', 'stand': 'connected', 'verbindung': 'PI_AGER_AP', 'ssid': 'PI_AGER_AP',
                         'ip': '10.3.141.1', 'zugangspunkt': True}],
            'profile': [{'name': 'pi-ager Heimnetz', 'ssid': 'Heimnetz', 'geraet': 'wlan0', 'auto': True,
                         'modus': 'infrastructure', 'zugangspunkt': False},
                        {'name': 'Gartenhaus', 'ssid': 'Gartenhaus', 'geraet': '', 'auto': True,
                         'modus': 'infrastructure', 'zugangspunkt': False},
                        {'name': 'PI_AGER_AP', 'ssid': 'PI_AGER_AP', 'geraet': 'wlan1', 'auto': True, 'modus': 'ap',
                         'zugangspunkt': True}],
            'land': 'DE'}


SIM_NETZE = [{'ssid': 'Heimnetz', 'signal': 72, 'sicherheit': 'WPA2', 'kanal': '6', 'verbunden': True},
             {'ssid': 'Heimnetz-5G', 'signal': 58, 'sicherheit': 'WPA2 WPA3', 'kanal': '36', 'verbunden': False},
             {'ssid': 'Gartenhaus', 'signal': 31, 'sicherheit': 'WPA2', 'kanal': '11', 'verbunden': False},
             {'ssid': 'Gast', 'signal': 22, 'sicherheit': '', 'kanal': '1', 'verbunden': False}]
