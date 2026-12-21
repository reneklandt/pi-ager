"""1.7.2: User-Agent, gedrosselte Monitor64-Warnung, dauerhafte Schreibverbindung des Verlaufs"""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from piager.core import benachrichtigung, verlauf


class KennungTest(unittest.TestCase):
    def test_user_agent_mit_version(self):
        self.assertTrue(benachrichtigung.kennung().startswith('Pi-Ager/'))
        self.assertNotIn('urllib', benachrichtigung.KOPF['User-Agent'])

    def test_monitor64_sendet_user_agent(self):
        gesehen = {}

        class Antwort:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"status": "ok"}'

        def oeffnen(anfrage, timeout):
            gesehen['ua'] = anfrage.get_header('User-agent')
            return Antwort()
        with mock.patch('urllib.request.urlopen', oeffnen):
            benachrichtigung.monitor64_senden({'monitor64_url': 'http://x/api/push/abc'}, 'up', 'ok')
        self.assertTrue(gesehen['ua'].startswith('Pi-Ager/'))


class WarnungTest(unittest.TestCase):
    def test_gleicher_fehler_nur_einmal(self):
        b = benachrichtigung.Bote(sofort=True)
        with mock.patch.object(benachrichtigung, 'monitor64_senden', side_effect=OSError('403')), \
                self.assertLogs('piager.benachrichtigung', 'INFO') as log:
            for _ in range(3):
                b._m64_ausfuehren({}, 'up', 'x')
            with mock.patch.object(benachrichtigung, 'monitor64_senden'):
                b._m64_ausfuehren({}, 'up', 'x')
        warnungen = [z for z in log.output if 'fehlgeschlagen' in z]
        self.assertEqual(len(warnungen), 1)
        self.assertTrue(any('wieder erreichbar' in z for z in log.output))
        self.assertTrue(b.status['monitor64']['ok'])


class SchreibverbindungTest(unittest.TestCase):
    def test_speichern_mit_dauerhafter_verbindung(self):
        with tempfile.TemporaryDirectory() as d:
            v = verlauf.Verlauf(os.path.join(d, 'v.sqlite3'))
            for i in range(5):
                v.speichern(1000 + i, {'t': 10 + i}, {'kuehlen': i % 2})
            self.assertIsNotNone(v._schreiber)
            # andere Verbindung (Weboberflaeche) sieht die Daten sofort
            self.assertEqual(verlauf.Verlauf(v.pfad).info()['zeilen'], 5)
            self.assertEqual(v._schreiber.execute('PRAGMA synchronous').fetchone()[0], 1)   # NORMAL
            v.schliessen()
            self.assertIsNone(v._schreiber)
            v.speichern(2000, {'t': 1}, {})
            self.assertEqual(v.info()['zeilen'], 6)
            v.schliessen()

    def test_fehler_verwirft_verbindung(self):
        with tempfile.TemporaryDirectory() as d:
            v = verlauf.Verlauf(os.path.join(d, 'v.sqlite3'))
            v.speichern(1, {}, {})
            with mock.patch.object(verlauf.Verlauf, '_speichern', side_effect=sqlite3.OperationalError('x')):
                with self.assertRaises(sqlite3.OperationalError):
                    v.speichern(2, {}, {})
            self.assertIsNone(v._schreiber)
            v.speichern(3, {}, {})
            self.assertEqual(v.info()['zeilen'], 2)
            v.schliessen()


if __name__ == '__main__':
    unittest.main()
