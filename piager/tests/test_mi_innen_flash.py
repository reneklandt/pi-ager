# -*- coding: utf-8 -*-
"""MiThermometer innen und aussen; Flashen mit neuester Firmware und unbestaetigtem Schlussbefehl (0x0e)"""
import asyncio
import json
import os
import tempfile
import unittest
from unittest import mock

from piager.core import mi_flash as mf

with open(os.path.join(mf.FIRMWARE_ORDNER, 'ATC_v59.bin'), 'rb') as _f:
    FW = _f.read()


def quelle(version=0x5A, pfad=None, daten=FW):
    liste = {'version': version, 'custom': [pfad or f'bin/ATC_v{version:x}.bin'] * 15}
    return lambda name, hoechstens: json.dumps(liste).encode() if name == 'firmware.json' else daten


class NeuesteFirmwareTest(unittest.TestCase):
    def test_neuere_wird_geladen(self):
        self.assertEqual(mf.firmware_holen(4, quelle()), (0x5A, FW))

    def test_rueckfall_auf_mitgelieferte(self):
        def kein_netz(*a):
            raise OSError('kein Netz')
        for q in (kein_netz, quelle(0x48), quelle(pfad='../boese.bin'), quelle(daten=FW[:-1] + b'\x00')):
            self.assertEqual(mf.firmware_holen(4, q)[0], mf.FIRMWARE_VERSION)


class FlashAblaufTest(unittest.TestCase):
    """Sensor im Modell: startet beim Schlussbefehl neu, ohne ihn zu bestaetigen"""

    def ablauf(self, uebernimmt=True, abbruch_bei=None):
        sensor = {'ver': 0x48, 'geschrieben': 0, 'verbindungen': 0}

        class Client:
            async def write_gatt_char(s, merkmal, daten, response=True):
                if daten[:2] == b'\x02\xff' and len(daten) == 6:
                    if uebernimmt:
                        sensor['ver'] = 0x59
                    raise RuntimeError('ATT error: 0x0e (Unlikely Error)')
                sensor['geschrieben'] += 1
                if abbruch_bei and sensor['geschrieben'] == abbruch_bei:
                    raise RuntimeError('Verbindung weg')

            async def read_gatt_char(s, merkmal):
                return b'\x00'

            async def disconnect(s):
                pass

        async def verbinden(mac, versuche=3):
            sensor['verbindungen'] += 1
            return Client()

        async def konfig(client):
            return {'ver': sensor['ver'], 'version': mf.version_text(sensor['ver']), 'hw': 4, 'werbeformat': 1, 'flg': 1}

        async def sofort(_):
            pass
        with mock.patch.object(mf, '_verbinden', verbinden), mock.patch.object(mf, '_konfig_holen', konfig), \
                mock.patch.object(mf, '_dienste', lambda c: {mf.OTA_DIENST, mf.CUSTOM_DIENST}), \
                mock.patch.object(mf, '_laden', quelle(0x59)), mock.patch.object(mf.asyncio, 'sleep', sofort):
            return asyncio.run(mf.flashen('A4:C1:38:00:00:01', lambda *a: None)), sensor

    def test_unbestaetigter_schluss_ist_erfolg(self):
        info, _ = self.ablauf()
        self.assertEqual((info['hinweis'], info['aktuell']), ('Firmware aktualisiert', True))

    def test_nicht_uebernommen_ist_fehler(self):
        with self.assertRaisesRegex(mf.Fehler, 'nicht übernommen'):
            self.ablauf(uebernimmt=False)

    def test_abbruch_mittendrin_zweiter_versuch(self):
        info, sensor = self.ablauf(abbruch_bei=100)
        self.assertEqual(info['hinweis'], 'Firmware aktualisiert')
        self.assertEqual(sensor['verbindungen'], 3)           # zwei Versuche und die Nachpruefung


class InnenAussenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {'PIAGER_' + k: os.path.join(self.tmp.name, k.lower())
                                         for k in ('ETC', 'VAR', 'RUN')})
        p.start()
        self.addCleanup(p.stop)

    def test_zwei_sensoren(self):
        from piager.core import mithermometer as mi, sensoren
        from piager.settings import store
        store.aendern({'sensoren': {'innen': 'mithermometer', 'mithermometer_innen': 'ATC_000001',
                                    'aussen': 'mithermometer', 'mithermometer': 'ATC_000002'}})
        self.assertEqual(mi._gesucht(), {'A4:C1:38:00:00:01': ['mithermometer_innen.json'],
                                         'A4:C1:38:00:00:02': ['mithermometer.json']})
        with mock.patch.dict(os.environ):
            os.environ.pop('PIAGER_HARDWARE', None)
            self.assertEqual(sensoren.erzeugen('mithermometer').datei, 'mithermometer_innen.json')
            self.assertEqual(sensoren.erzeugen('mithermometer', aussen=True).datei, 'mithermometer.json')

    def test_alte_einstellung_nur_innen_wird_uebernommen(self):
        from piager.settings import store
        s = store.bereinigen({'sensoren': {'innen': 'mithermometer', 'aussen': 'aus', 'mithermometer': 'ATC_000001'}})
        self.assertEqual(s['sensoren']['mithermometer_innen'], 'ATC_000001')
        s = store.bereinigen({'sensoren': {'innen': 'sht3x', 'aussen': 'mithermometer', 'mithermometer': 'ATC_000001'}})
        self.assertEqual((s['sensoren']['mithermometer_innen'], s['sensoren']['mithermometer']), ('', 'ATC_000001'))


if __name__ == '__main__':
    unittest.main()
