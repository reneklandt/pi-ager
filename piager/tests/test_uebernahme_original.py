"""Übernahme aus einer echten 4.0.1-Datenbank mit den Werten des laufenden Originals (Abgleich 16.12.2026)
sowie die dabei angeglichene Laufzeitlogik (Mi-Thermometer-Zeitgrenze, MQTT ohne fehlende Werte)."""
import json
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from piager.settings import migrate_sqlite as m

VORLAGE = os.path.join(os.path.dirname(__file__), '..', '..', 'var', 'www', 'config', 'pi-ager.sqlite3')


@unittest.skipUnless(os.path.exists(VORLAGE), 'leere Original-Datenbank fehlt')
class UebernahmeOriginalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.pfad = os.path.join(self.tmp, 'pi-ager.sqlite3')
        shutil.copy(VORLAGE, self.pfad)
        db = sqlite3.connect(self.pfad)
        for k, v in {'modus': 3, 'setpoint_temperature': 3.0, 'setpoint_humidity': 70, 'delay_cooler': 30,
                     'circulation_air_duration': 86400, 'circulation_air_period': 0, 'exhaust_air_duration': 0,
                     'exhaust_air_period': 86400, 'dewpoint_check': 1, 'uv_check': 1, 'uv_modus': 1,
                     'uv_duration': 14400, 'uv_period': 14400, 'secondsensortype': 14, 'sensortype': 5,
                     'meat1_sensortype': 2, 'meat2_sensortype': 2, 'meat3_sensortype': 2, 'meat4_sensortype': 0,
                     'switch_control_uv_light': 1, 'switch_control_light': 1, 'tft_display_type': 1,
                     'check_monitoring_humidifier': 1, 'shutdown_on_batlow': 1}.items():
            db.execute('UPDATE config SET value=? WHERE key=?', (v, k))
        db.execute('UPDATE config_defrost SET active=1, temperature=5.0, cycle_hours=6')
        db.execute('UPDATE atc_device_name SET name=?', ('ATC_028A3B',))
        db.execute("INSERT INTO config_email_server (id,server,user,password,port) VALUES (1,'smtp.example.org','u','klartext-pw',465)")
        db.commit()
        db.close()
        self.db = sqlite3.connect(f'file:{self.pfad}?mode=ro', uri=True)
        self.neu, self.meldungen = m.einstellungen_aus(self.db)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_typen_und_zeiten(self):
        n = self.neu
        self.assertIs(n['feuchte']['abs_feuchte_pruefen'], True)
        self.assertIs(n['luft']['uv_umluft'], True)
        self.assertIs(n['grenzen']['akku_abschalten'], True)
        self.assertEqual(n['luft']['umluft_ein'], 1440)
        self.assertIsInstance(n['luft']['umluft_ein'], int)
        self.assertEqual(n['licht']['uv_ein'], 240)
        self.assertEqual(n['licht']['uv_modus'], 'zyklus')
        self.assertNotIn('umluft_modus', n['luft'])          # Standard „nach Zeit“ = Verhalten des Originals

    def test_werte_wie_im_original(self):
        n = self.neu
        self.assertEqual(n['temperatur']['kompressor_pause'], 30)
        self.assertTrue(n['abtauen']['zyklus'])
        self.assertEqual(n['abtauen']['zyklus_stunden'], 6)
        self.assertEqual(n['abtauen']['temperatur'], 5.0)
        self.assertEqual(n['sensoren'], dict(n['sensoren'], innen='sht3x', aussen='mithermometer',
                                             mithermometer='ATC_028A3B'))
        self.assertEqual([n['fuehler'][f'fleisch{i}'] for i in range(1, 5)], [2, 2, 2, 0])
        self.assertEqual((n['licht']['schalter_uv'], n['licht']['schalter_licht']), (1, 1))
        self.assertTrue(n['anbindung']['display_aktiv'])
        self.assertEqual(n['anbindung']['display_typ'], 1)

    def test_mailpasswort_im_klartext(self):
        self.assertEqual(self.neu['benachrichtigung']['email_passwort'], 'klartext-pw')
        self.assertFalse(any('E-Mail-Passwort' in x for x in self.meldungen))

    def test_speicherbar(self):
        from piager.settings import schema
        for g, f in schema.alle_felder():
            if g.name in self.neu and f.name in self.neu[g.name]:
                w = self.neu[g.name][f.name]
                if f.typ == 'bool':
                    self.assertIsInstance(w, bool, f'{g.name}.{f.name}')
                if f.typ == 'int':
                    self.assertIsInstance(w, int, f'{g.name}.{f.name}')
                if f.min is not None and f.typ in ('int', 'float'):
                    self.assertGreaterEqual(w, f.min, f'{g.name}.{f.name}')


class MiZeitgrenzeTest(unittest.TestCase):
    def test_120_sekunden_wie_original(self):
        from piager.core import sensoren
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sensoren.pfade, 'run', return_value=d):
            datei = os.path.join(d, 'mithermometer.json')
            for alter, ok in ((100, True), (130, False)):
                with open(datei, 'w') as f:
                    json.dump({'zeit': time.time() - alter, 'temperatur': 5.0, 'feuchte': 80.0}, f)
                if ok:
                    self.assertEqual(sensoren.MiThermometer().lesen_werte(), (5.0, 80.0))
                else:
                    with self.assertRaises(sensoren.SensorFehler):
                        sensoren.MiThermometer().lesen_werte()


class MqttFehlendeWerteTest(unittest.TestCase):
    def test_none_wird_nicht_gesendet(self):
        from piager.core import mqtt
        gesendet = []

        class Client:
            def connect(self, *a, **k): pass
            def publish(self, thema, wert, **k): gesendet.append((thema, wert))
            def loop(self, **k): pass
            def disconnect(self): pass
        q = mqtt.Mqtt()
        q.einst = {'aktiv': True, 'broker': 'x', 'praefix': 'pi-ager'}
        q.senden({'temperature_avg': 3.1, 'temperature_meat4': None}, client_fabrik=Client)
        self.assertEqual(gesendet, [('pi-ager/status/temperature_avg', '3.1')])


if __name__ == '__main__':
    unittest.main()
