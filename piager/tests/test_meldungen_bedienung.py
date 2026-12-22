# -*- coding: utf-8 -*-
"""Bedienschritte und Ablaeufe stehen unter Meldungen (Wunsch: dort sollen alle Aenderungen stehen)"""
import os
import tempfile
import unittest


class MeldungenBedienungTest(unittest.TestCase):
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

    def lauf(self, n=1, sek=5):
        for _ in range(n):
            self.d.hw.vorspulen(sek)
            self.d.zyklus()
        return self.austausch.zustand_lesen()

    def texte(self, art=None):
        return [m['text'] for m in self.d.meldungen if art is None or m['art'] == art]

    def test_start_stopp(self):
        self.lauf()
        self.austausch.befehl_senden('start')
        self.lauf()
        self.austausch.befehl_senden('start')        # doppelt: kein zweiter Eintrag
        self.lauf()
        self.austausch.befehl_senden('stop')
        self.lauf()
        self.assertEqual(self.texte('betrieb'), ['Regelung gestartet', 'Regelung gestoppt'])
        self.assertTrue(all(m['aktiv'] is False for m in self.d.meldungen if m['art'] == 'betrieb'))

    def test_feuchtemessung_start_und_abbruch(self):
        self.austausch.befehl_senden('kalibrierung_start')
        self.lauf()
        self.assertIn('Regelung ist aus', self.texte('kalibrierung')[-1])
        self.austausch.befehl_senden('start')
        self.lauf(2)
        self.austausch.befehl_senden('kalibrierung_start')
        z = self.lauf()
        self.assertTrue(z['kalibrierung']['aktiv'])
        self.assertIn('Messung der maximalen Feuchte gestartet', self.texte('kalibrierung')[-1])
        self.austausch.befehl_senden('stop')
        self.lauf(2)
        t = self.texte('kalibrierung')
        self.assertEqual(sum('abgebrochen' in x for x in t), 1, t)
        self.assertIn('Regelung gestoppt', t[-1])

    def test_feuchtemessung_fertig(self):
        from piager.core import kalibrierung
        self.austausch.befehl_senden('start')
        self.lauf(2)
        self.austausch.befehl_senden('kalibrierung_start')
        self.lauf()
        k = self.d.kalib
        k.hoechst = 91.9
        k._fertig(self.d.uhr(), 91.4, 3.2, 'fertig')
        self.lauf(2)
        t = [x for x in self.texte('kalibrierung') if 'fertig' in x]
        self.assertEqual(len(t), 1, self.texte('kalibrierung'))
        self.assertIn('höchster Wert 91.9 %, Mittel zum Schluss 91.4 % bei 3.2 °C', t[0])
        self.assertIn('Sättigung', t[0])
        # bleibt mit Datum erhalten, auch nach einem Neustart des Dienstes und nach einem Abbruch
        neu = kalibrierung.Kalibrierung()
        self.assertEqual((neu.letzte['hoechst'], neu.letzte['feuchte'], neu.letzte['ende']), (91.9, 91.4, k.ergebnis['ende']))
        neu.starten(1)
        neu.abbrechen(2)
        self.assertEqual(neu.info(3)['letzte']['hoechst'], 91.9)

    def test_relaistest_ein_eintrag_beim_verlaengern(self):
        for _ in range(3):
            self.austausch.befehl_senden('relaistest', geraet='umluft', sekunden=60)
            self.lauf()
        self.austausch.befehl_senden('relaistest_abbruch')
        self.lauf()
        self.assertEqual(self.texte('relaistest'), ['Relaistest Umluft (60 s)', 'Relaistest beendet'])
        self.austausch.befehl_senden('start')
        self.lauf()
        self.austausch.befehl_senden('relaistest', geraet='licht', sekunden=5)
        self.lauf()
        self.assertEqual(self.texte('relaistest')[-1], 'Relaistest nicht möglich: Regelung läuft')

    def test_licht_von_hand_aber_nicht_webcam(self):
        self.austausch.befehl_senden('licht', an=True, sekunden=15, webcam=True)
        self.lauf()
        self.austausch.befehl_senden('licht', an=True, minuten=10)
        self.lauf()
        self.austausch.befehl_senden('licht', an=None)
        self.lauf()
        self.assertEqual(self.texte('handbetrieb'), ['Licht von Hand an für 10 min', 'Licht wieder nach Einstellung'])

    def test_einstellungen_geaendert_ohne_kennwort(self):
        from piager.settings import store
        self.lauf()
        store.aendern({'betrieb': {'soll_temperatur': 12.5}})
        self.lauf()
        t = self.texte('einstellungen')
        self.assertEqual(len(t), 1, t)
        self.assertIn('→ 12.5', t[0])
        store.aendern({'benachrichtigung': {'email_passwort': 'geheim123'}})
        self.lauf()
        t = self.texte('einstellungen')[-1]
        self.assertIn('geändert', t)
        self.assertNotIn('geheim123', t)

    def test_einstellungs_aenderungen_text(self):
        from piager.core.dienst import einstellungs_aenderungen
        alt = {'licht': {'licht_modus': 'aus', 'schalter_licht': 0}}
        neu = {'licht': {'licht_modus': 'an', 'schalter_licht': 1}}
        t = einstellungs_aenderungen(alt, neu)
        self.assertIn('aus → dauerhaft an', t)
        self.assertIn('unabhängig vom Schalter → Licht an, wenn Schalter offen', t)
        self.assertEqual(einstellungs_aenderungen(alt, alt), '')
        viele = {'g': {f'f{i}': i for i in range(10)}}
        self.assertIn('und 4 weitere', einstellungs_aenderungen({'g': {}}, viele))
        url = {'webcam': {'url': 'rtsp://u:pw@kamera/stream'}}
        self.assertNotIn('pw@', einstellungs_aenderungen({'webcam': {'url': ''}}, url))


if __name__ == '__main__':
    unittest.main()
