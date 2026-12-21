# -*- coding: utf-8 -*-
"""Datenbank-Ansicht unter System (wie phpLiteAdmin im Original): Messwerte lesen, aendern, loeschen,
Einstellungen einzeln aendern, SQL nur lesend"""
import os
import stat
import time
import unittest

try:
    import flask  # noqa: F401
except ImportError:
    flask = None


@unittest.skipIf(flask is None, 'flask fehlt')
class Datenbank(unittest.TestCase):
    def setUp(self):
        from piager.tests import sprache_hilfe as h
        self.u = h.Umgebung().__enter__()
        self.c = self.u.c
        from piager.core import verlauf
        self.v = verlauf.Verlauf()
        self.j = int(time.time()) // 60 * 60
        for i in range(120):
            self.v.speichern(self.j - i * 60, {'t': 3.0, 'rh': 80.0, 'soll_t': 3, 'soll_rh': 80},
                             {'kuehlen': i % 2 == 0})

    def tearDown(self):
        self.u.__exit__()

    def post(self, adr, **daten):
        daten['csrf'] = 'x'
        return self.c.post(adr, data=daten)

    def test_ansicht_und_blaettern(self):
        r = self.c.get('/system/datenbank')
        self.assertEqual(r.status_code, 200)
        s = r.get_data(as_text=True)
        self.assertIn('Seite 1 von 3 · 120 Zeilen', s)
        self.assertIn('id="einstellungen-db"', s)
        self.assertIn('betrieb.json', s)
        s = self.c.get('/system/datenbank?seite=3').get_data(as_text=True)
        self.assertIn('Seite 3 von 3', s)
        self.assertIn('Datenbank', self.c.get('/system').get_data(as_text=True))

    def test_zeitraum_auch_ohne_uhrzeit(self):
        tag = time.strftime('%Y-%m-%d', time.localtime(self.j))
        s = self.c.get(f'/system/datenbank?von={tag}&bis={tag}').get_data(as_text=True)
        self.assertNotIn('nicht lesbar', s)
        s = self.c.get('/system/datenbank?von=quatsch').get_data(as_text=True)
        self.assertIn('Zeitangabe „quatsch“ nicht lesbar.', s)

    def test_zeile_aendern_mit_relais(self):
        s = self.c.get(f'/system/datenbank?bearbeiten={self.j}').get_data(as_text=True)
        self.assertIn('id="bearbeiten"', s)
        r = self.post(f'/system/datenbank/messwerte/{self.j}', t='4,5', rh='', soll_t='3',
                      relais_heizung='on', relais_licht='on')
        self.assertEqual(r.status_code, 302)
        z = self.v.zeile(self.j)
        self.assertEqual(z['t'], 4.5)
        self.assertIsNone(z['rh'])
        self.assertEqual(z['relais'], 2 | 64)
        self.assertTrue(os.path.exists(self.v.pfad + '.vor-bearbeitung'))

    def test_zeile_ungueltig_und_fehlend(self):
        self.post(f'/system/datenbank/messwerte/{self.j}', t='abc')
        self.assertEqual(self.v.zeile(self.j)['t'], 3.0)
        self.post('/system/datenbank/messwerte/12345', t='1')
        self.assertIsNone(self.v.zeile(12345))

    def test_loeschen(self):
        self.post('/system/datenbank/messwerte/loeschen', zeit=str(self.j))
        self.assertIsNone(self.v.zeile(self.j))
        self.assertEqual(self.v.info()['zeilen'], 119)
        von = time.strftime('%Y-%m-%dT%H:%M', time.localtime(self.j - 9 * 60))
        bis = time.strftime('%Y-%m-%dT%H:%M', time.localtime(self.j - 60))
        self.post('/system/datenbank/messwerte/loeschen', von=von, bis=bis)
        self.assertEqual(self.v.info()['zeilen'], 110)
        self.post('/system/datenbank/messwerte/loeschen', von=von)        # ohne Bis: nichts
        self.assertEqual(self.v.info()['zeilen'], 110)

    def test_sql_nur_lesend(self):
        s = self.post('/system/datenbank/sql', sql='SELECT count(*) AS n FROM messwerte').get_data(as_text=True)
        self.assertIn('<th>n</th>', s)
        self.assertIn('120', s)
        for abfrage in ('DELETE FROM messwerte', 'UPDATE messwerte SET t = 0', 'DROP TABLE messwerte',
                        'SELECT 1; DELETE FROM messwerte'):
            self.post('/system/datenbank/sql', sql=abfrage)
        self.assertEqual(self.v.info()['zeilen'], 120)
        self.assertEqual(self.v.zeile(self.j)['t'], 3.0)
        s = self.post('/system/datenbank/sql', sql='SELEC x').get_data(as_text=True)
        self.assertIn('syntax error', s)

    def test_sql_begrenzt(self):
        from piager.web import datenbank
        sp, zeilen, gekuerzt = datenbank.sql_lesen(self.v.pfad, 'WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL '
                                                                 'SELECT x + 1 FROM n LIMIT 2000) SELECT x FROM n')
        self.assertEqual(len(zeilen), datenbank.SQL_ZEILEN_MAX)
        self.assertTrue(gekuerzt)

    def test_einstellung_aendern(self):
        from piager.settings import store
        self.post('/system/datenbank/einstellung', gruppe='betrieb', feld='soll_temperatur', wert='4,5')
        self.assertEqual(store.laden()['betrieb']['soll_temperatur'], 4.5)
        self.post('/system/datenbank/einstellung', gruppe='betrieb', feld='soll_temperatur', wert='999')
        self.assertEqual(store.laden()['betrieb']['soll_temperatur'], 4.5)
        self.assertIn('Nicht gespeichert', self.c.get('/system/datenbank').get_data(as_text=True))
        r = self.post('/system/datenbank/einstellung', gruppe='betrieb', feld='gibtsnicht', wert='1')
        self.assertEqual(r.status_code, 404)

    def test_geheimnis_bleibt_bei_leerem_feld(self):
        from piager.settings import store
        store.aendern({'anbindung': {'mqtt_passwort': 'geheim123'}})
        s = self.c.get('/system/datenbank').get_data(as_text=True)
        self.assertNotIn('geheim123', s)
        self.post('/system/datenbank/einstellung', gruppe='anbindung', feld='mqtt_passwort', wert='')
        self.assertEqual(store.laden()['anbindung']['mqtt_passwort'], 'geheim123')
        self.post('/system/datenbank/einstellung', gruppe='anbindung', feld='mqtt_passwort', wert='', loeschen='on')
        self.assertFalse(store.laden()['anbindung']['mqtt_passwort'])

    def test_gruppe_darf_schreiben(self):
        from piager.core import verlauf
        os.chmod(self.v.pfad, 0o644)
        verlauf.Verlauf()
        self.assertTrue(stat.S_IMODE(os.stat(self.v.pfad).st_mode) & 0o020)

    def test_ohne_anmeldung_gesperrt(self):
        with self.c.session_transaction() as s:
            s.clear()
        self.assertEqual(self.c.get('/system/datenbank').status_code, 302)
        r = self.c.post('/system/datenbank/sql', data={'sql': 'SELECT 1'})
        self.assertIn(r.status_code, (302, 400, 401, 403))


if __name__ == '__main__':
    unittest.main()
