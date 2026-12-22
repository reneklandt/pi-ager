# -*- coding: utf-8 -*-
"""Webcam: Aufnehmen nur angemeldet; neues Bild per MQTT mit Home-Assistant-Erkennung"""
import json
import os
import tempfile
import unittest
from unittest import mock


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {'PIAGER_' + k: os.path.join(self.tmp.name, k.lower())
                                         for k in ('ETC', 'VAR', 'RUN')})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop('PIAGER_HARDWARE', None)
        os.makedirs(os.environ['PIAGER_VAR'], exist_ok=True)
        self.bild = os.path.join(os.environ['PIAGER_VAR'], 'webcam.jpg')

    def bild_ablegen(self, daten=b'\xff\xd8alt', zeit=1000):
        with open(self.bild, 'wb') as f:
            f.write(daten)
        os.utime(self.bild, (zeit, zeit))


class AnmeldungTest(Basis):
    def setUp(self):
        super().setUp()
        try:
            from piager.web import app as webapp, auth, webcam
        except ImportError:
            self.skipTest('flask fehlt')
        from piager.settings import store
        self.auth = auth
        auth.passwort_setzen('testpasswort123')
        store.aendern({'anbindung': {'webcam_aktiv': True}, 'system': {'oeffentlich_lesen': True}})
        self.c = webapp.erzeugen().test_client()
        self.aufnahmen = 0

        def aufnehmen(einst, ziel):
            self.aufnahmen += 1
            with open(ziel, 'wb') as f:
                f.write(b'\xff\xd8neu')
        p = mock.patch.dict(webcam.ARTEN, {'usb': aufnehmen})
        p.start()
        self.addCleanup(p.stop)

    def test_ohne_anmeldung_nur_letztes_bild(self):
        self.assertEqual(self.c.get('/webcam.jpg?neu=1').status_code, 200)     # noch kein Bild: Platzhalter
        self.assertEqual(self.aufnahmen, 0)
        self.bild_ablegen()
        self.assertEqual(self.c.get('/webcam.jpg?neu=1').data, b'\xff\xd8alt')
        self.assertEqual(self.aufnahmen, 0)
        seite = self.c.get('/').get_data(as_text=True)
        self.assertIn('id="webcam"', seite)
        self.assertNotIn('id="webcam-neu"', seite)

    def test_angemeldet_neues_bild(self):
        self.bild_ablegen()
        with self.c.session_transaction() as s:
            s.update(an=True, v=self.auth.sitzungs_version(), csrf='x')
        self.assertIn('id="webcam-neu"', self.c.get('/').get_data(as_text=True))
        self.assertEqual(self.c.get('/webcam.jpg?neu=1').data, b'\xff\xd8neu')
        self.assertEqual(self.aufnahmen, 1)


