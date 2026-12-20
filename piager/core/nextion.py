# -*- coding: utf-8 -*-
"""
Nextion-Touchdisplay (Original pi_ager_cl_nextion.py) als eigener Dienst piager-nextion.

Gleiche Display-Firmware wie das Original (Seiten 1-19, Themen „fridge“ und „steak“). Der Dienst liest den
Zustand des Regeldienstes und schickt dessen Befehle (Licht, Start/Stopp, Sollwerte) - er schaltet selbst keine
Relais. Serielle Schnittstelle /dev/serial0, 9600 Baud; die serielle Konsole muss aus sein
(install.sh: enable_uart=1, console=serial0 aus der cmdline entfernt).

Protokoll (Nextion Instruction Set): Befehl als Text + FF FF FF. Antworten/Ereignisse enden ebenfalls auf FF FF FF:
  65 seite komponente ereignis   Beruehrung        71 b0 b1 b2 b3   Zahl (get)      70 text   Text (get)
  86 Schlaf  87 Aufwachen  88 bereit  00 00 00 Start
"""
import logging
import os
import socket
import subprocess
import threading
import datetime
import time

from . import austausch
from ..settings import schema, store

log = logging.getLogger('piager.nextion')
ENDE = b'\xff\xff\xff'
DISPLAYS = {1: 'NX3224K028', 2: 'NX3224F028', 3: 'NX3224T028', 4: 'NX3224K024', 5: 'NX3224F024', 6: 'NX3224T024'}
INFO_SEITEN = (6, 14)                                # Info-Seite mit QR-Code qr0 (Thema fridge/steak)
QR_MAX = 30                                          # txt_maxl von qr0 in der Firmware
LICHT_MINUTEN = 10                                   # Original light_timer: 600 s
ROT = 63488                                          # Nextion RGB565
WARN_FELDER = (('txt_temp', 't'), ('txt_humid', 'rh'))

# (Seite, Komponente) -> Aktionen, abgeleitet aus button_waiter des Originals
TASTEN = {
    (1, 8): ('licht',), (1, 7): ('seite', 2), (1, 9): ('seite', 6),
    (2, 6): ('licht',), (2, 1): ('seite', 1), (2, 2): ('seite', 3), (2, 3): ('seite', 4), (2, 4): ('seite', 7),
    (2, 5): ('info', 6), (2, 7): ('thema',), (2, 8): ('regler', 17), (2, 9): ('seite', 6),
    (3, 1): ('licht',), (3, 10): ('seite', 2), (3, 11): ('seite', 1), (3, 12): ('seite', 6),
    (4, 1): ('licht',), (4, 2): ('seite', 2), (4, 11): ('seite', 1), (4, 12): ('seite', 6),
    (6, 1): ('licht',), (6, 2): ('seite', 2), (6, 7): ('seite', 1),
    (7, 1): ('licht',), (7, 2): ('seite', 2), (7, 7): ('seite', 1), (7, 12): ('seite', 6),
    (9, 7): ('seite', 10), (9, 8): ('licht',), (9, 18): ('seite', 14),
    (10, 6): ('licht',), (10, 1): ('seite', 9), (10, 2): ('seite', 12), (10, 5): ('thema',), (10, 3): ('seite', 15),
    (10, 4): ('info', 14), (10, 7): ('regler', 19), (10, 8): ('seite', 14),
    (12, 1): ('seite', 10), (12, 10): ('seite', 9), (12, 11): ('licht',), (12, 12): ('seite', 14),
    (14, 1): ('seite', 10), (14, 6): ('seite', 9), (14, 7): ('licht',),
    (15, 7): ('seite', 10), (15, 5): ('seite', 9), (15, 6): ('licht',), (15, 12): ('seite', 14),
    (17, 3): ('seite', 2), (17, 4): ('seite', 1), (17, 2): ('licht',), (17, 5): ('start_stopp',),
    (17, 8): ('sollwerte',), (17, 10): ('seite', 6),
    (19, 2): ('seite', 10), (19, 3): ('seite', 9), (19, 4): ('licht',), (19, 8): ('start_stopp',),
    (19, 1): ('sollwerte',), (19, 9): ('seite', 14),
}
LED = (('umluft', 'led_circulate'), ('kuehlen', 'led_compressor'), ('abluft', 'led_exhaust'), ('heizung', 'led_heater'),
       ('licht', 'led_light'), ('uv', 'led_uv'), ('befeuchter', 'led_humid'), ('entfeuchter', 'led_dehumid'))


