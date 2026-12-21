# -*- coding: utf-8 -*-
"""Display-Firmware wie im Original (mitgeliefert, .tft oder .zip mit pi-ager.tft) und Anleitungen auf System"""
import io
import json
import os
import unittest
import zipfile

from piager.tests.sprache_hilfe import Umgebung


class DisplayFirmwareTest(unittest.TestCase):
    def _auftrag(self, u):
        d = os.path.join(os.environ['PIAGER_VAR'], 'update')
        with open(os.path.join(d, 'auftrag.json')) as f:
            a = json.load(f)
        os.remove(os.path.join(d, 'auftrag.json'))
        return a

    def test_mitgeliefert_zip_tft(self):
        from piager.werkzeuge.update import eingebaute_firmware, DISPLAY_TYPEN
        self.assertEqual(len(DISPLAY_TYPEN), 6)
        self.assertTrue(eingebaute_firmware(1).endswith('pi-ager.tft'))        # aus var/www/nextion des Originals
        self.assertIsNone(eingebaute_firmware(9))
        with Umgebung() as u:
            r = u.c.post('/system/display', data={'csrf': 'x', 'quelle': 'eingebaut'})
            self.assertEqual(r.status_code, 302)
            a = self._auftrag(u)
            self.assertEqual((a['aktion'], a['quelle'], a['typ']), ('display', 'eingebaut', 1))
            puffer = io.BytesIO()
            with zipfile.ZipFile(puffer, 'w') as z:
                z.writestr('ordner/pi-ager.tft', b'TFT-INHALT')
            puffer.seek(0)
            u.c.post('/system/display', data={'csrf': 'x', 'firmware': (puffer, 'pi-ager.zip')},
                     content_type='multipart/form-data')
            self.assertEqual(self._auftrag(u)['aktion'], 'display')
            ziel = os.path.join(os.environ['PIAGER_VAR'], 'update', 'eingang', 'display.tft')
            with open(ziel, 'rb') as f:
                self.assertEqual(f.read(), b'TFT-INHALT')
            u.c.post('/system/display', data={'csrf': 'x', 'firmware': (io.BytesIO(b'x'), 'falsch.bin')},
                     content_type='multipart/form-data')
            self.assertFalse(os.path.exists(os.path.join(os.environ['PIAGER_VAR'], 'update', 'auftrag.json')))

    def test_systemseite_anleitungen(self):
        with Umgebung() as u:
            t = ''.join(u.c.get(a).get_data(as_text=True) for a in
                        ('/einstellungen/waagen', '/einstellungen/display', '/einstellungen/sensoren'))
            for s in ('Anleitung: Waage kalibrieren', 'Anleitung: Nextion-Display', 'TelinkMiFlasher',
                      '<option value="1" selected>NX3224K028</option>', 'name="quelle" value="eingebaut"'):
                self.assertIn(s, t)


if __name__ == '__main__':
    unittest.main()
