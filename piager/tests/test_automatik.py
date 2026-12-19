"""Automatismen des Regeldienstes: Entprellung, Notaus, Wartung, Stundenmittel, Feuchtebaender"""
import os
import tempfile
import json
import unittest

from piager.control.feuchte import schwellen


class DienstBasis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN', 'PIAGER_HARDWARE')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        from piager.core import dienst, hardware
        self.hw = hardware.SimHardware(manuell=True, aussen_mittel=20, start_t=12, start_zeit=1_800_000_000)
        self.d = dienst.Dienst(self.hw)
        self.d.laeuft = True

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def schritte(self, n, dt=5):
        for _ in range(n):
            self.hw.vorspulen(dt)
            self.d.zyklus()

    def aktiv(self, art):
        return any(m['art'] == art and m['aktiv'] for m in self.d.meldungen)


class EntprellungTest(DienstBasis):
    def test_netzausfall_erst_nach_drei_messungen(self):
        self.schritte(2)
        self.hw.ueberschreiben['netz_ok'] = False
        self.schritte(2)
        self.assertFalse(self.aktiv('netz'), 'Einzelner Stoerimpuls darf keinen Alarm ausloesen')
        self.schritte(1)
        self.assertTrue(self.aktiv('netz'))

    def test_stoerimpuls_setzt_zaehler_zurueck(self):
        self.schritte(1)
        for _ in range(5):
            self.hw.ueberschreiben['akku_ok'] = False
            self.schritte(2)
            self.hw.ueberschreiben['akku_ok'] = True
            self.schritte(1)
        self.assertFalse(self.aktiv('akku'))


class NotausTest(DienstBasis):
    def test_kompressorpause_nach_notaus(self):
        self.d.temp.kuehlen = True
        self.d.notaus()
        self.assertFalse(self.d.temp.kuehlen)
        self.assertIn('kuehlen', self.d.temp._aus_seit)
        self.assertTrue(all(not v for k, v in self.hw.zustand.items()))


class WartungTest(DienstBasis):
    def test_uv_wartung_und_zuruecksetzen(self):
        self.schritte(1)
        self.d.stunden['uv'] = 6000 * 3600
        self.schritte(1)
        self.assertTrue(self.aktiv('wartung'))
        from piager.core import austausch
        self.assertIn('stunden_zuruecksetzen', austausch.BEFEHLE)


class StundenmittelTest(DienstBasis):
    def test_mittel_1h_vorhanden(self):
        self.schritte(30)
        m = self.d.stunde
        self.assertTrue(len(m) > 0)

    def test_fenster_drei_stunden_und_ausgeduennt(self):
        self.schritte(int(4 * 3600 / 5), dt=5)
        st = list(self.d.stunde)
        self.assertAlmostEqual(st[-1][0] - st[0][0], 3 * 3600, delta=30)
        self.assertLessEqual(len(st), 3 * 360 + 2)                     # alle 10 s ein Wert

    def test_nach_neustart_aus_verlauf_vorgefuellt(self):
        self.schritte(int(2 * 3600 / 30), dt=30)
        from piager.core import dienst
        neu = dienst.Dienst(self.hw)
        neu.laeuft = True
        self.hw.vorspulen(30); neu.zyklus()
        st = list(neu.stunde)
        self.assertGreater(st[-1][0] - st[0][0], 3600)
        from piager.core import austausch
        z = austausch.zustand_lesen()
        self.assertEqual(z['mittel_1h']['stunden'], 3)
        self.assertGreater(z['mittel_1h']['minuten'], 60)


class NotbetriebTest(DienstBasis):
    def _sensor_weg(self):
        self.d.innen.lesen = lambda: (None, None)

    def test_kuehlt_im_takt_nach_sensorausfall(self):
        from piager.settings import store
        store.aendern({'betrieb': {'soll_temperatur': 3, 'modus': 4}})
        self.schritte(int(4 * 3600 / 30), dt=30)          # 4 h normal kuehlen (aussen 20 °C)
        self.assertTrue(any(k for _, k in self.d.kuehl_verlauf))
        self._sensor_weg()
        an = []
        for _ in range(int(3600 / 30)):
            self.hw.vorspulen(30); self.d.zyklus(); an.append(self.hw.zustand['kuehlen'])
            self.assertFalse(self.hw.zustand['heizung'] or self.hw.zustand['befeuchter'])
        self.assertTrue(self.aktiv('notbetrieb'))
        self.assertTrue(0.05 < sum(an) / len(an) < 0.65, sum(an) / len(an))

    def test_ohne_vorgeschichte_alles_aus(self):
        self.schritte(5)
        self._sensor_weg()
        self.schritte(40, dt=30)
        self.assertFalse(self.aktiv('notbetrieb'))
        self.assertFalse(self.hw.zustand['kuehlen'])


