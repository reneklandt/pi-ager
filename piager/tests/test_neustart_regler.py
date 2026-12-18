# -*- coding: utf-8 -*-
"""Neustart des Regeldienstes mitten im Kuehlen (echter Pi-Ager 18.12.2026):
Kompressor nicht sofort wieder an, Zyklus fortsetzen, Lernmessung nicht verlieren."""
import json
import unittest

from piager.control.temperatur import KUEHLEN, TemperaturRegler
from piager.settings import schema


def param(**k):
    p = dict(schema.standardwerte()['temperatur'])
    p.update(k)
    return p


SOLL, AUSSEN, MODUS = 3.0, 6.0, 0


class NeustartTest(unittest.TestCase):
    def test_pause_und_fortsetzen_nach_neustart(self):
        p = param(kompressor_pause=300, kompressor_mindestlauf=0)
        a = TemperaturRegler()
        s = a.schwellen(SOLL, AUSSEN, p, MODUS)
        self.assertEqual(a.schritt(1000, s['kuehlen_ein'] + 0.1, AUSSEN, SOLL, p, MODUS), (True, False))
        mitte = (s['kuehlen_ein'] + s['kuehlen_aus']) / 2
        a.schritt(1100, mitte, AUSSEN, SOLL, p, MODUS)
        d = json.loads(json.dumps(a.laufend()))               # wie in gelernt.json
        b = TemperaturRegler()
        b.fortsetzen(d, 1105, 1100)                            # Dienst nach 5 s wieder da
        self.assertEqual(b.schritt(1105, mitte, AUSSEN, SOLL, p, MODUS), (False, False))   # Pause
        self.assertEqual(b.schritt(1300, mitte, AUSSEN, SOLL, p, MODUS), (False, False))
        self.assertEqual(b.schritt(1401, mitte, AUSSEN, SOLL, p, MODUS), (True, False))    # fortgesetzt
        self.assertFalse([x for x in b._beob if x.art == 'ein'])                           # nicht gelernt
        self.assertEqual(b.schritt(1500, s['kuehlen_aus'] - 0.01, AUSSEN, SOLL, p, MODUS), (False, False))

    def test_ohne_lauf_kein_fortsetzen_und_keine_pause(self):
        p = param(kompressor_pause=300)
        a = TemperaturRegler()
        s = a.schwellen(SOLL, AUSSEN, p, MODUS)
        a.schritt(1000, SOLL, AUSSEN, SOLL, p, MODUS)
        b = TemperaturRegler()
        b.fortsetzen(a.laufend(), 1005, 1000)
        self.assertEqual(b.schritt(1005, SOLL, AUSSEN, SOLL, p, MODUS), (False, False))
        self.assertEqual(b.schritt(1010, s['kuehlen_ein'] + 0.1, AUSSEN, SOLL, p, MODUS), (True, False))

    def test_lernmessung_ueberlebt_neustart(self):
        p = param(kompressor_pause=30, kompressor_mindestlauf=0, lern_intervall=30)
        a = TemperaturRegler()
        s = a.schwellen(SOLL, AUSSEN, p, MODUS)
        a.schritt(0, s['kuehlen_ein'] + 0.1, AUSSEN, SOLL, p, MODUS)
        a.schritt(300, s['kuehlen_aus'] - 0.01, AUSSEN, SOLL, p, MODUS)                 # aus
        self.assertTrue([x for x in a._beob if x.art == 'aus'])
        a.schritt(400, 1.5, AUSSEN, SOLL, p, MODUS)                                       # Nachlauf
        b = TemperaturRegler()
        b.fortsetzen(json.loads(json.dumps(a.laufend())), 420, 410)
        for i, t in enumerate((1.0, 0.8, 1.0, 1.3)):                                     # Tiefpunkt 0,8, Umkehr
            b.schritt(430 + i * 60, t, AUSSEN, SOLL, p, MODUS)
        b.schritt(2000, 1.6, AUSSEN, SOLL, p, MODUS)                                     # nach dem Intervall
        st = b.stufe(AUSSEN, SOLL)
        self.assertGreater(b.gelernt[st]['kuehlen_aus'], 0)                              # Ausschalten frueher

    def test_alter_zustand_wird_ignoriert(self):
        a = TemperaturRegler()
        a.kuehlen = True
        b = TemperaturRegler()
        b.fortsetzen(a.laufend(), 100000, 1000)
        self.assertEqual(b._fortsetzen, {})
        self.assertLess(b._aus_seit[KUEHLEN], 0)


class DienstSpeichertLaufendTest(unittest.TestCase):
    def test_gelernt_json_enthaelt_laufend(self):
        from piager.tests.test_automatik import DienstBasis

        class T(DienstBasis):
            def runTest(self):
                pass
        t = T()
        t.setUp()
        try:
            t.d.temp.kuehlen = True
            t.d.gelerntes_sichern()
            from piager.core import dienst
            neu = dienst.Dienst(t.hw)
            self.assertTrue(neu.temp._fortsetzen.get(KUEHLEN))
            self.assertGreaterEqual(neu.temp._aus_seit[KUEHLEN], t.hw.jetzt() - 1)
        finally:
            t.tearDown()


if __name__ == '__main__':
    unittest.main()
