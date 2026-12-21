# -*- coding: utf-8 -*-
"""Waagen-Wizard, Display-Firmware mit Fortschritt (eigener Uploader) und Bluetooth-Geraeteliste"""
import json
import os
import tempfile
import time
import unittest

from piager.tests.sprache_hilfe import Umgebung

EOL = b'\xff\xff\xff'


class NachgebildetesDisplay:
    """antwortet wie ein Nextion: connect -> comok, whmi-wri -> 0x05, je 4096 Byte -> 0x05"""

    def __init__(self, baud_ok=9600, modell='NX3224T024_011R', abbruch_bei=None):
        self.baud_ok, self.modell, self.abbruch_bei = baud_ok, modell, abbruch_bei
        self.baudrate, self.raus, self.upload, self.empfangen, self.offen = None, b'', None, 0, True

    def fabrik(self, port, baud):
        self.baudrate = baud
        return self

    def write(self, daten):
        if self.upload is not None:
            self.empfangen += len(daten)
            if self.abbruch_bei is None or self.empfangen < self.abbruch_bei:
                self.raus += b'\x05'
            return
        if self.baudrate != self.baud_ok:
            return
        if daten.endswith(b'connect' + EOL):
            self.raus += b'comok 1,30614-0,' + self.modell.encode() + b',52,61488,D264B8204F0E1828,16777216' + EOL
        elif daten.startswith(b'whmi-wri'):
            self.upload = int(daten.split(b' ')[1].split(b',')[0])
            self.raus += b'\x05'

    def read(self, n):
        r, self.raus = self.raus[:n], self.raus[n:]
        return r

    def reset_input_buffer(self):
        self.raus = b''

    def close(self):
        self.offen = False


class LangsamesDisplay(NachgebildetesDisplay):
    """bestaetigt den zweiten Block erst nach 2 s (Flash schreiben, am echten Display beobachtet)"""
    def __init__(self, **k):
        super().__init__(**k)
        self.bloecke, self.spaet = 0, None

    def write(self, daten):
        if self.upload is not None:
            self.empfangen += len(daten)
            self.bloecke += 1
            if self.bloecke == 2:
                self.spaet = time.monotonic() + 2.0
            else:
                self.raus += b'\x05'
            return
        super().write(daten)

    def read(self, n):
        if self.spaet and time.monotonic() >= self.spaet:
            self.raus, self.spaet = self.raus + b'\x05', None
        return super().read(n)


class NextionUploadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix='.tft', delete=False)
        self.tmp.write(os.urandom(10000))
        self.tmp.close()

    def tearDown(self):
        os.remove(self.tmp.name)

    def test_upload_mit_fortschritt(self):
        from piager.werkzeuge import nextion_flash
        d = NachgebildetesDisplay()
        schritte = []
        r = nextion_flash.flashen(self.tmp.name, typ='NX3224T024', fortschritt=schritte.append,
                                  serial_fabrik=d.fabrik, baudraten=(115200, 9600))
        self.assertEqual((r['bytes'], r['baud'], d.empfangen), (10000, 9600, 10000))
        self.assertEqual(d.upload, 10000)
        self.assertEqual(d.baudrate, 115200)                  # Upload mit 115200 Baud
        self.assertEqual(schritte[-1], 100)
        self.assertEqual(len(schritte), 3)                    # 3 Bloecke zu 4096 Byte
        self.assertFalse(d.offen)

    def test_spaete_bestaetigung_und_wecken(self):
        from piager.werkzeuge import nextion_flash
        d = LangsamesDisplay()
        geschrieben = []
        alt = d.write
        d.write = lambda daten: (geschrieben.append(daten), alt(daten))[1]
        r = nextion_flash.flashen(self.tmp.name, serial_fabrik=d.fabrik, baudraten=(9600,))
        self.assertEqual(r['bytes'], 10000)
        self.assertIn(b'sleep=0' + EOL, geschrieben[:3])     # vor connect geweckt

    def test_kein_dienststart_nach_abbruch_im_upload(self):
        from piager.werkzeuge import update, nextion_flash
        with Umgebung():
            os.makedirs(update.updateverzeichnis(), exist_ok=True)
            alt_flashen, alt_ctl = nextion_flash.flashen, update._systemctl
            aufrufe = []

            def kaputt(datei, **k):
                raise nextion_flash.Fehler('abgebrochen', im_upload=True)
            nextion_flash.flashen, update._systemctl = kaputt, lambda *a: aufrufe.append(a)
            try:
                with self.assertRaises(update.Fehler):
                    update.display_firmware(self.tmp.name, behalten=True, typ=1)
                nextion_flash.flashen = lambda datei, **k: (_ for _ in ()).throw(nextion_flash.Fehler('stumm'))
                with self.assertRaises(update.Fehler):
                    update.display_firmware(self.tmp.name, behalten=True, typ=1)
            finally:
                nextion_flash.flashen, update._systemctl = alt_flashen, alt_ctl
            self.assertEqual(aufrufe, [('stop', 'piager-nextion'), ('stop', 'piager-nextion'),
                                       ('start', 'piager-nextion')])

    def test_falscher_typ_und_abbruch(self):
        from piager.werkzeuge import nextion_flash
        with self.assertRaises(nextion_flash.Fehler) as f:
            nextion_flash.flashen(self.tmp.name, typ='NX3224K028', serial_fabrik=NachgebildetesDisplay().fabrik,
                                  baudraten=(9600,))
        self.assertIn('NX3224T024', str(f.exception))
        with self.assertRaises(nextion_flash.Fehler) as f:
            nextion_flash.flashen(self.tmp.name, serial_fabrik=NachgebildetesDisplay(abbruch_bei=5000).fabrik,
                                  baudraten=(9600,), quittung_frist=0.2)
        self.assertIn('abgebrochen', str(f.exception))
        self.assertTrue(f.exception.im_upload)
        with self.assertRaises(nextion_flash.Fehler):          # Display stumm
            nextion_flash.flashen(self.tmp.name, serial_fabrik=NachgebildetesDisplay(baud_ok=1).fabrik,
                                  baudraten=(9600,))

    def test_status_mit_prozent(self):
        from piager.werkzeuge import update, nextion_flash
        with Umgebung():
            os.makedirs(update.updateverzeichnis(), exist_ok=True)
            alt_flashen, alt_ctl = nextion_flash.flashen, update._systemctl
            stati = []
            alt_status = update.status
            update.status = lambda *a, **k: stati.append((a, k)) or alt_status(*a, **k)
            nextion_flash.flashen = lambda datei, **k: (k['fortschritt'](50), {'modell': 'NX3224K028_011R'})[1]
            update._systemctl = lambda *a: None
            try:
                update.display_firmware(self.tmp.name, behalten=True, typ=1)
            finally:
                nextion_flash.flashen, update._systemctl, update.status = alt_flashen, alt_ctl, alt_status
            self.assertIn(({'fortschritt': 50}), [k for _, k in stati])
            self.assertEqual(stati[-1][0][0], 'fertig')


