"""1.7.3: sd_notify-Watchdog des Regeldienstes und Speichergrenzen in den Units"""
import os
import socket
import tempfile
import unittest
from unittest import mock

from piager.core import dienst

SYSTEM = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'system')


class SdNotifyTest(unittest.TestCase):
    def test_ohne_socket_still(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('NOTIFY_SOCKET', None)
            self.assertFalse(dienst.systemd_melden('WATCHDOG=1'))

    def test_meldung_kommt_an(self):
        with tempfile.TemporaryDirectory() as d:
            pfad = os.path.join(d, 'notify')
            empf = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            empf.bind(pfad)
            try:
                with mock.patch.dict(os.environ, {'NOTIFY_SOCKET': pfad}):
                    self.assertTrue(dienst.systemd_melden('WATCHDOG=1'))
                self.assertEqual(empf.recv(100), b'WATCHDOG=1')
            finally:
                empf.close()


class UnitTest(unittest.TestCase):
    def _unit(self, name):
        return open(os.path.join(SYSTEM, name)).read()

    def test_regeldienst_watchdog_und_vorrang(self):
        u = self._unit('piager-regelung.service')
        self.assertIn('WatchdogSec=90', u)
        self.assertIn('OOMScoreAdjust=-900', u)
        self.assertNotIn('MemoryMax', u)

    def test_andere_dienste_begrenzt(self):
        for n in ('piager-web.service', 'piager-mi.service', 'piager-nextion.service'):
            u = self._unit(n)
            self.assertIn('MemoryMax=', u, n)
            self.assertIn('OOMScoreAdjust=300', u, n)


class HaertungTest(unittest.TestCase):
    def test_web_nur_eigene_verzeichnisse(self):
        u = open(os.path.join(SYSTEM, 'piager-web.service')).read()
        self.assertIn('ProtectSystem=strict', u)
        for d in ('/var/lib/pi-ager', '/etc/pi-ager', '/run/pi-ager'):
            self.assertIn('-' + d, u)

    def test_regelung_ohne_protectsystem(self):
        # lgpio legt Benachrichtigungsdateien im Arbeitsverzeichnis /opt/piager/aktuell an
        u = open(os.path.join(SYSTEM, 'piager-regelung.service')).read()
        self.assertNotIn('ProtectSystem', u)
        self.assertIn('ProtectHome=yes', u)


if __name__ == '__main__':
    unittest.main()
