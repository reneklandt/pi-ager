"""MiThermometer-Flash (Protokollteile), Webcam-Licht, WLAN (nmcli-Auswertung), Werkzeuge auf den Einstellungsseiten"""
import os
import struct
import unittest
import zlib
from unittest import mock

try:
    import flask
except ImportError:      # pragma: no cover
    flask = None

from piager.core import mi_flash
from piager.werkzeuge import wlan


class MiFlash(unittest.TestCase):
    def test_crc16_modbus(self):
        self.assertEqual(mi_flash.crc16_modbus(b'123456789'), 0x4B37)

    def test_mitgelieferte_firmware_gueltig(self):
        pfad = os.path.join(mi_flash.FIRMWARE_ORDNER, mi_flash.FIRMWARE_DATEI[0])
        with open(pfad, 'rb') as f:
            daten = f.read()
        mi_flash.firmware_pruefen(daten)          # wirft bei Fehler
        self.assertEqual(daten[8:12], b'KNLT')
        # CRC32 ohne Abschluss-XOR über alles außer den letzten 4 Byte
        self.assertEqual(struct.unpack('<I', daten[-4:])[0], ~zlib.crc32(daten[:-4]) & 0xFFFFFFFF)

    def test_firmware_kaputt(self):
        pfad = os.path.join(mi_flash.FIRMWARE_ORDNER, mi_flash.FIRMWARE_DATEI[0])
        with open(pfad, 'rb') as f:
            daten = bytearray(f.read())
        daten[100] ^= 0xFF
        with self.assertRaises(mi_flash.Fehler):
            mi_flash.firmware_pruefen(bytes(daten))

    def test_ota_pakete(self):
        daten = bytes(range(40))
        pakete = list(mi_flash.ota_pakete(daten))
        self.assertEqual(len(pakete), 3)                       # 40 Byte -> 3 Blöcke à 16, Rest mit 0xFF
        for nr, p in enumerate(pakete):
            self.assertEqual(len(p), 20)
            self.assertEqual(struct.unpack('<H', p[:2])[0], nr)
            self.assertEqual(struct.unpack('<H', p[18:])[0], mi_flash.crc16_modbus(p[:18]))
        self.assertEqual(pakete[2][2 + 8:18], b'\xff' * 8)
        ende = mi_flash.ota_ende(len(pakete))
        self.assertEqual(ende[:2], b'\x02\xff')
        last, inv = struct.unpack('<HH', ende[2:6])
        self.assertEqual(last, 2)
        self.assertEqual(inv, ~2 & 0xFFFF)

    def test_konfiguration_hin_und_zurueck(self):
        roh = bytes([0x55, 0x48, 0x85, 0x00, 0xFE, 0x03, 40, 4, 0x1F, 50, 0x37, 4, 0])
        k = mi_flash.konfiguration_lesen(roh)
        self.assertEqual(k['version'], '4.8')
        self.assertEqual(k['hw'], 4)
        self.assertEqual(k['werbeformat'], 1)
        self.assertEqual(k['temp_offset'], -2)
        b = mi_flash.konfiguration_bytes(k)
        self.assertEqual(b, bytes([0x55]) + roh[2:])
        self.assertEqual(mi_flash.konfiguration_lesen(bytes([0x55, 0x48]) + b[1:]), k)

    def test_firmware_fuer_unbekannte_hardware(self):
        self.assertIsNotNone(mi_flash.firmware_fuer(4))
        with self.assertRaises(mi_flash.Fehler):
            mi_flash.firmware_fuer(99)


