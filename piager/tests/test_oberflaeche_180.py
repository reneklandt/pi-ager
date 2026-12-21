# -*- coding: utf-8 -*-
"""1.8.0: Einstellungen mit Startseite und Suche, MQTT/Webcam/Display als eigene Seiten, System in Unterseiten"""
import unittest

from piager.tests.sprache_hilfe import Umgebung


class EinstellungsSeitenTest(unittest.TestCase):
    def test_seiten_decken_alle_felder_ab(self):
        from piager.settings import schema
        felder = sorted((g.daten or g.name, f.name) for g in schema.SEITEN.values() for f in g.felder)
        self.assertEqual(felder, sorted((g.name, f.name) for g in schema.GRUPPEN for f in g.felder))
        self.assertEqual(schema.SEITEN['webcam'].daten, 'anbindung')
        self.assertNotIn('anbindung', schema.SEITEN)

    def test_startseite_kacheln_und_suche(self):
        from piager.settings import schema
        with Umgebung() as u:
            s = u.c.get('/einstellungen').get_data(as_text=True)
            for n in schema.SEITEN:
                self.assertIn(f'href="/einstellungen/{n}"', s)
            self.assertIn('id="einstellungen-suche"', s)
            self.assertIn('/einstellungen/mqtt#f-mqtt_broker', s)                   # Suche springt aufs Feld
            self.assertIn('/einstellungen/mqtt?alle=1#f-schaltzustand_melden', s)  # Expertenfeld mit ?alle=1
            self.assertIn('/einstellungen/kalibrierung#kalibrierung', s)            # Werkzeuge findet die Suche auch
            self.assertEqual(s.count('class="suchtreffer"'), 1)

    def test_teilseite_speichert_nur_ihre_felder(self):
        from piager.settings import store
        with Umgebung() as u:
            store.aendern({'anbindung': {'webcam_aktiv': True, 'display_aktiv': True, 'mqtt_aktiv': False}})
            r = u.c.post('/einstellungen/mqtt', data={'csrf': 'x', 'mqtt_aktiv': 'on', 'mqtt_broker': 'b', 'mqtt_port': '1883'})
            self.assertEqual(r.status_code, 302)
            a = store.laden()['anbindung']
            self.assertTrue(a['mqtt_aktiv'])
            self.assertTrue(a['webcam_aktiv'])          # Schalter der anderen Teilseiten bleiben unberührt
            self.assertTrue(a['display_aktiv'])
            self.assertEqual(u.c.get('/einstellungen/anbindung').headers['Location'], '/einstellungen/mqtt')

    def test_werkzeuge_bei_ihren_einstellungen(self):
        with Umgebung() as u:
            k = u.c.get('/einstellungen/kalibrierung').get_data(as_text=True)
            for t in ('Schrank kalibrieren', 'Maximale Feuchte messen', 'Gelerntes zurücksetzen', 'id="einstellungen"'):
                self.assertIn(t, k)
            self.assertIn('id="kamera-suchen"', u.c.get('/einstellungen/webcam').get_data(as_text=True))
            d = u.c.get('/einstellungen/display').get_data(as_text=True)
            self.assertIn('Firmware übertragen', d)
            self.assertNotIn('mqtt_broker', d)

    def test_hilfe_als_info_knopf(self):
        with Umgebung() as u:
            s = u.c.get('/einstellungen/temperatur').get_data(as_text=True)
            self.assertIn('class="info" aria-expanded="false" aria-controls="h-hysterese_primaer"', s)
            self.assertIn('id="h-hysterese_primaer" hidden', s)


class SystemSeitenTest(unittest.TestCase):
    def test_unterseiten(self):
        with Umgebung() as u:
            seiten = {'/system': 'Raspberry Pi', '/system/last': 'id="diagramm-last"', '/system/wartung': 'Relaistest',
                      '/system/updates': 'Datensicherung', '/system/protokoll': 'name="quelle"',
                      '/system/datenbank': 'SQL-Abfrage', '/system/zugang': 'Passwort ändern'}
            for adr, text in seiten.items():
                s = u.c.get(adr).get_data(as_text=True)
                self.assertIn(text, s, adr)
                self.assertIn('id="system-nav"', s, adr)
                for ziel in seiten:
                    self.assertIn(f'href="{ziel}"', s, adr)
            g = u.c.get('/system').get_data(as_text=True)
            for weg in ('Zubehör', 'Kalibrierung starten', 'Einstellungen → System', 'id="ueber"'):
                self.assertNotIn(weg, g)
            self.assertIn('"kalibrierung": "/einstellungen/kalibrierung"', g)     # alte Sprungziele leiten weiter

    def test_weiterleitungen_nach_aktionen(self):
        with Umgebung() as u:
            r = u.c.post('/system/passwort', data={'csrf': 'x', 'alt': 'falsch', 'neu': 'a', 'neu2': 'a'})
            self.assertEqual(r.headers['Location'], '/system/zugang')


if __name__ == '__main__':
    unittest.main()
