# -*- coding: utf-8 -*-
"""python3 -m unittest discover -s piager/tests -t ."""
import os
import tempfile
import unittest

from piager.control.feuchte import schwellen
from piager.settings import schema, store
from piager.sim.vergleich import simulieren


class EinstellungenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ['PIAGER_ETC'] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_standard_ohne_datei(self):
        e = store.laden()
        self.assertEqual(e['betrieb']['modus'], 4)
        self.assertEqual(e['version'], schema.SCHEMA_VERSION)

    def test_aendern_und_pruefen(self):
        store.aendern({'betrieb': {'soll_temperatur': '13,5'}})
        self.assertEqual(store.laden()['betrieb']['soll_temperatur'], 13.5)
        with self.assertRaises(store.Fehler) as f:
            store.aendern({'betrieb': {'soll_temperatur': 99}})
        self.assertIn('betrieb.soll_temperatur', f.exception.felder)
        with self.assertRaises(store.Fehler):
            store.aendern({'temperatur': {'hysterese_primaer': 5, 'hysterese_sekundaer': 2}})

    def test_unbekannte_schluessel_bleiben(self):
        store.speichern({'zukunft': {'x': 1}})
        self.assertEqual(store.laden()['zukunft'], {'x': 1})

    def test_reifetabelle(self):
        store.tabelle_speichern('Salami 1', {'schritte': [{'modus': 4, 'soll_temperatur': 20, 'soll_feuchte': 90,
                                                           'stunden': 48}, {'soll_temperatur': 18, 'stunden': 24}]})
        self.assertEqual(store.tabellen(), ['Salami 1'])
        with self.assertRaises(store.Fehler):
            store.tabelle_speichern('../boese', {'schritte': [{'stunden': 1}]})
        with self.assertRaises(store.Fehler):
            store.tabelle_speichern('x', {'schritte': [{'soll_feuchte': 120, 'stunden': 1}]})


class FeuchteSchwellenTest(unittest.TestCase):
    def test_totzone_modus4(self):
        s = schwellen(80, 10, 10, 95, 4)
        self.assertLess(s['bef_aus'], s['ent_ein'])
        self.assertGreater(s['ent_aus'], s['bef_ein'])

    def test_saettigung_mindestbreite(self):
        s = schwellen(92, 4, 4, 90, 1)
        self.assertLessEqual(s['bef_aus'], 89)
        self.assertGreaterEqual(s['bef_aus'] - s['bef_ein'], 2)


class RegelungTest(unittest.TestCase):
    """neue Regelung muss in typischen Lagen ruhiger und genauer sein als die alte"""
    LAGEN = [(20, 12, 80), (3, 16, 85), (25, 3, 80)]     # (25, 3, 80): Sommer, Fleisch bei 3 °C

    def test_besser_als_alt(self):
        for aussen, soll, rh in self.LAGEN:
            with self.subTest(aussen=aussen):
                alt = simulieren(False, 36, aussen, soll, rh, 4)
                neu = simulieren(True, 36, aussen, soll, rh, 4)
                self.assertGreaterEqual(neu['Temperatur im Band %'], alt['Temperatur im Band %'])
                self.assertLessEqual(neu['Wechsel Kühlen<->Heizen'], max(2, alt['Wechsel Kühlen<->Heizen']))
                self.assertLess(neu['Wechsel Be-<->Entfeuchten'], alt['Wechsel Be-<->Entfeuchten'] / 3 + 1)
                self.assertGreaterEqual(neu['Feuchte im Band %'], alt['Feuchte im Band %'])
                # weniger Starts - ausser der alte Regler lief dauernd (vereist), dann zaehlt die Laufzeit
                self.assertTrue(neu['Kompressorstarts/h'] <= alt['Kompressorstarts/h'] + 0.01
                                or neu['Laufzeit Kompressor h'] < 0.8 * alt['Laufzeit Kompressor h'])


if __name__ == '__main__':
    unittest.main()
