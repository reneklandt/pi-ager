"""Hotspot (eigener Zugangspunkt) des Pi-Ager über NetworkManager - neu 20.12.2026.

Das Original 4.1.3 spannte dauerhaft einen Zugangspunkt „pi-ager“ auf einer virtuellen Schnittstelle wlan1 auf
(rc.local, setup_pi-ager-ap.sh, wifi-watchdog.sh; fester Kanal 6, 10.0.0.1/24). Die Neufassung macht daraus einen
Dienst (piager-wlan.service, root) mit drei Betriebsarten:

  aus        kein Hotspot
  ersatz     nur wenn kein WLAN verbunden ist (keins eingerichtet oder länger als ERSATZ_NACH weg) - auf wlan0.
             Alle WIEDER_VERSUCH Sekunden zurück ins bekannte WLAN, wenn niemand am Hotspot hängt oder das Netz
             sichtbar ist.
  dauerhaft  zusätzlich zum WLAN auf der virtuellen Schnittstelle AP_IF. Der WLAN-Chip des Pi (brcmfmac) kann
             Zugangspunkt und WLAN-Verbindung nur auf EINEM Kanal gleichzeitig - der Hotspot folgt deshalb dem
             Kanal des Heimnetzes (das Original blieb fest auf Kanal 6 und störte so die WLAN-Verbindung).

Der Hotspot leitet standardmäßig nichts ins Heimnetz/Internet weiter (Original: NAT über „shared“) - wer das
Kennwort kennt, erreicht nur den Pi-Ager. Außerdem: WLAN-Stromsparmodus aus (macht den Pi Zero träge).
"""
import json
import logging
import os
import re
import subprocess
import time

from . import wlan

log = logging.getLogger('piager.hotspot')

PROFIL = 'pi-ager-hotspot'
DATEI = os.path.join(wlan.NM_VERZEICHNIS, PROFIL + '.nmconnection')
STROMSPAREN_DATEI = '/etc/NetworkManager/conf.d/90-pi-ager-wlan.conf'
STA_IF = wlan.SCHNITTSTELLE
AP_IF = 'ap0'
ADRESSE = '10.0.0.1'
STANDARD_KANAL = 6
TAKT = 10                     # s zwischen zwei Prüfungen, solange sich etwas tut
TAKT_RUHIG = 30               # s, wenn das WLAN verbunden ist und sich seit der letzten Prüfung nichts geändert hat
ERSATZ_NACH = 120             # s ohne WLAN, bis der Ersatz-Hotspot startet
START_SCHONZEIT = 60          # s nach dem Start des Dienstes (WLAN braucht beim Booten etwas)
WIEDER_VERSUCH = 300          # s zwischen zwei Versuchen, zurück ins WLAN zu kommen
VERBINDEN_WARTEN = 45
MODI = ('aus', 'ersatz', 'dauerhaft')


def profil_text(ssid, kennwort, schnittstelle, kanal):
    """Zugangspunkt als keyfile (root, 0600) - WPA2 (CCMP), 2,4 GHz, DHCP über NetworkManager (shared)"""
    if not ssid or len(ssid.encode()) > 32 or any(c in ssid for c in '\r\n\0'):
        raise wlan.Fehler('Ungültiger Name für den Hotspot.')
    if not 8 <= len(kennwort or '') <= 63 or any(c in kennwort for c in '\r\n\0'):
        raise wlan.Fehler('Das Hotspot-Kennwort muss 8 bis 63 Zeichen lang sein.')
    m = wlan._maskieren
    return '\n'.join([
        '[connection]', f'id={PROFIL}', 'uuid=6b1f6f3e-5a2c-4d8e-9a51-70692d616765', 'type=wifi',
        f'interface-name={schnittstelle}', 'autoconnect=false', '',
        '[wifi]', 'mode=ap', f'ssid={m(ssid)}', 'band=bg', f'channel={int(kanal)}', 'powersave=2', '',
        '[wifi-security]', 'key-mgmt=wpa-psk', 'proto=rsn', 'pairwise=ccmp', 'group=ccmp', f'psk={m(kennwort)}', '',
        '[ipv4]', 'method=shared', f'address1={ADRESSE}/24', '',
        '[ipv6]', 'method=disabled', ''])