class MqttBildTest(Basis):
    def senden(self, m, werte=None):
        client = mock.MagicMock()
        m.senden(werte or {}, client_fabrik=lambda: client)
        return {a.args[0]: a for a in client.publish.call_args_list}

    def test_jedes_bild_einmal_mit_erkennung(self):
        from piager.core.mqtt import Mqtt
        m = Mqtt()
        m.einst = {'broker': 'x', 'praefix': 'pi-ager', 'webcam': True, 'erkennung': 'bild'}
        g = self.senden(m)                                                     # noch kein Bild
        self.assertNotIn('pi-ager/webcam/bild', g)
        self.bild_ablegen()
        k = json.loads(g['homeassistant/image/pi-ager_webcam/config'].args[1])
        g = self.senden(m)
        self.assertEqual(g['pi-ager/webcam/bild'].args[1], b'\xff\xd8alt')
        self.assertTrue(g['pi-ager/webcam/bild'].kwargs['retain'])
        self.assertEqual((k['image_topic'], k['content_type']), ('pi-ager/webcam/bild', 'image/jpeg'))
        self.assertEqual(self.senden(m), {})                                   # unveraendert: nicht noch einmal
        self.bild_ablegen(b'\xff\xd8neu', 2000)
        self.assertEqual(self.senden(m)['pi-ager/webcam/bild'].args[1], b'\xff\xd8neu')

    def test_befehl_neues_bild(self):
        """HA-Knopf -> MQTT -> Auftrag -> Aufnahme durch die Weboberflaeche"""
        try:
            from piager.web import webcam
        except ImportError:
            self.skipTest('flask fehlt')
        from types import SimpleNamespace as N
        from piager.core.mqtt import Mqtt
        from piager.settings import store
        store.aendern({'anbindung': {'webcam_aktiv': True, 'webcam_licht': False}})
        m = Mqtt()
        m.einst = {'broker': 'x', 'praefix': 'pi-ager', 'webcam': True, 'erkennung': 'bild'}
        client = mock.MagicMock()
        m.senden({}, client_fabrik=lambda: client)
        client.subscribe.assert_called_once_with('pi-ager/webcam/neu', qos=1)
        knopf = {a.args[0]: a for a in client.publish.call_args_list}['homeassistant/button/pi-ager_webcam_neu/config']
        self.assertEqual(json.loads(knopf.args[1])['command_topic'], 'pi-ager/webcam/neu')

        def aufnehmen(einst, ziel):
            with open(ziel, 'wb') as f:
                f.write(b'\xff\xd8neu')
        self.bild_ablegen()
        with mock.patch.dict(webcam.ARTEN, {'usb': aufnehmen}):
            client.on_message(client, None, N(topic='pi-ager/webcam/neu', retain=True))
            self.assertFalse(webcam.auftrag_ausfuehren(self.bild))             # gespeicherte Nachricht zaehlt nicht
            client.on_message(client, None, N(topic='pi-ager/webcam/neu', retain=False))
            self.assertTrue(webcam.auftrag_ausfuehren(self.bild))
            self.assertFalse(webcam.auftrag_ausfuehren(self.bild))             # nur einmal
        with open(self.bild, 'rb') as f:
            self.assertEqual(f.read(), b'\xff\xd8neu')
        self.assertIn('pi-ager/webcam/bild', self.senden(m))

    def test_ohne_erkennung_kein_befehl(self):
        from piager.core.mqtt import Mqtt
        m = Mqtt()
        m.einst = {'broker': 'x', 'praefix': 'pi-ager', 'webcam': True, 'erkennung': 'aus'}
        client = mock.MagicMock()
        m.senden({}, client_fabrik=lambda: client)
        client.subscribe.assert_not_called()

    def test_webcam_aus(self):
        from piager.core.mqtt import Mqtt
        self.bild_ablegen()
        m = Mqtt()
        m.einst = {'broker': 'x', 'praefix': 'pi-ager', 'webcam': False, 'erkennung': 'alles'}
        g = self.senden(m)
        self.assertNotIn('pi-ager/webcam/bild', g)
        self.assertEqual(g['homeassistant/image/pi-ager_webcam/config'].args[1], '')

    def test_alle_werte_und_abschalten(self):
        from piager.core.mqtt import ENTITAETEN, Mqtt, nachrichten
        werte = nachrichten({'laeuft': True, 'messwerte': {'t': 12.3, 'rh': 80.0}, 'relais': {'kuehlen': True}})
        m = Mqtt()
        m.einst = {'broker': 'x', 'praefix': 'pi-ager', 'erkennung': 'alles'}
        g = self.senden(m, werte)
        k = json.loads(g['homeassistant/sensor/pi-ager_temperature_avg/config'].args[1])
        self.assertEqual((k['state_topic'], k['unit_of_measurement']), ('pi-ager/status/temperature_avg', '°C'))
        self.assertNotIn('homeassistant/sensor/pi-ager_temperature_meat1/config', g)      # Fühler nicht vorhanden
        self.assertFalse([t for t in self.senden(m, werte) if t.startswith('homeassistant/')])   # nur einmal
        m.einst = dict(m.einst, erkennung='aus')
        weg = [a.args[1] for t, a in self.senden(m, werte).items() if t.startswith('homeassistant/')]
        self.assertEqual(set(weg), {''})
        self.assertGreaterEqual(len(weg), len(ENTITAETEN))
        self.assertIn('pi-ager/status/temperature_avg', self.senden(m, werte))            # Werte laufen weiter


if __name__ == '__main__':
    unittest.main()
