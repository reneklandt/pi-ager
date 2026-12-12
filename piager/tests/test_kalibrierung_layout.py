"""Schrank-Kalibrierung (Ablauf im Schrankmodell, Uebernahme, Rueckgaengig, Abbruch) und Layout-Auswahl"""
import json
import os
import tempfile
import unittest

from piager.core.schrankkalibrierung import stufen_lesen
from piager.tests.test_automatik import DienstBasis


class StufenTest(unittest.TestCase):
    def test_lesen(self):
        self.assertEqual(stufen_lesen('4; 12.5 °C, 16,4'), [16.0, 12.5, 4.0])
        from piager.settings import schema, store
        self.assertEqual(store.pruefe_wert(schema.feld('kalibrierung', 'stufen'), '8;16 , 12.5'), '16, 12.5, 8')
        for falsch in ('', '40', 'abc', ', '.join(str(i) for i in range(9))):
            with self.assertRaises(ValueError):
                stufen_lesen(falsch)


class KalibrierungTest(DienstBasis):
    def setUp(self):
        super().setUp()
        from piager.settings import store
        store.aendern({'sensoren': {'aussen': 'sht3x_45'},
                       'kalibrierung': {'stufen': '10', 'zyklen': 2, 'heiztest': True}})
        self.schritte(20)

    def laufen(self, h=12):
        n = 0
        while self.d.skal.aktiv and n < h * 720:
            self.schritte(1)
            n += 1

    def test_ablauf_und_uebernahme(self):
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.assertTrue(self.d.skal.aktiv)
        gleichzeitig = []
        n = 0
        while self.d.skal.aktiv and n < 12 * 720:
            self.schritte(1)
            r = self.d.relais
            if r['kuehlen'] and (r['befeuchter'] or r['heizung']):
                gleichzeitig.append(n)
            n += 1
        self.assertEqual(gleichzeitig, [], 'Kühlen nie zusammen mit Heizen oder Befeuchten')
        erg = self.d.skal.ergebnis
        self.assertEqual(erg['status'], 'fertig')
        s = erg['stufen'][0]
        self.assertEqual(s['geraet'], 'kuehlen')                      # außen 20 °C > 10 °C
        self.assertGreaterEqual(len(s['nach_aus']), 2)
        self.assertIsNotNone(s['anfahren_min'])
        self.assertIsNotNone(erg['heiztest']['nachlauf'])
        self.assertTrue(erg['uebernommen'])
        gel = self.d.temp.gelernt
        self.assertTrue(any('kuehlen_aus' in w for w in gel.values()))
        # dauerhaft gespeichert und in der Datei
        with open(os.path.join(os.environ['PIAGER_VAR'], 'kalibrierung.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['status'], 'fertig')
        # Rueckgaengig stellt das Gelernte von vorher wieder her (hier: leer)
        self.assertTrue(self.d.skal.rueckgaengig(self.d.temp, self.d.feuchte))
        self.assertEqual(self.d.temp.gelernt, {})
        self.assertTrue(any(m['art'] == 'kalibrierung' and 'abgeschlossen' in m['text'] for m in self.d.meldungen))

    def test_stopp_bricht_ab(self):
        from piager.core import austausch
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.schritte(10)
        austausch.befehl_senden('stop')
        self.schritte(2)
        self.assertFalse(self.d.skal.aktiv)
        self.assertEqual(self.d.skal.ergebnis['status'], 'abgebrochen')
        self.assertFalse(any(self.d.relais[g] for g in ('kuehlen', 'heizung', 'befeuchter')))

    def test_kein_autostart_in_tests_und_bei_uebernahme(self):
        self.assertFalse(self.d.skal.aktiv)                         # SimHardware(manuell=True)
        from piager.settings import migrate_sqlite
        import sqlite3
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE config (id INTEGER, key TEXT, value REAL, last_change INT)')
        neu, meldungen = migrate_sqlite.einstellungen_aus(db)
        db.close()
        self.assertFalse(neu['kalibrierung']['beim_ersten_start'])


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        try:
            from piager.web import app as webapp, auth
        except ImportError:
            self.skipTest('flask fehlt')
        auth.passwort_setzen('testpasswort123')
        self.c = webapp.erzeugen().test_client()
        with self.c.session_transaction() as s:
            s.update(an=True, v=auth.sitzungs_version(), csrf='x')

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_einstellung_und_geraet(self):
        from piager.settings import store
        self.assertIn('data-layout="auto"', self.c.get('/system').get_data(as_text=True))
        store.aendern({'system': {'layout': 'original'}})
        self.assertIn('data-layout="original"', self.c.get('/').get_data(as_text=True))
        self.c.set_cookie('layout', 'dunkel')
        self.assertIn('data-layout="dunkel"', self.c.get('/').get_data(as_text=True))
        self.c.set_cookie('layout', '"><script>')                    # unbekannt: Einstellung gilt
        self.assertIn('data-layout="original"', self.c.get('/').get_data(as_text=True))

    def test_systemseite_mit_ergebnis(self):
        from piager.core import austausch
        erg = {'status': 'fertig', 'start': 0, 'ende': 7200, 'hysterese': 1.6, 'uebernommen': True,
               'stufen': [{'soll': 12.0, 'geraet': 'kuehlen', 'anfahren_min': 20.0, 'anfahren_rate': 0.2,
                           'nach_aus': [0.3, 0.5], 'nach_ein': [0.1], 'lauf_min': [10], 'pause_min': [25],
                           'rate_an': [0.1], 'rate_aus': [0.05], 'rh_aenderung': [-1.5], 'hysterese_ist': 2.1,
                           'bef_nachlauf': 4.2, 'ta_mittel': 20.0, 'status': 'fertig'}],
               'heiztest': {'ziel': 15.0, 'dauer_min': 10.0, 'rate': 0.3, 'nachlauf': 0.5, 'status': 'fertig'},
               'startwerte': {'temperatur': {'10': {'kuehlen_aus': 0.4}}, 'feuchte': {'bef_aus@10': 2.4}}}
        austausch.zustand_schreiben({'zeit': 0, 'schrankkalibrierung': {'aktiv': False, 'ergebnis': erg}})
        seite = self.c.get('/system').get_data(as_text=True)
        self.assertIn('Schrank kalibrieren', seite)
        self.assertIn('0,40 °C', seite)                               # Mittel Nachlauf nach Aus
        self.assertIn('−1,5 %', seite)
        self.assertIn('Übernahme rückgängig', seite)
