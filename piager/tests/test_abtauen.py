# -*- coding: utf-8 -*-
import unittest

from piager.control.abtauen import Abtauen
from piager.settings.schema import standardwerte


def p(**k):
    d = dict(standardwerte()['abtauen'])
    d.update(k)
    return d


def kuehlzyklen(a, n, lauf_rate, pause_rate=0.05, start=0.0, stoerung=False):
    """n Zyklen: Pause 15 min (Erwaermung), Lauf bis 1,6 K abgekuehlt"""
    jetzt, t = start, 3.0
    for _ in range(n):
        for _ in range(180):                  # Pause 15 min
            a.beobachten(jetzt, t, False, False)
            jetzt += 5
            t += pause_rate * 5 / 60
        lauf = 0
        while t > 2.2 - 0.0 and lauf < 4 * 3600:
            a.beobachten(jetzt, t, True, stoerung)
            jetzt += 5
            lauf += 5
            t -= lauf_rate * 5 / 60
    a.beobachten(jetzt, t, False, False)
    return jetzt


class AbtauenTest(unittest.TestCase):
    def test_sauber_kein_abtauen(self):
        a = Abtauen()
        jetzt = kuehlzyklen(a, 12, 0.2)
        self.assertAlmostEqual(a.leistung_prozent(), 100, delta=5)
        self.assertEqual(a.schritt(jetzt, 3.0, 3.0, p(), True)[0], False)

    def test_leistungsabfall_loest_aus(self):
        a = Abtauen()
        jetzt = kuehlzyklen(a, 9, 0.2)                    # Bezug: Vorgaenge 3..8
        jetzt = kuehlzyklen(a, 4, 0.1, start=jetzt)       # Eis: halbe Leistung
        self.assertLess(a.leistung_prozent(), 70)
        aktiv, sperre, heizen, umluft = a.schritt(jetzt, 3.0, 3.0, p(), True)
        self.assertTrue(aktiv and sperre and heizen and umluft)
        self.assertIn('Kühlleistung', a.grund)

    def test_stoerungen_zaehlen_nicht(self):
        a = Abtauen()
        jetzt = kuehlzyklen(a, 5, 0.2)
        jetzt = kuehlzyklen(a, 4, 0.1, start=jetzt, stoerung=True)   # z. B. Tuer offen
        self.assertEqual(len(a.vorgaenge), 5)
        self.assertFalse(a.schritt(jetzt, 3.0, 3.0, p(), True)[0])

    def test_sommer_waermelast_ist_kein_eis(self):
        """hoehere Aussentemperatur: Pause erwaermt schneller, Lauf kuehlt langsamer - Summe bleibt"""
        a = Abtauen()
        jetzt = kuehlzyklen(a, 9, 0.2, pause_rate=0.05)
        jetzt = kuehlzyklen(a, 4, 0.15, pause_rate=0.10, start=jetzt)
        self.assertGreater(a.leistung_prozent(), 90)

    def test_halten_und_abtropfen(self):
        a = Abtauen()
        q = p(zyklus=True, zyklus_stunden=1, halten=10, abtropfen=3, automatisch=False)
        a.schritt(0, 3.0, 3.0, q, True)
        self.assertTrue(a.schritt(3600, 3.0, 3.0, q, True)[0])
        self.assertTrue(a.schritt(3700, 7.1, 3.0, q, True)[0])            # Ziel erreicht, halten
        self.assertFalse(a.schritt(3710, 7.1, 3.0, q, True)[2])           # Heizung aus ueber Ziel
        aktiv, sperre, heizen, _ = a.schritt(3700 + 601, 7.0, 3.0, q, True)
        self.assertEqual((aktiv, sperre, heizen), (True, True, False))    # Abtropfen
        self.assertFalse(a.schritt(3700 + 601 + 181, 7.0, 3.0, q, True)[0])

    def test_original_ohne_halten_und_grenze(self):
        a = Abtauen()
        q = p(zyklus=True, zyklus_stunden=1, halten=0, abtropfen=0, automatisch=False)
        a.schritt(0, 3.0, 3.0, q, True)
        self.assertTrue(a.schritt(3600, 3.0, 3.0, q, True)[0])
        self.assertFalse(a.schritt(3700, 7.0, 3.0, q, True)[0])           # sofort fertig wie im Original
        b = Abtauen()
        b.schritt(0, 10.0, 10.0, q, True)
        self.assertFalse(b.schritt(7200, 10.0, 10.0, q, True)[0])         # Soll ueber Grenze 8 °C


if __name__ == '__main__':
    unittest.main()