def _z(x, fmt='%.1f'):
    return '--.-' if x is None else fmt % x


def nacht(jetzt, von, bis):
    """jetzt (datetime) zwischen von und bis ('hh:mm', auch ueber Mitternacht)"""
    try:
        a = tuple(int(x) for x in von.split(':'))
        b = tuple(int(x) for x in bis.split(':'))
    except (AttributeError, ValueError):
        return False
    j = (jetzt.hour, jetzt.minute)
    if a == b:
        return False
    return a <= j < b if a < b else (j >= a or j < b)


class Verbindung:
    """serielle Verbindung; liest Ereignisse in einem Faden"""

    def __init__(self, port='/dev/serial0', baud=9600, seriell=None):
        if seriell is None:
            import serial
            seriell = serial.Serial(port, baud, timeout=0.2)
        self.s = seriell
        self.ereignisse = []
        self._antwort = None
        self._antwort_da = threading.Event()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._puffer = b''
        threading.Thread(target=self._lesen, name='nextion-lesen', daemon=True).start()

    def senden(self, text):
        with self._lock:
            self.s.write(text.encode('latin-1', 'replace') + ENDE)

    def setze(self, name, wert):
        if isinstance(wert, str):
            self.senden(f'{name}="{wert.replace(chr(34), chr(39))}"')
        else:
            self.senden(f'{name}={int(wert)}')

    def hole(self, name, warten=1.0):
        self._antwort_da.clear()
        self._antwort = None
        self.senden(f'get {name}')
        if self._antwort_da.wait(warten):
            return self._antwort
        return None

    def _lesen(self):
        while not self._stop.is_set():
            try:
                daten = self.s.read(64)
            except Exception as e:
                log.warning('Nextion lesen: %s', e)
                time.sleep(2)
                continue
            if not daten:
                continue
            self._puffer += daten
            while ENDE in self._puffer:
                nachricht, self._puffer = self._puffer.split(ENDE, 1)
                self._auswerten(nachricht)

    def _auswerten(self, n):
        if not n:
            return
        art = n[0]
        if art == 0x65 and len(n) >= 4:
            self.ereignisse.append(('tippen', n[1], n[2], n[3]))
        elif art == 0x71 and len(n) >= 5:
            self._antwort = int.from_bytes(n[1:5], 'little', signed=True)
            self._antwort_da.set()
        elif art == 0x70:
            self._antwort = n[1:].decode('latin-1')
            self._antwort_da.set()
        elif art == 0x87:
            self.ereignisse.append(('aufwachen',))
        elif art in (0x88, 0x00):
            self.ereignisse.append(('start',))

    def schliessen(self):
        self._stop.set()
        try:
            self.s.close()
        except Exception:
            pass


