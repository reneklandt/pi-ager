"""MiThermometer-Dienst: Dauer-Suche mit vorzeitigem Abbruch (1.6.1)"""
import unittest

from piager.core import mithermometer as mi


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class AbbruchTest(unittest.TestCase):
    def neu(self, ziel='A4:C1:38:00:00:01', suche=0):
        self.uhr = Uhr()
        self.gesucht = ziel
        self.anfrage = suche
        return mi._Abbruch(ziel, suche, self.uhr, lambda: self.gesucht, lambda: self.anfrage)

    def test_ruhig_solange_werte_kommen(self):
        ab = self.neu()
        for _ in range(100):
            self.uhr.t += 10
            ab.empfangen = self.uhr.t
            self.assertFalse(ab())

    def test_funkstille_startet_neu(self):
        ab = self.neu()
        self.uhr.t += mi.FUNKSTILLE - 1
        self.assertFalse(ab())
        self.uhr.t += 2
        self.assertTrue(ab())

    def test_ohne_sensor_keine_funkstille(self):
        ab = self.neu(ziel=None)
        self.uhr.t += mi.FUNKSTILLE * 3
        self.assertFalse(ab())

    def test_neue_suche(self):
        ab = self.neu()
        self.assertFalse(ab())
        self.anfrage = self.uhr.t + mi.SUCHDAUER
        self.assertTrue(ab())

    def test_alte_suche_bricht_nicht_ab(self):
        ab = self.neu(suche=1010)
        self.anfrage = 1010
        self.uhr.t += 30
        ab.empfangen = self.uhr.t
        self.assertFalse(ab())

    def test_sensor_geaendert(self):
        ab = self.neu()
        self.gesucht = 'A4:C1:38:00:00:02'
        self.uhr.t += 5
        ab.empfangen = self.uhr.t
        self.assertFalse(ab(), 'Einstellungen nur alle EINSTELLUNG_PRUEFEN s lesen')
        self.uhr.t += mi.EINSTELLUNG_PRUEFEN
        ab.empfangen = self.uhr.t
        self.assertTrue(ab())


class ControllerResetTest(unittest.TestCase):
    def test_reset(self):
        from unittest import mock
        aufrufe = []

        def run(args, **kw):
            aufrufe.append(args)
            import subprocess
            return subprocess.CompletedProcess(args, 0, '', '')
        with mock.patch('shutil.which', return_value='/usr/bin/hciconfig'), mock.patch('time.sleep'):
            self.assertTrue(mi.controller_zuruecksetzen(run))
        self.assertEqual(aufrufe, [['hciconfig', 'hci0', 'reset']])
        with mock.patch('shutil.which', return_value=None):
            self.assertFalse(mi.controller_zuruecksetzen(run))


if __name__ == '__main__':
    unittest.main()