class AbluftZeitTest(unittest.TestCase):
    def test_schema(self):
        from piager.settings.schema import standardwerte
        e = standardwerte()
        self.assertTrue(e['luft']['abluft_zeit_pruefen'])
        self.assertTrue(e['grenzen']['notbetrieb'])
        self.assertEqual(e['feuchte']['auf_solltemperatur'], 'aus')


class FeuchteLernenTest(unittest.TestCase):
    def test_keine_rueckkopplung_und_stufen(self):
        """Lernziel haengt nicht vom eigenen Gelernten ab; Werte je Stufe der Solltemperatur"""
        from piager.control.feuchte import FeuchteRegler
        from piager.settings.schema import standardwerte
        p = dict(standardwerte()['feuchte'], versatz_befeuchten=0.0, versatz_entfeuchten=0.0)
        f = FeuchteRegler()
        jetzt = 0.0
        # Befeuchter laeuft, schaltet bei bef_aus ab, Spitze genau am Ziel (soll + h/2 = 81,5): nichts zu lernen
        for rh in [78, 79, 80, 81.0, 81.5, 81.5, 81.0, 80.5]:
            jetzt += 60
            f.schritt(jetzt, rh, 12.0, 80, p, 4, False, soll_t=12.0)
        jetzt += 31 * 60
        f.schritt(jetzt, 80.5, 12.0, 80, p, 4, False, soll_t=12.0)
        self.assertLessEqual(abs(f.gelernt.get('bef_aus@10', 0.0)), 0.3, f.gelernt)
        self.assertNotIn('bef_aus', f.gelernt)

    def test_temperaturabfall_ist_kein_nachlauf(self):
        from piager.control.feuchte import _auf_temperatur
        # gleiche Wassermenge: kuehlt der Schrank von 16,5 auf 15 °C ab, steigt die relative Feuchte um mehrere
        # Prozent - auf die Abschalttemperatur umgerechnet bleibt sie gleich
        rh_kalt = _auf_temperatur(16.5, 85.0, 15.0)
        self.assertGreater(rh_kalt, 92)
        self.assertAlmostEqual(_auf_temperatur(15.0, rh_kalt, 16.5), 85.0, places=6)


class FeuchteBaenderTest(unittest.TestCase):
    def test_nie_ueberlappend(self):
        for soll in (70, 80, 85, 90):
            for vb in (-2, 0, 6, 9):
                s = schwellen(soll, 3, 2, 93, 4, versatz_bef=vb)
                self.assertLess(s['bef_aus'], s['ent_ein'], (soll, vb, s))
                self.assertGreater(s['ent_aus'], s['bef_ein'], (soll, vb, s))

    def test_band_naeher_am_soll_hat_vorrang(self):
        # Befeuchter-Versatz +8 % (Original-Kennlinie bei niedriger Temperatur): Entfeuchtung bleibt am Soll
        s = schwellen(80, 3, 2, 93, 4, versatz_bef=8.25)
        self.assertLessEqual(s['ent_ein'], 81.5)
        # ohne Versatz: Befeuchterband unveraendert wie im Original
        s = schwellen(85, 3, 2, 93, 4)
        self.assertEqual((s['bef_ein'], s['bef_aus']), (83.5, 86.5))


if __name__ == '__main__':
    unittest.main()


class MeldungNachNeustart(DienstBasis):
    """Bestehende Stoerung nach Neustart nicht erneut melden/verschicken (echter Pi-Ager 18.12.2026)"""
    def test_kein_zweites_melden(self):
        from piager.core import dienst
        gesendet = []
        self.d.benachrichtigen = lambda art, text, behoben=False: gesendet.append((art, behoben))
        self.d.melden('mi_akku', True, 'schwach')
        self.assertEqual(gesendet, [('mi_akku', False)])
        neu = dienst.Dienst(self.hw)                 # Neustart des Regeldienstes
        neu.benachrichtigen = lambda art, text, behoben=False: gesendet.append((art, behoben))
        neu.melden('mi_akku', True, 'schwach')
        self.assertEqual(gesendet, [('mi_akku', False)])
        neu.melden('mi_akku', False)
        self.assertEqual(gesendet[-1], ('mi_akku', True))
        self.assertNotIn('mi_akku', dienst.Dienst(self.hw)._aktiv)


