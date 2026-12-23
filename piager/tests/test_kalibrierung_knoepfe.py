# -*- coding: utf-8 -*-
"""Kalibrier-Knoepfe gesperrt, solange eine Messung laeuft; Gelerntes erst nach zwei Rueckfragen"""
import os
import re
import tempfile
import unittest


class KnoepfeSeiteTest(unittest.TestCase):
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

    def knopf(self, zustand, aktion):
        from piager.core import austausch
        austausch.zustand_schreiben(dict({'zeit': 0}, **zustand))
        seite = self.c.get('/einstellungen/kalibrierung').get_data(as_text=True)
        m = re.search(r'<button[^>]*data-aktion="%s"[^>]*>' % aktion, seite)
        self.assertIsNotNone(m, aktion)
        return m.group(0)

    def test_frei_wenn_nichts_laeuft(self):
        z = {'laeuft': True, 'kalibrierung': {'aktiv': False}, 'schrankkalibrierung': {'aktiv': False}}
        self.assertNotIn('disabled', self.knopf(z, 'kalibrierung_start'))
        self.assertNotIn('disabled', self.knopf(z, 'schrankkalibrierung_start'))
        self.assertIn('disabled', self.knopf(z, 'kalibrierung_abbruch'))
        self.assertIn('data-neu-laden', self.knopf(z, 'kalibrierung_start'))

    def test_gesperrt_waehrend_feuchtemessung(self):
        z = {'laeuft': True, 'kalibrierung': {'aktiv': True}, 'schrankkalibrierung': {'aktiv': False}}
        self.assertIn('disabled', self.knopf(z, 'kalibrierung_start'))
        self.assertIn('disabled', self.knopf(z, 'schrankkalibrierung_start'))
        self.assertNotIn('disabled', self.knopf(z, 'kalibrierung_abbruch'))

    def test_gesperrt_waehrend_schrankkalibrierung_und_ohne_regelung(self):
        z = {'laeuft': True, 'kalibrierung': {'aktiv': False},
             'schrankkalibrierung': {'aktiv': True, 'pausiert': False, 'seit_min': 30, 'phase': 'anfahren',
                                     'phase_name': 'Anfahren', 'stufe': 1, 'stufen': 2, 'ziel': 14.0,
                                     'temperaturen': [14.0, 10.0], 'fertige': [], 'protokoll': [],
                                     'protokoll_alle': 0, 'start': 0, 'ausloeser': 'Knopf',
                                     'hysterese': 1.6, 'ergebnis': None}}
        self.assertIn('disabled', self.knopf(z, 'kalibrierung_start'))
        z = {'laeuft': False, 'kalibrierung': {'aktiv': False}, 'schrankkalibrierung': {'aktiv': False}}
        self.assertIn('disabled', self.knopf(z, 'kalibrierung_start'))

    def test_regelung_starten_stoppen_gesperrt(self):
        # Wunsch 23.12.2026: läuft die Regelung, ist „Regelung starten“ ausgegraut, sonst „Regelung stoppen“
        from piager.core import austausch
        for laeuft, zu, frei in ((True, 'start', 'stop'), (False, 'stop', 'start')):
            austausch.zustand_schreiben({'zeit': 1, 'laeuft': laeuft})
            seite = self.c.get('/einstellungen/betrieb').get_data(as_text=True)
            k = {a: re.search(r'<button[^>]*data-aktion="%s"[^>]*>' % a, seite).group(0) for a in ('start', 'stop')}
            self.assertIn(' disabled', k[zu])
            self.assertNotIn(' disabled', k[frei])

    def test_gelerntes_zwei_rueckfragen(self):
        k = self.knopf({}, 'gelerntes_vergessen')
        self.assertIn('data-bestaetigen=', k)
        self.assertIn('data-bestaetigen2=', k)

    def test_javascript_sperrt_und_fragt_zweimal(self):
        js = open(os.path.join(os.path.dirname(__file__), '..', 'web', 'static', 'app.js'), encoding='utf-8').read()
        self.assertIn('bestaetigen2', js)
        self.assertIn('neuLaden', js)

    def test_letzte_feuchtemessung_mit_datum(self):
        z = {'laeuft': True, 'kalibrierung': {'aktiv': False, 'ergebnis': None, 'letzte': {
            'status': 'fertig', 'hoechst': 96.9, 'feuchte': 96.7, 'temperatur': 4.6, 'neu': 97, 'ende': 1797931375.0}}}
        self.knopf(z, 'kalibrierung_start')
        seite = self.c.get('/einstellungen/kalibrierung').get_data(as_text=True)
        teil = seite[seite.index('id="mf-letzte"'):][:900]
        for t in ('22.12.2026', '96,9 %', '96,7 % bei 4,6 °C', '97 %'):
            self.assertIn(t, teil)

    def test_waage_nullpunkt_mit_drei_nachkommastellen(self):
        # Wunsch 22.12.2026: Tara speichert 3 Nachkommastellen, der Browser liess wegen step=0.1 nur eine zu
        from piager.settings import schema, store
        store.aendern({'waagen': {'waage1_aktiv': True, 'waage1_nullpunkt': 81234.567, 'waage1_referenz': 215.123}})
        self.assertEqual(store.laden()['waagen']['waage1_nullpunkt'], 81234.567)
        seite = self.c.get('/einstellungen/waagen?alle=1').get_data(as_text=True)
        for n in ('waage1_nullpunkt', 'waage1_referenz'):
            m = re.search(r'<input[^>]*name="%s"[^>]*>' % n, seite)
            self.assertIsNotNone(m, n)
            self.assertIn('step="any"', m.group(0))
        self.assertTrue(schema)


class KnoepfeDienstTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        from piager.core import austausch, dienst, hardware
        self.austausch = austausch
        self.d = dienst.Dienst(hardware.SimHardware(manuell=True, start_zeit=1.8e9))

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop('PIAGER_HARDWARE', None)

    def lauf(self, n=1):
        for _ in range(n):
            self.d.hw.vorspulen(5)
            self.d.zyklus()
        return self.austausch.zustand_lesen()

    def test_keine_schrankkalibrierung_waehrend_feuchtemessung(self):
        self.austausch.befehl_senden('start')
        self.lauf(2)
        self.austausch.befehl_senden('kalibrierung_start')
        self.lauf()
        self.assertTrue(self.d.kalib.aktiv)
        self.austausch.befehl_senden('schrankkalibrierung_start')
        z = self.lauf()
        self.assertFalse(self.d.skal.aktiv)
        self.assertTrue(z['kalibrierung']['aktiv'])
        self.assertTrue(any('Messung der maximalen Feuchte läuft noch' in m['text'] for m in self.d.meldungen))

    def test_doppelter_start_ein_eintrag(self):
        self.austausch.befehl_senden('start')
        self.lauf(2)
        for _ in range(3):
            self.austausch.befehl_senden('kalibrierung_start')
            self.lauf()
        t = [m['text'] for m in self.d.meldungen if 'maximalen Feuchte gestartet' in m['text']]
        self.assertEqual(len(t), 1)


if __name__ == '__main__':
    unittest.main()


class FeuchtemessungOhneKompressorTest(KnoepfeDienstTest):
    """Messung der maximalen Feuchte: Kuehlen entfeuchtet und sperrt den Befeuchter, Heizen senkt die rF"""

    def test_kompressor_und_heizung_ruhen_bis_2_grad(self):
        from piager.settings import store
        b = store.laden()['betrieb']
        soll = b['soll_temperatur']
        mess = {'t': soll + 1.5}
        self.d.hw.messen_innen = lambda: (mess['t'], 60.0)
        self.austausch.befehl_senden('start')
        self.lauf(2)
        self.austausch.befehl_senden('kalibrierung_start')
        self.lauf()
        self.assertTrue(self.d.kalib.aktiv)
        an = []
        for _ in range(200):                                   # gut 16 min: ohne Sperre liefe der Kompressor
            self.lauf()
            an.append((self.d.relais['kuehlen'], self.d.relais['heizung']))
        self.assertFalse(any(k or h for k, h in an))
        self.assertTrue(any(self.d.relais['befeuchter'] for _ in [0]))
        mess['t'] = soll + 3.0                                 # Schutz der Ware: über 2 °C darf gekühlt werden
        for _ in range(200):
            self.lauf()
            if self.d.relais['kuehlen']:
                break
        self.assertTrue(self.d.relais['kuehlen'])
        self.assertTrue(self.d.kalib.aktiv)