class BluetoothTest(unittest.TestCase):
    def test_liste_und_einordnen(self):
        from piager.core import mithermometer as mi
        with Umgebung():
            uhr = [1000.0]
            l = mi.Liste(uhr=lambda: uhr[0])
            l.merken('11:22:33:44:55:66', '', -50)            # ohne Namen: nicht anzeigen
            l.merken('A4:C1:38:0D:9A:44', 'LYWSD03MMC', -70)
            l.merken('A4:C1:38:5E:21:7B', 'ATC_5E217B', -60)
            l.merken('A4:C1:38:5E:21:7B', 'ATC_5E217B', -60,
                     {'temperatur': 6.4, 'feuchte': 71.2, 'akku_v': 2.94, 'akku_prozent': 80})
            l.merken('A4:C1:38:5E:21:7B', 'ATC_5E217B', -58)  # weitere Werbung ohne Werte: bleibt MiThermometer
            l.ablegen(sofort=True)
            d = mi.liste_lesen()
            self.assertEqual([g['art'] for g in d['geraete']], ['mi', 'werk'])
            self.assertEqual(d['geraete'][0]['akku'], '2.94 V')
            mi.suche_anfordern(jetzt=time.time())
            self.assertGreater(mi._suche_bis(), time.time())

    def test_seite_und_uebernehmen(self):
        from piager.core import mithermometer as mi
        from piager.settings import store
        with Umgebung() as u:
            l = mi.Liste()
            l.merken('A4:C1:38:5E:21:7B', 'ATC_5E217B', -60, {'temperatur': 6.4, 'feuchte': 71.2})
            l.ablegen(sofort=True)
            store.aendern({'sensoren': {'aussen': 'aus'}})
            html = u.c.get('/einstellungen/sensoren').get_data(as_text=True)
            self.assertIn('ATC_5E217B', html)
            self.assertIn('id="bt-suchen"', html)
            r = u.c.post('/system/bluetooth/suchen', json={}, headers={'X-CSRF': 'x'})
            self.assertTrue(r.get_json()['ok'])
            self.assertTrue(os.path.exists(os.path.join(os.environ['PIAGER_RUN'], 'bluetooth_suchen')))
            # Emulator legt zwei Beispielgeräte dazu (ATC_028A3B, Werksfirmware)
            self.assertEqual(len(u.c.get('/api/bluetooth').get_json()['geraete']), 3)
            u.c.post('/system/bluetooth/uebernehmen', data={'csrf': 'x', 'mac': 'A4:C1:38:5E:21:7B', 'name': 'ATC_5E217B'})
            s = store.laden()['sensoren']
            self.assertEqual((s['mithermometer'], s['aussen']), ('ATC_5E217B', 'mithermometer'))
            u.c.post('/system/bluetooth/uebernehmen', data={'csrf': 'x', 'mac': 'a4:c1:38:11:22:33', 'name': 'MeinSensor'})
            self.assertEqual(store.laden()['sensoren']['mithermometer'], 'A4:C1:38:11:22:33')


class WaagenWizardTest(unittest.TestCase):
    def test_schritte(self):
        from piager.core import austausch
        with Umgebung() as u:
            echt = austausch.zustand_lesen
            texte = {0: 'Waage ist leer', 1: 'misst ohne Gewicht', 2: 'name="gewicht"', 3: 'misst mit 1000 g',
                     4: 'Neuer Referenzwert', 5: 'kein Unterschied'}
            try:
                for k, text in texte.items():
                    austausch.zustand_lesen = lambda k=k: {'zubehoer': {'waagen': {'2': {
                        'kalibrierung': k, 'wert': 999.6, 'referenz': 102.4, 'gewicht_kalibrierung': 1000.0}}}}
                    html = u.c.get('/system/waage' + ('?waage=2' if k in (0, 4, 5) else '')).get_data(as_text=True)
                    self.assertIn(text, html, k)
                    self.assertIn('<h2>Waage 2</h2>', html)          # laufende Waage 2 auch ohne Angabe
            finally:
                austausch.zustand_lesen = echt
            self.assertIn('Waagen-Wizard starten', u.c.get('/einstellungen/waagen').get_data(as_text=True))

    def test_display_typ_wechseln(self):
        from piager.settings import store
        with Umgebung() as u:
            u.c.post('/system/display', data={'csrf': 'x', 'quelle': 'eingebaut', 'typ': '3'})
            self.assertEqual(store.laden()['anbindung']['display_typ'], 3)
            with open(os.path.join(os.environ['PIAGER_VAR'], 'update', 'auftrag.json')) as f:
                self.assertEqual(json.load(f)['typ'], 3)


if __name__ == '__main__':
    unittest.main()
