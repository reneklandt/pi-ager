import unittest

from piager.core.kompressor_statistik import statistik


class StatistikTest(unittest.TestCase):
    def test_zyklen_und_anteil(self):
        # 0: aus; 1000-1600 an; 4000-4900 an (Umluft-Bit 32 dazwischen ohne Belang); jetzt 7600
        s = [(0, 32), (1000, 33), (1600, 32), (2000, 0), (4000, 1), (4900, 0)]
        e = statistik(s, 7600, fenster=7600)
        self.assertEqual(e['zyklen'], 2)
        self.assertEqual(e['anteil'], round(100 * 1500 / 7600))
        self.assertEqual(e['letzter_lauf'], 15)
        self.assertEqual(e['letzte_pause'], 40)
        self.assertEqual(e['mittlerer_lauf'], 12)
        self.assertIsNone(e['laeuft_seit'])

    def test_laeuft_am_fensterbeginn_und_jetzt(self):
        s = [(0, 1), (600, 0), (3000, 1)]
        e = statistik(s, 3600, fenster=3600)
        self.assertEqual(e['zyklen'], 1)
        self.assertIsNone(e['letzter_lauf'])           # Lauf ab Fensterbeginn ist unvollstaendig
        self.assertEqual(e['laeuft_seit'], 10)
        self.assertEqual(e['anteil'], round(100 * 1200 / 3600))

    def test_zu_kurz(self):
        self.assertIsNone(statistik([(0, 1)], 300))
        self.assertIsNone(statistik([], 300))


if __name__ == '__main__':
    unittest.main()


class LernschrittTest(unittest.TestCase):
    def test_grosser_fehler_schneller(self):
        from piager.control.temperatur import TemperaturRegler
        r = TemperaturRegler()
        r._fehler = {('5', 'kuehlen_aus'): [1.31], ('5', 'kuehlen_ein'): [0.3]}
        r._anpassen(1.4)
        self.assertEqual(r.gelernt['5']['kuehlen_aus'], 0.3)       # 0,5 x 1,31 -> auf 0,3 begrenzt
        self.assertEqual(r.gelernt['5']['kuehlen_ein'], 0.1)       # kleiner Fehler: weiter 0,1
        for _ in range(5):
            r._fehler = {('5', 'kuehlen_aus'): [1.3]}
            r._anpassen(1.4)
        self.assertEqual(r.gelernt['5']['kuehlen_aus'], 1.12)      # Grenze 0,8 x Hysterese