class Display:
    def __init__(self, verbindung, befehl=austausch.befehl_senden, zustand=austausch.zustand_lesen,
                 einstellungen=store.laden, uhr=time.time):
        self.v = verbindung
        self.befehl, self.zustand, self.einstellungen, self.uhr = befehl, zustand, einstellungen, uhr
        self.seite = 1
        self.thema = 'fridge'
        self.licht_an = False
        self.licht_bis = 0.0
        self.offline_gezeigt = False
        self._einst, self._einst_zeit = None, -1e9
        self._dim = None
        self._farbe = {}                 # (seite, feld) -> Schriftfarbe der Firmware (vor dem ersten Blinken gelesen)
        self._rot = set()                # (seite, feld), die gerade rot sind
        self._takt = False

    def anbindung(self):
        """Display-Einstellungen, hoechstens alle 30 s neu gelesen"""
        if self.uhr() - self._einst_zeit > 30 or self._einst is None:
            try:
                self._einst = self.einstellungen()['anbindung']
            except Exception:
                self._einst = self._einst or {}
            self._einst_zeit = self.uhr()
        return self._einst

    # ---- Anzeige
    def start(self):
        self.info_werte()
        self.v.setze('sleep', 0)
        self.v.senden('page 1')
        self.v.setze('thsp', int(self.anbindung().get('display_schlaf', 60)))
        self.seite = 1
        self._dim = None
        self._farbe, self._rot = {}, set()
        self.helligkeit()

    def helligkeit(self):
        """tagsueber/nachts (neu 18.12.2026); dim gilt bis zum Neustart des Displays, dims wuerde Flash schreiben"""
        a = self.anbindung()
        wert = a.get('display_hell', 100)
        if nacht(datetime.datetime.fromtimestamp(self.uhr()), a.get('display_nacht_von', '22:00'),
                 a.get('display_nacht_bis', '06:00')):
            wert = a.get('display_nacht_hell', 20)
        wert = max(0, min(100, int(wert)))
        if wert != self._dim:
            self.v.setze('dim', wert)
            self._dim = wert

    def warnen(self, z):
        """Abweichung des Durchschnitts / Stoerung: Wert blinkt langsam rot (Takt = Aktualisierung alle 3 s)"""
        an = self.anbindung().get('display_warnen', True) and z.get('laeuft')
        ab = z.get('abweichung') or {}
        self._takt = not self._takt
        for feld, k in WARN_FELDER:
            schluessel = (self.seite, feld)
            warn = an and (ab.get(k) or (k == 't' and z.get('stoerung')))
            rot = warn and self._takt
            if rot and schluessel not in self._rot:
                if schluessel not in self._farbe:
                    farbe = self.v.hole(f'{feld}.pco', warten=0.5)
                    if farbe is None:            # Firmware antwortet nicht: Farbe nicht anfassen
                        continue
                    self._farbe[schluessel] = farbe
                self.v.setze(f'{feld}.pco', ROT)
                self._rot.add(schluessel)
            elif not rot and schluessel in self._rot:
                self.v.setze(f'{feld}.pco', self._farbe[schluessel])
                self._rot.discard(schluessel)

    def info_werte(self):
        e = self.einstellungen()
        self.v.setze('values.displ_version.txt', DISPLAYS.get(int(e['anbindung'].get('display_typ', 1)), 'NX3224T024'))
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'VERSION')) as f:
                version = f.read().strip()
        except OSError:
            version = '?'
        self.v.setze('values.sw_version.txt', version)
        try:
            with open('/proc/device-tree/model') as f:
                modell = f.read().strip('\x00\n ')
        except OSError:
            modell = 'unknown'
        self.v.setze('values.pi_model.txt', modell)
        self.v.setze('values.status_light.val', 1 if self.licht_an else 0)

    def licht_knopf(self):
        an = self.licht_an
        self.v.setze('btn_light.pic', (13 if an else 12) if self.thema == 'fridge' else (41 if an else 39))
        self.v.setze('values.status_light.val', 1 if an else 0)

    def zustaende(self, z):
        r = z.get('relais') or {}
        for g, name in LED:
            self.v.setze(f'{name}.pic', 47 if r.get(g) else 10)

    def grundwerte(self, z):
        m = z.get('messwerte') or {}
        self.v.setze('txt_temp_set.txt', _z(m.get('soll_t')))
        self.v.setze('txt_humid_set.txt', _z(m.get('soll_rh')))
        an = z.get('laeuft')
        t, rh, ab = m.get('t'), m.get('rh'), z.get('abs_innen')
        m1 = z.get('mittel_1h') or {}
        if self.anbindung().get('display_werte', 'durchschnitt') == 'durchschnitt' and (m1.get('minuten') or 0) >= 10:
            t = m1['t'] if m1.get('t') is not None else t       # wie die grossen Werte der Uebersicht
            rh = m1['rh'] if m1.get('rh') is not None else rh
            ab = m1['abs'] if m1.get('abs') is not None else ab
        self.v.setze('txt_temp.txt', _z(t) if an else '--.-')
        self.v.setze('txt_humid.txt', _z(rh) if an else '--.-')
        self.v.setze('txt_humabs.txt', _z(ab) if an else '--.-')
        self.warnen(z)

    def seite9(self, z):
        self.zustaende(z)
        self.grundwerte(z)
        m = z.get('messwerte') or {}
        self.v.setze('txt_humabs_ext.txt', _z(z.get('abs_aussen')) if z.get('laeuft') and m.get('t_aussen') is not None
                     else '--.-')

    def erweiterte_werte(self, z):
        m, an = z.get('messwerte') or {}, z.get('laeuft')
        zb = z.get('zubehoer') or {}
        fl = zb.get('fleisch') or {}
        aussen = an and m.get('t_aussen') is not None
        self.v.setze('txt_temp_ext.txt', _z(m.get('t_aussen')) if aussen else '--.-')
        self.v.setze('txt_humid_ext.txt', _z(m.get('rh_aussen')) if aussen else '--.-')
        self.v.setze('txt_humabs_ext.txt', _z(z.get('abs_aussen')) if aussen else '--.-')
        for i in (1, 2, 3):
            self.v.setze(f'txt_temp_meat{i}.txt', _z(fl.get(f'fleisch{i}')) if an else '--.-')
        for nr in ('1', '2'):
            w = (zb.get('waagen') or {}).get(nr) or {}
            self.v.setze(f'txt_scale{nr}.txt', _z(w.get('wert'), '%.0f') if w.get('aktiv') else '--.-')

    def netzwerk(self):
        try:
            ssid = subprocess.run(['iwgetid', '-r'], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            ssid = ''
        try:
            ip = subprocess.run(['hostname', '-I'], capture_output=True, text=True, timeout=3).stdout.split()
        except (OSError, subprocess.SubprocessError):
            ip = []
        return ssid, ip[0] if ip else ''

    def wlan_knopf(self):
        ssid, ip = self.netzwerk()
        bild = 55 if not ssid and not ip else (44 if ssid and ip else 54)
        self.v.setze('btn_wifi.pic', bild)
        self.v.setze('btn_wifi.pic2', bild)

    def regler_laden(self):
        b = self.einstellungen()['betrieb']
        self.v.setze('n_temp_soll.val', round(b['soll_temperatur']))
        self.v.setze('n_hum_soll.val', round(b['soll_feuchte']))
        self.v.setze('n_mod.val', int(b['modus']))

    def offline(self):
        self.v.setze('sleep', 0)
        self.v.senden('page 5' if self.thema == 'fridge' else 'page 13')
        self.v.setze('thsp', 0)

    # ---- Bedienung
    def tippen(self, seite, komp):
        gewechselt = seite != self.seite
        if gewechselt:                                  # Firmware hat selbst die Seite gewechselt
            self._rot = {x for x in self._rot if x[0] != seite}
        self.seite = seite
        if gewechselt:
            self.qr_setzen()
        aktion = TASTEN.get((seite, komp))
        if seite in (0, 8) and not aktion:              # Startbild: weiter zur Hauptseite
            self.wechseln(1 if seite == 0 else 9)
            return
        if not aktion:
            return
        a = aktion[0]
        if a == 'seite':
            self.wechseln(aktion[1])
        elif a == 'info':
            self.info_werte()
            self.wechseln(aktion[1])
        elif a == 'regler':
            self.wechseln(aktion[1])
            self.regler_laden()
        elif a == 'thema':
            self.thema = 'fridge' if self.thema == 'steak' else 'steak'
            self.wechseln(2 if self.thema == 'fridge' else 10)
        elif a == 'licht':
            self.licht_an = not self.licht_an
            self.licht_bis = self.uhr() + LICHT_MINUTEN * 60 if self.licht_an else 0
            self.befehl('licht', **({'an': True, 'minuten': LICHT_MINUTEN} if self.licht_an else {'an': None}))
            self.licht_knopf()
        elif a == 'start_stopp':
            wert = self.v.hole('btn_piager.val')
            if wert is not None:
                self.befehl('start' if wert else 'stop')
        elif a == 'sollwerte':
            self.sollwerte()

    def sollwerte(self):
        z = self.zustand() or {}
        if z.get('reifetabelle'):                        # Original: bei laufender Reifetabelle nicht speichern
            self.regler_laden()
            return
        t, rh, mod = (self.v.hole(n) for n in ('n_temp_soll.val', 'n_hum_soll.val', 'n_mod.val'))
        if None in (t, rh, mod):
            return
        f = schema.feld('betrieb', 'soll_temperatur')
        t = min(f.max, max(f.min, t))
        rh = min(99, max(0, rh))
        mod = min(4, max(0, mod))
        self.v.setze('n_temp_soll.val', t)
        self.v.setze('n_hum_soll.val', rh)
        self.v.setze('n_mod.val', mod)
        self.befehl('sollwerte', soll_temperatur=t, soll_feuchte=rh, modus=mod)

    def qr_setzen(self):
        """Info-Seiten 6/14: QR-Code qr0 zeigt in der Firmware fest auf http://pi-ager.org - eigene Adresse
        setzen (Wunsch 20.12.2026). Die Firmware laedt den Text bei jedem Seitenaufruf neu, daher je Aufruf."""
        if self.seite not in INFO_SEITEN:
            return
        url = (self.anbindung().get('display_qr') or '').strip()[:QR_MAX]
        if url:
            self.v.setze('qr0.txt', url)

    def wechseln(self, seite):
        self.v.senden(f'page {seite}')
        self.seite = seite
        self.qr_setzen()
        self._rot = {x for x in self._rot if x[0] != seite}     # Seitenwechsel laedt die Firmware-Farben neu

    def aktualisieren(self):
        """alle 3 s wie im Original: Werte der aktuellen Seite"""
        if self.licht_an and self.uhr() >= self.licht_bis:          # Original turn_off_light nach 10 min
            self.licht_an = False
            self.licht_knopf()
        z = self.zustand() or {}
        alt = not z.get('zeit') or (not z.get('simulation') and time.time() - z['zeit'] > 60)
        if alt:
            if not self.offline_gezeigt:
                self.offline()
                self.offline_gezeigt = True
            return
        if self.offline_gezeigt:
            self.offline_gezeigt = False
            self.start()
        self.helligkeit()
        s = self.seite
        if s == 1:
            self.grundwerte(z)
        elif s == 3:
            self.zustaende(z)
        elif s in (4, 12):
            self.erweiterte_werte(z)
        elif s in (6, 14):
            ssid, ip = self.netzwerk()
            self.v.setze('txt_wifi_conn.txt', ssid)
            self.v.setze('txt_ip_address.txt', ip)
        elif s == 9:
            self.seite9(z)
        elif s in (17, 19):
            self.v.setze('btn_piager.val', 1 if z.get('laeuft') else 0)
        if s not in (0, 5, 8, 13):
            self.wlan_knopf()

    def ereignisse(self):
        while self.v.ereignisse:
            e = self.v.ereignisse.pop(0)
            if e[0] == 'tippen':
                self.tippen(e[1], e[2])
            elif e[0] == 'aufwachen':
                self.licht_knopf()
            elif e[0] == 'start':
                self.start()


def main():
    logging.basicConfig(level=os.environ.get('PIAGER_LOG', 'INFO'), format='%(asctime)s %(levelname)s %(message)s')
    v = d = None
    while True:
        try:
            aktiv = store.laden()['anbindung'].get('display_aktiv')
        except Exception:
            aktiv = False
        if not aktiv:
            if v:
                v.schliessen()
                v = d = None
            time.sleep(30)
            continue
        try:
            if v is None:
                v = Verbindung(os.environ.get('PIAGER_NEXTION_PORT', '/dev/serial0'))
                d = Display(v)
                d.start()
                log.info('Nextion verbunden (%s)', socket.gethostname())
            d.ereignisse()
            d.aktualisieren()
        except Exception as e:
            log.warning('Nextion: %s – neuer Versuch in 30 s', e)
            if v:
                v.schliessen()
            v = d = None
            time.sleep(30)
            continue
        for _ in range(15):                          # Beruehrungen schnell beantworten, Werte alle 3 s
            time.sleep(0.2)
            if v.ereignisse:
                d.ereignisse()


if __name__ == '__main__':
    main()