class WebcamLetztesBild(unittest.TestCase):
    """Wunsch 18.12.2026: das letzte Bild bleibt stehen, neu nur auf Knopfdruck, Fehler behalten das alte Bild"""
    def setUp(self):
        import flask
        import tempfile
        from piager.web import webcam
        self.webcam, self.tmp = webcam, tempfile.TemporaryDirectory()
        self.ziel = os.path.join(self.tmp.name, 'webcam.jpg')
        self.app = flask.Flask(__name__)
        self.aufnahmen = []
        self.env = mock.patch.dict(os.environ, {'PIAGER_HARDWARE': 'pi'})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _art(self, fehler=None):
        def aufnehmen(einst, ziel):
            self.aufnahmen.append(ziel)
            if fehler:
                return fehler
            with open(ziel, 'wb') as f:
                f.write(b'\xff\xd8neu')
        return aufnehmen

    def _bild(self, art, neu=False, licht=None):
        with mock.patch.dict(self.webcam.ARTEN, {'usb': art}), self.app.test_request_context():
            r = self.webcam.bild({'webcam_art': 'usb'}, self.ziel, licht=licht, neu=neu)
            r.direct_passthrough = False
            return r, r.get_data()

    def test_ohne_bild_wird_aufgenommen(self):
        r, d = self._bild(self._art())
        self.assertEqual(d, b'\xff\xd8neu')
        self.assertEqual(len(self.aufnahmen), 1)

    def test_letztes_bild_ohne_aufnahme_und_licht(self):
        with open(self.ziel, 'wb') as f:
            f.write(b'\xff\xd8alt')
        licht = mock.Mock()
        r, d = self._bild(self._art(), licht=licht)
        self.assertEqual(d, b'\xff\xd8alt')
        self.assertEqual(self.aufnahmen, [])
        licht.assert_not_called()

    def test_neu_und_fehler_behaelt_altes_bild(self):
        with open(self.ziel, 'wb') as f:
            f.write(b'\xff\xd8alt')
        os.utime(self.ziel, (1, 1))
        r, d = self._bild(self._art(('Keine Kamera', 'weg')), neu=True)
        self.assertEqual(d, b'\xff\xd8alt')
        self.assertIn('Keine%20Kamera', r.headers['X-Webcam-Fehler'])
        r, d = self._bild(self._art(), neu=True)
        self.assertEqual(d, b'\xff\xd8neu')
        self.assertNotIn('X-Webcam-Fehler', r.headers)

    def test_ohne_altes_bild_platzhalter(self):
        r, d = self._bild(self._art(('Keine Kamera', '')), neu=True)
        self.assertIn('svg', r.mimetype)
        self.assertIn('X-Webcam-Fehler', r.headers)


class WebcamLicht(unittest.TestCase):
    def setUp(self):
        from piager.web import webcam
        self.webcam = webcam
        self.befehle, self.relais, self.t = [], {'licht': False}, [0.0]

    def lauf(self, modus='automatik', licht=True, an_nach=None):
        def warten(s):
            self.t[0] += s
            if an_nach is not None and self.t[0] >= an_nach:
                self.relais['licht'] = True
        return self.webcam.licht_fuer_bild({'licht_modus': modus}, {'webcam_licht': licht},
                                           lambda: {'relais': dict(self.relais)},
                                           lambda n, **w: self.befehle.append((n, w)), warten, lambda: self.t[0])

    def test_nur_mit_haken_in_jedem_modus(self):
        self.assertFalse(self.lauf('automatik', licht=False))
        self.assertFalse(self.lauf('aus', licht=False))
        self.assertEqual(self.befehle, [])
        self.relais['licht'] = True
        self.assertTrue(self.lauf('aus'))           # Licht schon an: nur verlaengern, nicht warten
        self.assertEqual(self.befehle[-1][0], 'licht')
        self.relais['licht'] = False
        self.assertTrue(self.lauf('aus', an_nach=2))
        self.assertTrue(self.befehle[-1][1]['an'])

    def test_schaltet_und_wartet_auf_relais(self):
        self.assertTrue(self.lauf(an_nach=3))
        self.assertEqual(self.befehle[0][0], 'licht')
        self.assertTrue(self.befehle[0][1]['an'])
        self.assertGreater(self.befehle[0][1]['sekunden'], 0)
        self.assertLess(self.t[0], 6)

    def test_gibt_nach_zeitlimit_auf(self):
        self.assertFalse(self.lauf(an_nach=None))
        self.assertGreaterEqual(self.t[0], 12)


