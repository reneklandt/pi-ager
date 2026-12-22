# -*- coding: utf-8 -*-
"""Schrank-Kalibrierung: nicht erreichbare Temperaturen werden erkannt und ausgelassen"""
import math
import os
import tempfile
import unittest
from unittest import mock

PT = {'kompressor_pause': 300, 'kompressor_mindestlauf': 120}


class StillstandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {'PIAGER_VAR': self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        from piager.core import schrankkalibrierung as sk
        self.sk = sk

    def lauf(self, stufen, t, ta, heiz_max, kuehl_min, tau_h=1.0, stunden=30, tuer=lambda z: False):
        """einfacher Schrank: laeuft mit Zeitkonstante tau auf Heiz-/Kuehlgrenze bzw. Aussentemperatur zu"""
        k = self.sk.SchrankKalibrierung()
        k.starten(0, {'stufen': stufen, 'zyklen': 2, 'hysterese': 1.6, 'hoechstdauer': 240, 'heiztest': False,
                      'befeuchter': False}, t)
        z, verlauf = 0, []
        while k.aktiv and z < stunden * 3600:
            an_k, an_h, _ = k.schritt(z, t, 80.0, ta, PT, 95, tuer(z))
            self.assertFalse(an_k and an_h)
            grenze = kuehl_min if an_k else heiz_max if an_h else ta
            t += (grenze - t) * (1 - math.exp(-20 / (tau_h * 3600)))
            verlauf.append((z, t, k.idx))
            z += 20
        self.assertFalse(k.aktiv, 'nicht fertig geworden')
        return k, verlauf

    def test_heizung_zu_schwach_wie_am_echten_schrank(self):
        k, _ = self.lauf('22, 18, 14, 10, 6', 4.7, 6.5, heiz_max=15.0, kuehl_min=-5)
        erg = {s['soll']: s for s in k.ergebnis['stufen']}
        self.assertEqual([s['soll'] for s in k.ergebnis['stufen']], [22, 18, 14, 10, 6])
        self.assertEqual([erg[z]['status'] for z in (22, 18, 14)], ['nicht erreichbar'] * 3)
        self.assertGreaterEqual(erg[22]['dauer_min'], 45)
        self.assertLess(erg[22]['dauer_min'], 200)                       # nicht bis zur Hoechstdauer
        self.assertEqual((erg[18]['dauer_min'], erg[18]['nach_aus']), (0, []))
        self.assertEqual((erg[10]['status'], erg[10]['geraet']), ('fertig', 'heizen'))
        self.assertTrue(erg[10]['nach_aus'])
        self.assertEqual(len(k.hinweise), 1)
        self.assertIn('22 °C nicht erreichbar: Heizung kommt nicht über 14,', k.hinweise[0])
        self.assertIn('auch 18, 14 °C ausgelassen', k.hinweise[0])
        temp, _ = k.startwerte(1.6, 5)                                   # nur aus gemessenen Stufen
        self.assertTrue(temp)
        self.assertIn('nicht erreichbar', self.sk.bericht_text(k.ergebnis, 'x'))
        self.assertEqual(len({z.count(';') for z in self.sk.bericht_csv(k.ergebnis).splitlines()}), 1)

    def test_kompressor_zu_schwach(self):
        k, _ = self.lauf('10, 4, 2', 20, 25, heiz_max=40, kuehl_min=5.0)
        self.assertEqual([s['status'] for s in k.ergebnis['stufen']], ['fertig', 'nicht erreichbar', 'nicht erreichbar'])
        self.assertIn('Kompressor kommt nicht unter 5,', k.hinweise[0])

    def test_langsam_aber_erreichbar_wird_abgewartet(self):
        k, _ = self.lauf('14', 5, 6.5, heiz_max=17.0, kuehl_min=-5, tau_h=1.2)
        self.assertEqual(k.ergebnis['stufen'][0]['status'], 'fertig')
        self.assertEqual(k.hinweise, [])

    def test_offene_tuer_zaehlt_nicht_als_stillstand(self):
        k, v = self.lauf('22, 10', 5, 6.5, heiz_max=15.0, kuehl_min=-5, tuer=lambda z: z < 3 * 3600)
        self.assertGreater(k.ergebnis['stufen'][0]['dauer_min'], 180)

    def test_neustart_danach(self):
        k = self.sk.SchrankKalibrierung()
        k.starten(0, {'stufen': '22, 18, 10', 'zyklen': 2, 'hysterese': 1.6, 'hoechstdauer': 240, 'heiztest': False,
                      'befeuchter': False}, 12.0)
        for z in range(0, 4000, 20):
            k.schritt(z, 12.0, 80.0, 6.5, PT, 95)
        self.assertEqual(k.idx, 2)
        neu = self.sk.SchrankKalibrierung()
        self.assertTrue(neu.aktiv and neu.pausiert)
        self.assertEqual((neu.idx, len(neu.stufen_erg)), (2, 2))
        neu.fortsetzen(4100, 12.0)
        self.assertEqual(neu.info(4100)['ziel'], 10)


if __name__ == '__main__':
    unittest.main()