class Nm:
    """Zugriff auf NetworkManager/iw - in den Tests ersetzt"""
    def run(self, *args, timeout=20):
        try:
            return subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return subprocess.CompletedProcess(args, 1, '', str(e))

    def nmcli(self, *args, timeout=20):
        return self.run('nmcli', *args, timeout=timeout)

    def lage(self):
        """{'sta': bool, 'sta_kanal': int|None, 'sta_ssid', 'ap': schnittstelle|None, 'ap_kanal', 'profile': [ssid],
            'ap0': bool, 'gaeste': int}"""
        erg = {'sta': False, 'sta_kanal': None, 'sta_ssid': '', 'ap': None, 'ap_kanal': None, 'profile': [],
               'ap0': os.path.exists(f'/sys/class/net/{AP_IF}'), 'gaeste': 0}
        aktiv = {}
        for z in wlan.zeilen(self.nmcli('-t', '-f', 'DEVICE,TYPE,STATE,CONNECTION', 'device', 'status').stdout):
            if len(z) >= 4 and z[1] == 'wifi':
                aktiv[z[0]] = (z[2], z[3])
        for z in wlan.zeilen(self.nmcli('-t', '-f', 'NAME,TYPE,AUTOCONNECT', 'connection', 'show').stdout):
            if len(z) >= 3 and z[1] == '802-11-wireless' and z[0] != PROFIL and z[2] == 'yes':
                erg['profile'].append(z[0])
        for dev, (stand, verb) in aktiv.items():
            if verb == PROFIL and stand.startswith('connected'):
                erg['ap'] = dev
                erg['ap_kanal'] = self.kanal(dev)
                erg['gaeste'] = sum(1 for z in self.run('iw', 'dev', dev, 'station', 'dump').stdout.splitlines()
                                    if z.startswith('Station '))
            elif dev == STA_IF and stand == 'connected' and verb not in ('', '--'):
                erg['sta'] = True
                erg['sta_ssid'] = verb
                erg['sta_kanal'] = self.kanal(dev)
        return erg

    def kanal(self, dev):
        m = re.search(r'channel (\d+)', self.run('iw', 'dev', dev, 'info').stdout)
        return int(m.group(1)) if m else None

    def sichtbar(self, namen):
        """ist eines der bekannten Netze in Reichweite? (Profilname -> SSID über nmcli)"""
        ssids = set()
        for n in namen:
            for z in wlan.zeilen(self.nmcli('-t', '-f', '802-11-wireless.ssid', 'connection', 'show', n).stdout):
                if len(z) >= 2:
                    ssids.add(z[1])
        r = self.nmcli('-t', '-f', 'SSID', 'device', 'wifi', 'list', 'ifname', STA_IF, '--rescan', 'yes', timeout=40)
        return bool(ssids & {z[0] for z in wlan.zeilen(r.stdout) if z})

    def profil_schreiben(self, text):
        alt = None
        try:
            with open(DATEI) as f:
                alt = f.read()
        except OSError:
            pass
        if alt == text:
            return False
        fd = os.open(DATEI + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(text)
        os.replace(DATEI + '.tmp', DATEI)
        self.nmcli('connection', 'reload')
        return True

    def profil_loeschen(self):
        if os.path.exists(DATEI):
            os.remove(DATEI)
            self.nmcli('connection', 'reload')

    def ap_hoch(self, dev):
        r = self.nmcli('--wait', '30', 'connection', 'up', 'id', PROFIL, 'ifname', dev, timeout=45)
        return r.returncode == 0

    def ap_runter(self):
        self.nmcli('--wait', '15', 'connection', 'down', 'id', PROFIL, timeout=25)

    def sta_verbinden(self):
        """WLAN-Verbindung über die gespeicherten Profile (NetworkManager wählt das beste)"""
        r = self.nmcli('--wait', str(VERBINDEN_WARTEN), 'device', 'connect', STA_IF, timeout=VERBINDEN_WARTEN + 15)
        return r.returncode == 0

    def ap0_anlegen(self):
        if os.path.exists(f'/sys/class/net/{AP_IF}'):
            return True
        self.run('iw', 'dev', STA_IF, 'interface', 'add', AP_IF, 'type', '__ap')
        if not os.path.exists(f'/sys/class/net/{AP_IF}'):
            return False
        try:   # eigene, lokal verwaltete MAC (wie im Original), sonst verwechseln Router die beiden
            with open(f'/sys/class/net/{STA_IF}/address') as f:
                mac = f.read().strip().split(':')
            mac[0] = '%02x' % ((int(mac[0], 16) | 0x02) ^ 0x08)
            self.run('ip', 'link', 'set', AP_IF, 'address', ':'.join(mac))
        except (OSError, ValueError, IndexError):
            pass
        self.nmcli('device', 'set', AP_IF, 'managed', 'yes')
        time.sleep(1)
        return True

    def ap0_entfernen(self):
        if os.path.exists(f'/sys/class/net/{AP_IF}'):
            self.run('iw', 'dev', AP_IF, 'del')

    def weiterleiten(self, dev, an):
        """Weiterleitung vom Hotspot ins Heimnetz/Internet (NetworkManager „shared“ schaltet sie global ein)"""
        try:
            with open(f'/proc/sys/net/ipv4/conf/{dev}/forwarding', 'w') as f:
                f.write('1' if an else '0')
        except OSError as e:
            log.warning('Weiterleitung %s: %s', dev, e)

    def stromsparen_aus(self):
        """WLAN-Stromsparmodus aus: sofort und dauerhaft (gilt ab der nächsten Verbindung)"""
        self.run('iw', 'dev', STA_IF, 'set', 'power_save', 'off')
        inhalt = '# Pi-Ager: WLAN-Stromsparmodus aus (macht den Pi Zero sonst träge)\n[connection]\nwifi.powersave=2\n'
        try:
            with open(STROMSPAREN_DATEI) as f:
                if f.read() == inhalt:
                    return
        except OSError:
            pass
        try:
            with open(STROMSPAREN_DATEI, 'w') as f:
                f.write(inhalt)
        except OSError as e:
            log.warning('Stromsparmodus: %s', e)


class Steuerung:
    """Entscheidet je Takt, was zu tun ist. Zeit und NetworkManager sind austauschbar (Tests)."""

    def __init__(self, nm=None, uhr=time.monotonic):
        self.nm, self.uhr = nm or Nm(), uhr
        self.start = self.uhr()
        self.sta_weg_seit = None
        self.letzter_versuch = None
        self.modus_vorher = None
        self.text = ''
        self.fehler = ''
        self.lage = {}

    def _weiterleiten(self, dev, e):
        self.nm.weiterleiten(dev, e['hotspot_internet'])
        if dev != STA_IF:      # Antworten kommen über wlan0 zurück; ohne Weitergabe auch dort aus
            self.nm.weiterleiten(STA_IF, e['hotspot_internet'])

    def _ap(self, lage, dev, kanal, e):
        """Hotspot auf dev mit kanal sicherstellen"""
        try:
            self.nm.profil_schreiben(profil_text(e['hotspot_name'], e['hotspot_kennwort'], dev, kanal))
        except wlan.Fehler as f:
            self.fehler = str(f)
            return
        self.fehler = ''
        if lage['ap'] == dev and lage['ap_kanal'] in (kanal, None):
            self._weiterleiten(dev, e)
            return
        if lage['ap']:
            self.nm.ap_runter()
        if self.nm.ap_hoch(dev):
            self._weiterleiten(dev, e)
            log.info('Hotspot „%s“ auf %s, Kanal %s', e['hotspot_name'], dev, kanal)
        else:
            log.warning('Hotspot auf %s ließ sich nicht starten', dev)

    def _zurueck_ins_wlan(self, lage, jetzt):
        """Ersatz-Hotspot kurz abschalten und das bekannte WLAN versuchen; klappt es nicht, Hotspot wieder an"""
        self.letzter_versuch = jetzt
        if lage['gaeste'] and not self.nm.sichtbar(lage['profile']):
            return False        # jemand richtet gerade über den Hotspot ein - nicht stören
        self.nm.ap_runter()
        if self.nm.sta_verbinden():
            log.info('Zurück im WLAN')
            self.sta_weg_seit = None
            return True
        log.info('WLAN weiterhin nicht erreichbar')
        return False

    def schritt(self, e):
        jetzt = self.uhr()
        modus = e.get('hotspot', 'ersatz')
        if self.modus_vorher is None:
            self.nm.stromsparen_aus()
        lage = self.lage = self.nm.lage()
        if lage['sta']:
            self.sta_weg_seit = None
        elif self.sta_weg_seit is None:
            self.sta_weg_seit = jetzt
        weg = 0 if lage['sta'] else jetzt - self.sta_weg_seit

        if modus != self.modus_vorher and self.modus_vorher is not None:
            log.info('Hotspot-Betriebsart %s -> %s', self.modus_vorher, modus)
        self.modus_vorher = modus

        if modus == 'aus':
            if lage['ap']:
                self.nm.ap_runter()
                if lage['ap'] == STA_IF:
                    self.nm.sta_verbinden()
            if lage['ap0']:
                self.nm.ap0_entfernen()
            self.nm.profil_loeschen()
            self.text = 'Hotspot aus'
            return

        if modus == 'dauerhaft':
            if lage['ap'] == STA_IF:          # vom Ersatz-Hotspot umgestellt
                self.nm.ap_runter()
                self.nm.sta_verbinden()
                return
            if not lage['sta'] and lage['profile'] and weg >= 60 and (
                    self.letzter_versuch is None or jetzt - self.letzter_versuch >= WIEDER_VERSUCH):
                # der Hotspot hält den Kanal fest - für die WLAN-Suche kurz frei machen
                self._zurueck_ins_wlan(dict(lage, gaeste=0), jetzt)
                lage = self.nm.lage()
            if not self.nm.ap0_anlegen():
                self.text = f'Hotspot: Schnittstelle {AP_IF} ließ sich nicht anlegen'
                return
            kanal = lage['sta_kanal'] or lage['ap_kanal'] or STANDARD_KANAL
            self._ap(lage, AP_IF, kanal, e)
            self.text = f'Hotspot dauerhaft auf {AP_IF}, Kanal {kanal}'
            return

        # ersatz
        if lage['ap'] == AP_IF or lage['ap0']:
            if lage['ap'] == AP_IF:
                self.nm.ap_runter()
            self.nm.ap0_entfernen()
        if lage['sta']:
            if lage['ap'] == STA_IF:          # kann nicht gleichzeitig sein - Hotspot ist schon weg
                self.nm.ap_runter()
            self.text = 'WLAN verbunden, Ersatz-Hotspot aus'
            return
        if lage['ap'] == STA_IF:
            self._weiterleiten(STA_IF, e)
            if lage['profile'] and (self.letzter_versuch is None or jetzt - self.letzter_versuch >= WIEDER_VERSUCH):
                if not self._zurueck_ins_wlan(lage, jetzt):
                    self._ap(self.nm.lage(), STA_IF, STANDARD_KANAL, e)
            self.text = 'Ersatz-Hotspot an (kein WLAN)'
            return
        if jetzt - self.start < START_SCHONZEIT:
            self.text = 'warte auf WLAN'
            return
        if not lage['profile'] or weg >= ERSATZ_NACH:
            self.letzter_versuch = jetzt
            self._ap(lage, STA_IF, STANDARD_KANAL, e)
            self.text = 'Ersatz-Hotspot an (kein WLAN)'
        else:
            self.text = f'WLAN getrennt seit {int(weg)} s, Ersatz-Hotspot ab {ERSATZ_NACH} s'


def einstellungen():
    from ..settings import store
    w = store.laden().get('wlan', {})
    return {'hotspot': w.get('hotspot', 'ersatz'), 'hotspot_name': w.get('hotspot_name') or 'pi-ager',
            'hotspot_kennwort': w.get('hotspot_kennwort') or '1234567890',
            'hotspot_internet': bool(w.get('hotspot_internet'))}


def zustand_schreiben(st, e, lage):
    from ..core import pfade
    pfad = os.path.join(pfade.run(), 'hotspot.json')
    daten = {'zeit': time.time(), 'modus': e['hotspot'], 'text': st.text, 'name': e['hotspot_name'],
             'adresse': ADRESSE, 'aktiv': bool(lage.get('ap')), 'schnittstelle': lage.get('ap'),
             'kanal': lage.get('ap_kanal'), 'gaeste': lage.get('gaeste', 0),
             'standardkennwort': e['hotspot_kennwort'] == '1234567890', 'fehler': st.fehler}
    try:
        with open(pfad + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(daten, f, ensure_ascii=False)
        os.chmod(pfad + '.tmp', 0o664)
        os.replace(pfad + '.tmp', pfad)
    except OSError as ex:
        log.warning('hotspot.json: %s', ex)


def zustand_lesen():
    from ..core import pfade
    try:
        with open(os.path.join(pfade.run(), 'hotspot.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main():
    logging.basicConfig(level=os.environ.get('PIAGER_LOG', 'INFO'), format='%(asctime)s %(levelname)s %(message)s')
    if not wlan.vorhanden():
        log.error('NetworkManager (nmcli) fehlt - kein Hotspot')
        while True:
            time.sleep(3600)
    st = Steuerung()
    vorher = None
    while True:
        try:
            e = einstellungen()
            st.schritt(e)
            zustand_schreiben(st, e, st.lage)
        except Exception:
            log.exception('Hotspot')
        time.sleep(takt(vorher, st.lage))
        vorher = dict(st.lage)


def takt(vorher, lage):
    """seltener prüfen, wenn alles ruhig ist (jede Prüfung startet nmcli/iw - auf dem Pi Zero spürbar)"""
    if lage and lage.get('sta') and lage == vorher:
        return TAKT_RUHIG
    return TAKT


if __name__ == '__main__':
    main()
