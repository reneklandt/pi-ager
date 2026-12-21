# -*- coding: utf-8 -*-
"""System → Protokoll → Relais: Schaltvorgaenge wie die logfile.txt des Original-Pi-Agers"""
import os
import tempfile
import time
import unittest

from piager.core import verlauf


def _werte(t, rh=80.0):
    return {'t': t, 'rh': rh, 't_aussen': 5.0, 'rh_aussen': 70.0, 'soll_t': 3.0, 'soll_rh': 80.0}


class SchaltprotokollTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.v = verlauf.Verlauf(os.path.join(self.tmp.name, 'v.sqlite3'))
        # 100: alles aus, 105: gleich, 110: Kuehlen ein, 115: gleich, 120: Kuehlen aus + Umluft ein
        for zeit, relais in ((100, {}), (105, {}), (110, {'kuehlen': True}), (115, {'kuehlen': True}),
                             (120, {'umluft': True})):
            self.v.speichern(zeit, _werte(3.0 + zeit / 100), relais)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nur_wechsel_mit_geaenderten_relais(self):
        e, gekuerzt = self.v.schaltprotokoll()
        self.assertFalse(gekuerzt)
        self.assertEqual([x['zeit'] for x in e], [100, 110, 120])
        self.assertEqual(e[0]['geaendert'], [])                       # Anfang ohne Vorgaenger
        self.assertEqual(e[1]['geaendert'], ['kuehlen'])
        self.assertEqual(sorted(e[2]['geaendert']), ['kuehlen', 'umluft'])
        self.assertTrue(e[2]['relais']['umluft'])
        self.assertFalse(e[2]['relais']['kuehlen'])
        self.assertAlmostEqual(e[1]['t'], 4.1)

    def test_zeitraum_beruecksichtigt_stand_davor(self):
        e, _ = self.v.schaltprotokoll(112, None)                  # 115 ist kein Wechsel gegenueber 110
        self.assertEqual([x['zeit'] for x in e], [120])
        e, _ = self.v.schaltprotokoll(108, 118)
        self.assertEqual([(x['zeit'], x['geaendert']) for x in e], [(110, ['kuehlen'])])

    def test_hoechstens_neueste(self):
        e, gekuerzt = self.v.schaltprotokoll(hoechstens=2)
        self.assertTrue(gekuerzt)
        self.assertEqual([x['zeit'] for x in e], [110, 120])

    def test_text_wie_original(self):
        try:
            from piager.web.app import schaltprotokoll_text
        except ImportError:
            self.skipTest('flask fehlt')
        e, _ = self.v.schaltprotokoll()
        text = schaltprotokoll_text(e)
        self.assertEqual(text.count('****************'), 3)
        self.assertIn('Relaiszustände:', text)
        self.assertIn('Taupunkt', text)
        block = text.split('****************')[2]
        self.assertRegex(block, r'Kühlung\s+ein  \*')
        self.assertRegex(block, r'Heizung\s+aus\n')
        self.assertIn('Keine Schaltvorgänge', schaltprotokoll_text([]))

    def test_taupunkt(self):
        try:
            from piager.web.app import abs_feuchte, taupunkt
        except ImportError:
            self.skipTest('flask fehlt')
        self.assertAlmostEqual(taupunkt(20.0, 50.0), 9.3, places=1)
        self.assertAlmostEqual(abs_feuchte(20.0, 50.0), 8.6, places=1)
        self.assertIsNone(taupunkt(None, 50))


class RelaisSeiteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN', 'PIAGER_HARDWARE')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        try:
            from piager.web import app as webapp, auth
        except ImportError:
            self.skipTest('flask fehlt')
        auth.passwort_setzen('testpasswort123')
        self.c = webapp.erzeugen().test_client()
        with self.c.session_transaction() as s:
            s.update(an=True, v=auth.sitzungs_version(), csrf='x')
        jetzt = int(time.time())
        v = verlauf.Verlauf()
        v.speichern(jetzt - 600, _werte(3.0), {})
        v.speichern(jetzt - 300, _werte(4.0), {'kuehlen': True, 'umluft': True})

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_tabelle_mit_roten_aenderungen(self):
        html = self.c.get('/system/protokoll?quelle=relais&spanne=24h').get_data(as_text=True)
        self.assertIn('relais-protokoll', html)
        self.assertEqual(html.count('relais an geaendert'), 2)
        self.assertIn('Relais (Schaltvorgänge)', html)

    def test_download_im_textformat(self):
        r = self.c.get('/system/protokoll?quelle=relais&spanne=24h&laden=1')
        text = r.get_data(as_text=True)
        r.close()
        self.assertIn('pi-ager-relais-', r.headers['Content-Disposition'])
        self.assertIn('Relaiszustände:', text)
        self.assertRegex(text, r'Umluft\s+ein  \*')

    def test_englisch_ohne_deutsche_reste(self):
        from piager.tests.sprache_hilfe import texte_aus_html, wirkt_deutsch
        self.c.set_cookie('sprache', 'en')
        html = self.c.get('/system/protokoll?quelle=relais&spanne=24h').get_data(as_text=True)
        self.assertIn('Relays (switching events)', html)
        self.assertEqual([t for t in texte_aus_html(html) if wirkt_deutsch(t)], [])


if __name__ == '__main__':
    unittest.main()