class NetzausfallTest(DienstBasis):
    """Neu 19.12.2026: bei Netzausfall alle Relais aus, Kompressorpause ab Netzwiederkehr"""
    def setUp(self):
        super().setUp()
        from piager.settings import store
        store.aendern({'betrieb': {'modus': 0, 'soll_temperatur': 3}})   # Schrank 12 °C -> Kompressor laeuft

    def kuehlt(self):
        return bool(self.d.relais.get('kuehlen'))

    def test_alles_aus_und_pause_ab_wiederkehr(self):
        self.schritte(3)
        self.assertTrue(self.kuehlt(), 'Ausgangslage: Schrank zu warm, Kompressor laeuft')
        self.hw.ueberschreiben['netz_ok'] = False
        self.schritte(3)
        self.assertTrue(self.aktiv('netz'))
        self.assertFalse(any(self.d.relais.values()), self.d.relais)
        self.assertFalse(self.d.temp.kuehlen)
        self.schritte(60)                                   # 5 min Ausfall
        self.assertFalse(any(self.d.relais.values()))
        self.hw.ueberschreiben['netz_ok'] = True
        self.schritte(3)
        self.assertNotIn('netz', self.d._aktiv)
        self.assertFalse(self.kuehlt(), 'Kompressorpause gilt ab Netzwiederkehr')
        self.schritte(80)                                   # > Kompressorpause
        self.assertTrue(self.kuehlt())

    def test_ohne_gutes_signal_seit_start_kein_abschalten(self):
        self.hw.ueberschreiben['netz_ok'] = False         # z. B. Eingang nicht angeschlossen
        self.schritte(6)
        self.assertTrue(self.aktiv('netz'))
        self.assertTrue(self.kuehlt(), 'ohne je gemeldetes Netz kein Abschalten')

    def test_hoechstens_sechs_stunden(self):
        from piager.core import dienst
        self.schritte(3)
        self.hw.ueberschreiben['netz_ok'] = False
        self.schritte(3)
        self.assertFalse(self.kuehlt())
        self.hw.vorspulen(dienst.NETZ_MAX)
        self.schritte(3)
        self.assertTrue(self.kuehlt(), 'nach 6 h gilt das Signal als unplausibel')

    def test_einstellung_aus(self):
        from piager.settings import store
        store.aendern({'grenzen': {'netzausfall_aus': False}})
        self.schritte(3)
        self.hw.ueberschreiben['netz_ok'] = False
        self.schritte(4)
        self.assertTrue(self.aktiv('netz'))
        self.assertTrue(self.kuehlt())

    def test_kalibrierung_pausiert_einmal_und_geht_weiter(self):
        self.schritte(3)
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.schritte(2)
        self.hw.ueberschreiben['netz_ok'] = False
        self.schritte(20)
        self.assertTrue(self.d.skal.pausiert)
        self.assertEqual(self.d.skal.pause_grund, 'Netzausfall')
        unterbrochen = [m for m in self.d.meldungen if m['text'] == 'Kalibrierung unterbrochen: Netzausfall']
        self.assertEqual(len(unterbrochen), 1, 'nicht in jedem Zyklus neu unterbrechen')
        self.assertFalse(any(self.d.relais.values()))
        self.hw.ueberschreiben['netz_ok'] = True
        self.schritte(4)
        self.assertFalse(self.d.skal.pausiert)


class BefehlSofortTest(DienstBasis):
    """Neu 19.12.2026: ein Befehl (Licht am Display) wartet nicht bis zum naechsten Regelzyklus"""
    def test_befehl_beendet_wartezeit(self):
        import threading
        import time
        from piager.core import austausch
        threading.Timer(0.3, lambda: austausch.befehl_senden('licht', an=True, minuten=10)).start()
        beginn = time.monotonic()
        self.d._warten(beginn, 5)
        self.assertLess(time.monotonic() - beginn, 1.2, 'Befehl muss den Zyklus vorziehen')
        self.d.zyklus()
        self.assertTrue(self.d.relais['licht'])
        self.assertFalse(austausch.befehle_offen())

    def test_ohne_befehl_volles_intervall_und_mindestabstand(self):
        import time
        from piager.core import austausch
        beginn = time.monotonic()
        self.d._warten(beginn, 0.6)
        self.assertGreaterEqual(time.monotonic() - beginn, 0.59)
        austausch.befehl_senden('licht', an=True, minuten=10)        # wartet schon: trotzdem Mindestabstand
        beginn = time.monotonic()
        self.d._warten(beginn, 5)
        self.assertGreaterEqual(time.monotonic() - beginn, 0.49)