class Wlan(unittest.TestCase):
    def test_zeilen_mit_maskierung(self):
        self.assertEqual(wlan.zeilen('*:Mein\\:Netz:72:WPA2:6\n:Gast::--:1\n'),
                         [['*', 'Mein:Netz', '72', 'WPA2', '6'], ['', 'Gast', '', '--', '1']])

    def test_suchen_staerkstes_signal(self):
        aus = ('*:Heim:60:WPA2:6\n:Heim:80:WPA2:36\n::40:WPA2:11\n:Gast:20::1\n')
        with mock.patch.object(wlan, '_nmcli', return_value=mock.Mock(stdout=aus, returncode=0)):
            netze = wlan.suchen()
        self.assertEqual([n['ssid'] for n in netze], ['Heim', 'Gast'])
        self.assertTrue(netze[0]['verbunden'])
        self.assertEqual(netze[0]['signal'], 80)
        self.assertEqual(netze[1]['sicherheit'], '')

    def test_profil_text(self):
        t = wlan.profil_text('Mein;Netz', 'geheim123', sae=True)
        self.assertIn('ssid=Mein\\;Netz', t)
        self.assertIn('key-mgmt=sae', t)
        self.assertIn('psk=geheim123', t)
        self.assertNotIn('[wifi-security]', wlan.profil_text('Offen', ''))
        for falsch in (('', 'geheim123'), ('x' * 33, 'geheim123'), ('Netz', 'kurz'), ('Netz', 'zeilen\numbruch')):
            with self.assertRaises(wlan.Fehler):
                wlan.profil_text(*falsch)

    def test_vergessen_schuetzt_aktive_und_zugangspunkt(self):
        z = wlan.simulation()
        with mock.patch.object(wlan, 'zustand', return_value=z), mock.patch.object(wlan, '_nmcli') as n:
            with self.assertRaises(wlan.Fehler):
                wlan.vergessen('PI_AGER_AP')
            with self.assertRaises(wlan.Fehler):
                wlan.vergessen('pi-ager Heimnetz')
            wlan.vergessen('Gartenhaus')
            n.assert_called_once_with('connection', 'delete', 'id', 'Gartenhaus')

    def test_ergebnis_ohne_kennwort(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(wlan, 'verbinden', return_value='Verbunden.'), \
                mock.patch.object(wlan, 'zustand', return_value=wlan.simulation()):
            wlan.auftrag({'aktion': 'wlan', 'unter': 'verbinden', 'ssid': 'Heim', 'kennwort': 'geheim123'}, d)
            with open(os.path.join(d, 'wlan.json')) as f:
                inhalt = f.read()
        self.assertNotIn('geheim123', inhalt)
        self.assertTrue(json.loads(inhalt)['ok'])


@unittest.skipIf(flask is None, 'flask fehlt')
class Einstellungsseiten(unittest.TestCase):
    def test_werkzeuge_auf_den_seiten(self):
        from piager.tests import sprache_hilfe as h
        from piager.settings import store
        with h.Umgebung() as u:
            u.c.set_cookie('sprache', 'de')
            store.aendern({'waagen': {'waage1_aktiv': True}})
            erwartet = {'sensoren': ('id="bluetooth"', 'id="mi-werkzeug"', 'system.js'),
                        'waagen': ('waage_tara', 'Waagen-Wizard starten'),
                        'webcam': ('id="kamera-suchen"', 'system.js'),
                        'display': ('id="display-fortschritt"', 'system.js'),
                        'wlan': ('data-wlan', 'id="wlan-verbinden"'),
                        'benachrichtigung': ('Anleitung: Gotify einrichten', 'Anleitung: Monitor64 einrichten')}
            for gruppe, teile in erwartet.items():
                html = u.c.get('/einstellungen/' + gruppe).get_data(as_text=True)
                for t in teile:
                    self.assertIn(t, html, gruppe)
            betrieb = u.c.get('/einstellungen/betrieb').get_data(as_text=True)
            self.assertNotIn('data-aktion="licht"', betrieb)

    def test_api_sim(self):
        from piager.tests import sprache_hilfe as h
        with h.Umgebung() as u:
            self.assertTrue(u.c.get('/api/kameras').get_json()['kameras'])
            self.assertEqual(u.c.get('/api/wlan').get_json()['zustand']['land'], 'DE')
            r = u.c.post('/wlan/suchen', json={}, headers={'X-CSRF': 'x'}).get_json()
            self.assertTrue(r['ok'])
            self.assertTrue(r['ergebnis']['netze'])

    def test_verlauf_mit_endzeit(self):
        import time
        from piager.tests import sprache_hilfe as h
        with h.Umgebung() as u:
            bis = time.time() - 86400
            j = u.c.get(f'/api/verlauf?stunden=2&bis={bis:.0f}').get_json()
            self.assertAlmostEqual(j['bis'], round(bis), delta=1)
            self.assertAlmostEqual(j['von'], j['bis'] - 7200, delta=1)
            zukunft = u.c.get(f'/api/verlauf?stunden=1&bis={time.time() + 9999:.0f}').get_json()
            self.assertLess(zukunft['bis'], time.time() + 5)
            self.assertEqual(u.c.get(f'/diagramme/csv?stunden=1&bis={bis:.0f}').status_code, 200)


if __name__ == '__main__':
    unittest.main()
