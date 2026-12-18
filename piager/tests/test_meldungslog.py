# -*- coding: utf-8 -*-
import os
import tempfile
import time
import unittest

from piager.core import meldungslog


class MeldungslogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = os.environ.get('PIAGER_VAR')
        os.environ['PIAGER_VAR'] = self.tmp.name

    def tearDown(self):
        if self.alt is None:
            os.environ.pop('PIAGER_VAR', None)
        else:
            os.environ['PIAGER_VAR'] = self.alt
        self.tmp.cleanup()

    def test_anhaengen_und_zeitraum(self):
        for t in (100, 200, 300):
            meldungslog.anhaengen({'zeit': t, 'art': 'tuer', 'text': f'x{t}', 'aktiv': True})
        with open(meldungslog.pfad(), 'a') as f:
            f.write('kaputt\n')
        self.assertEqual([e['zeit'] for e in meldungslog.lesen()], [100, 200, 300])
        self.assertEqual([e['zeit'] for e in meldungslog.lesen(150, 250)], [200])
        self.assertEqual([e['zeit'] for e in meldungslog.letzte(2)], [200, 300])

    def test_kuerzen(self):
        alt = meldungslog.GROESSE_MAX, meldungslog.BEHALTEN
        meldungslog.GROESSE_MAX, meldungslog.BEHALTEN = 2000, 10
        try:
            for t in range(100):
                meldungslog.anhaengen({'zeit': t, 'art': 'tuer', 'text': 'Tür offen', 'aktiv': True})
            alle = meldungslog.lesen()
            self.assertLessEqual(len(alle), 40)
            self.assertEqual(alle[-1]['zeit'], 99)
        finally:
            meldungslog.GROESSE_MAX, meldungslog.BEHALTEN = alt


class ZeitraumTest(unittest.TestCase):
    def test_spannen(self):
        try:
            from piager.web.app import protokoll_zeitraum
        except ImportError:
            self.skipTest('flask fehlt')
        jetzt = 1_800_000_000
        von, bis, spanne, _, _ = protokoll_zeitraum({'spanne': '7t'}, jetzt)
        self.assertEqual((von, bis, spanne), (jetzt - 7 * 86400, None, '7t'))
        self.assertEqual(protokoll_zeitraum({'spanne': 'alles'}, jetzt)[:2], (None, None))
        self.assertEqual(protokoll_zeitraum({'spanne': 'quatsch'}, jetzt)[2], '24h')
        von, bis, *_ = protokoll_zeitraum({'spanne': 'eigen', 'von': '2027-01-02T10:00', 'bis': '2027-01-02T11:00'}, jetzt)
        self.assertEqual(bis - von, 3600 + 59)
        self.assertEqual(von, time.mktime(time.strptime('2027-01-02 10:00', '%Y-%m-%d %H:%M')))
        with self.assertRaises(ValueError):
            protokoll_zeitraum({'spanne': 'eigen', 'von': '2027-01-02T12:00', 'bis': '2027-01-02T11:00'}, jetzt)
        with self.assertRaises(ValueError):
            protokoll_zeitraum({'spanne': 'eigen', 'von': 'gestern'}, jetzt)


if __name__ == '__main__':
    unittest.main()
