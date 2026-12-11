# -*- coding: utf-8 -*-
import os
import tempfile
import unittest


class DienstTest(unittest.TestCase):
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

    def test_aus_bis_start(self):
        z = self.lauf()
        self.assertFalse(z['laeuft'])
        self.assertFalse(any(z['relais'][g] for g in ('kuehlen', 'heizung', 'befeuchter')))
        self.austausch.befehl_senden('start')
        z = self.lauf(3)
        self.assertTrue(z['laeuft'])
        self.assertIsNotNone(z['messwerte']['t'])
        # Betriebszustand ueberlebt einen Neustart des Dienstes
        from piager.core import dienst
        self.assertTrue(dienst.Dienst(self.d.hw).laeuft)

    def test_relaistest_nur_ohne_regelung(self):
        self.austausch.befehl_senden('relaistest', geraet='licht', sekunden=30)
        z = self.lauf()
        self.assertTrue(z['relais']['licht'])
        self.assertEqual(sum(z['relais'].values()), 1)
        z = self.lauf(7)
        self.assertFalse(z['relais']['licht'])

    def test_tuer_sperrt_uv(self):
        from piager.settings import store
        store.aendern({'licht': {'schalter_uv': 1, 'schalter_licht': 1}})
        self.austausch.befehl_senden('uv', an=True, minuten=10)
        self.assertTrue(self.lauf()['relais']['uv'])
        self.d.hw.ueberschreiben['schalter_zu'] = False
        z = self.lauf()
        self.assertFalse(z['relais']['uv'])
        self.assertTrue(z['relais']['licht'])
        self.assertIn('tuer', z['aktive_meldungen'])

    def test_sensorausfall_schaltet_ab(self):
        self.austausch.befehl_senden('start')
        self.lauf(3)
        self.d.innen.sensor = None
        self.d.innen.verlauf = []
        z = self.lauf()
        self.assertIn('sensor', z['aktive_meldungen'])
        self.assertFalse(any(z['relais'][g] for g in ('kuehlen', 'heizung', 'befeuchter', 'entfeuchter')))
        self.assertTrue(self.d.hw.summer_an)
        self.austausch.befehl_senden('summer_aus')
        self.lauf()
        self.assertFalse(self.d.hw.summer_an)

    def test_einstellungsaenderung_wird_uebernommen(self):
        from piager.settings import store
        self.lauf()
        store.aendern({'betrieb': {'soll_temperatur': 7.5}})
        os.utime(store.pfad_einstellungen(), ns=(1, self.d.stand + 10 ** 9))
        z = self.lauf()
        self.assertEqual(z['messwerte']['soll_t'], 7.5)

    def test_ohne_entfeuchtungsgeraete(self):
        from piager.settings import store
        store.aendern({'feuchte': {'entfeuchten_mit': 'keins'}, 'betrieb': {'modus': 4, 'soll_feuchte': 60}})
        self.austausch.befehl_senden('start')
        abluft = entfeuchter = False
        for _ in range(60):
            z = self.lauf()
            abluft |= z['relais']['abluft']
            entfeuchter |= z['relais']['entfeuchter']
        self.assertGreater(z['messwerte']['rh'], 65)
        self.assertFalse(abluft or entfeuchter)
        self.assertFalse(z['feuchte']['entfeuchtung_vorhanden'])
        for _ in range(800):
            z = self.lauf()
        self.assertIn('zu_feucht', z['aktive_meldungen'])

    def test_nur_entfeuchter_ohne_abluft(self):
        from piager.settings import store
        store.aendern({'feuchte': {'entfeuchten_mit': 'entfeuchter'}, 'betrieb': {'modus': 4, 'soll_feuchte': 60}})
        self.austausch.befehl_senden('start')
        abluft = entfeuchter = False
        for _ in range(1500):
            z = self.lauf()
            abluft |= z['relais']['abluft']
            entfeuchter |= z['relais']['entfeuchter']
        self.assertFalse(abluft)
        self.assertTrue(entfeuchter)


if __name__ == '__main__':
    unittest.main()
