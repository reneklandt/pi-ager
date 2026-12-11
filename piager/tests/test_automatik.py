"""Automatismen des Regeldienstes: Entprellung, Notaus, Wartung, Stundenmittel, Feuchtebaender"""
import os
import tempfile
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
