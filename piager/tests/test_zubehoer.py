# -*- coding: utf-8 -*-
"""Zubehoer: Fleischfuehler/Strom, Kuehlerueberwachung, Waagen, MQTT, Nextion, Online-Update, NFS, Migration"""
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock


class FuehlerTest(unittest.TestCase):
    def test_umrechnung_wie_original(self):
        from piager.core import fuehler
        for typ in range(1, 18):
            for t in (0, 12, 25, 70):
                self.assertAlmostEqual(fuehler.temperatur(fuehler.roh_aus_temperatur(t, typ), typ), t, delta=1.5)
        self.assertIsNone(fuehler.temperatur(10, 1))          # Fuehler fehlt
        self.assertIsNone(fuehler.temperatur(4090, 1))        # Kurzschluss
        self.assertIsNone(fuehler.temperatur(2000, 0))
        ac = [fuehler.roh_aus_strom(2.4, 18, i * 0.37) for i in range(100)]
        self.assertAlmostEqual(fuehler.strom(ac, 18), 2.4, delta=0.1)
        self.assertAlmostEqual(fuehler.strom([fuehler.roh_aus_strom(1.5, 19)] * 50, 19), 1.5, delta=0.05)

    def test_mcp3204_befehl(self):
        from piager.core import fuehler
        spi = mock.MagicMock()
        spi.xfer2.return_value = [0, 0x0A, 0xBC]
        adc = fuehler.Mcp3204.__new__(fuehler.Mcp3204)
        adc.spi, adc._lock = spi, __import__('threading').Lock()
        self.assertEqual(adc.lesen(3), 0xABC)
        spi.xfer2.assert_called_with([6, 0xC0, 0])            # Original: 4|2|((3&4)>>2), (3&3)<<6

    def test_kuehlerueberwachung(self):
        from piager.core import fuehler
        k = fuehler.KuehlerUeberwachung()
        erg = [dict((a, (akt, erneut)) for a, akt, _, erneut in k.pruefen(i * 60, True, 0.1, 1.0, 15)) for i in range(20)]
        self.assertFalse(erg[1]['kuehler_an'][0])             # erst nach drei gleichen Zustaenden
        self.assertTrue(erg[2]['kuehler_an'][0])
        self.assertFalse(any(e['kuehler_an'][1] for e in erg[:17]))
        self.assertTrue(erg[17]['kuehler_an'][1])             # nach 15 min erneut
        k = fuehler.KuehlerUeberwachung()
        for i in range(3):
            r = dict((a, akt) for a, akt, _, _ in k.pruefen(i, False, 2.0, 1.0, 15))
        self.assertTrue(r['kuehler_aus'])
        self.assertFalse(r['kuehler_an'])


class WaageTest(unittest.TestCase):
    def test_filter_wie_original(self):
        from piager.core.waage import gefiltert
        self.assertAlmostEqual(gefiltert([100, 101, 99, 100, 500, -300, 100.5]), 100.1, delta=0.5)

    def test_tara_und_kalibrieren(self):
        from piager.core import waage
        uhr = [1000.0]
        quelle = {}

        def fabrik(nr, gain):
            quelle['q'] = waage.SimQuelle(nr, lambda: uhr[0])
            return quelle['q']
        w = waage.Waage(1, fabrik, uhr=lambda: uhr[0], pause=0.01)
        w.einstellen({'aktiv': True, 'messungen': 8, 'referenz': 1, 'nullpunkt': 0, 'pause_messung': 0,
                      'startgewicht': 2500})
        try:
            self._warten(lambda: w.wert is not None)
            self.assertAlmostEqual(w.wert, 2000, delta=2)
            self.assertAlmostEqual(w.info()['verlust'], 20.0, delta=0.2)
            w.tara()
            self._warten(lambda: not w.tara_laeuft and w.wert is not None and abs(w.wert) < 5)
            self.assertAlmostEqual(w.neue_werte['nullpunkt'], 2000, delta=2)
            w.kalibrieren('start')
            self._warten(lambda: w.kal_schritt == 2)
            quelle['q'].zusatz = 1000.0                   # 500 g wiegen roh 1000 -> Referenz 2
            w.kalibrieren('gewicht', 500)
            self._warten(lambda: w.kal_schritt in (4, 5))
            self.assertEqual(w.kal_schritt, 4)
            self.assertAlmostEqual(w.neue_werte['referenz'], 2.0, delta=0.02)
            w.verlauf, w.wert = [], None                  # misst danach weiter und zeigt gleich richtig an
            self._warten(lambda: w.wert is not None)
            self.assertAlmostEqual(w.wert, 500, delta=3)
        finally:
            w.beenden()

    def _warten(self, bedingung, zeit=5):
        ende = time.time() + zeit
        while time.time() < ende:
            if bedingung():
                return
            time.sleep(0.02)
        self.fail('Bedingung nicht erreicht')


class DienstZubehoerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        from piager.core import austausch, dienst, hardware
        self.austausch = austausch
        self.d = dienst.Dienst(hardware.SimHardware(manuell=True, start_zeit=1.8e9, start_t=20))

    def tearDown(self):
        self.d.zub.beenden()
        self.tmp.cleanup()
        os.environ.pop('PIAGER_HARDWARE', None)

    def lauf(self, n=1):
        for _ in range(n):
            self.d.hw.vorspulen(5)
            self.d.zyklus()
        return self.austausch.zustand_lesen()

    def test_fuehler_strom_und_kuehlerausfall(self):
        from piager.settings import store
        store.aendern({'fuehler': {'fleisch1': 4, 'fleisch4': 18}, 'betrieb': {'modus': 0, 'soll_temperatur': 10}})
        self.austausch.befehl_senden('start')
        z = self.lauf(6)
        zb = z['zubehoer']
        self.assertAlmostEqual(zb['fleisch']['fleisch1'], self.d.hw.schrank.t_masse, delta=1.0)
        self.assertIsNone(zb['fleisch']['fleisch2'])
        self.assertTrue(z['relais']['kuehlen'])
        self.assertGreater(zb['strom'], 2.0)
        self.assertNotIn('kuehler_an', z['aktive_meldungen'])
        # Kompressor bekommt keinen Strom (Sicherung): Meldung nach drei Zyklen
        with mock.patch('piager.core.fuehler.roh_aus_strom', lambda i, typ, phase=0.0: 2048):
            z = self.lauf(4)
        self.assertIn('kuehler_an', z['aktive_meldungen'])
        self.assertLess(z['zubehoer']['strom'], 1.0)
        # Verlauf speichert die Fuehler
        from piager.core import verlauf
        daten = verlauf.Verlauf().lesen(0, 3e9)
        self.assertTrue(any(d['fleisch1'] is not None for d in daten))

    def test_sollwerte_vom_display(self):
        from piager.settings import store
        self.austausch.befehl_senden('sollwerte', soll_temperatur=8, soll_feuchte=78, modus=1)
        self.lauf()
        b = store.laden()['betrieb']
        self.assertEqual((b['soll_temperatur'], b['soll_feuchte'], b['modus']), (8, 78, 1))

    def test_schaltzustand_melden(self):
        from piager.settings import store
        store.aendern({'anbindung': {'schaltzustand_melden': True}, 'betrieb': {'modus': 0, 'soll_temperatur': 10}})
        with mock.patch.object(self.d, 'benachrichtigen') as b:
            self.lauf(2)
            self.austausch.befehl_senden('start')
            self.lauf(2)
        texte = [c.args[1] for c in b.call_args_list if c.args[0] == 'schaltzustand']
        self.assertTrue(any('kuehlen an' in t for t in texte), texte)


class MqttTest(unittest.TestCase):
    def test_themen_wie_original(self):
        from piager.core import mqtt
        z = {'laeuft': True, 'messwerte': {'t': 12.3, 'rh': 80.1, 't_aussen': None}, 'abs_innen': 8.5,
             'relais': {'kuehlen': True}, 'eingaenge': {'netz_ok': False, 'akku_ok': True, 'schalter_zu': True},
             'zubehoer': {'fleisch': {'fleisch1': 14.2}, 'waagen': {'1': {'aktiv': True, 'wert': 1234.5}, '2': {}}},
             'aktive_meldungen': ['netz']}
        n = mqtt.nachrichten(z)
        self.assertEqual(n['status_piager'], 1)
        self.assertEqual(n['temperature_avg'], 12.3)
        self.assertEqual(n['status_cooling_compressor'], 1)
        self.assertEqual(n['status_heater'], 0)
        self.assertEqual(n['temperature_meat1'], 14.2)
        self.assertEqual(n['scale1'], 1234.5)
        self.assertNotIn('scale2', n)
        self.assertEqual(n['power_monitor_state'], 'powerfail')
        self.assertEqual(n['event'], 'netz')
        client = mock.MagicMock()
        m = mqtt.Mqtt()
        m.einst = {'broker': 'b', 'port': 1883, 'benutzer': 'u', 'passwort': 'p', 'praefix': 'pi-ager'}
        m.senden({'temperature_avg': 12.3, 'x': None}, client_fabrik=lambda: client)
        client.username_pw_set.assert_called_with('u', 'p')
        client.publish.assert_any_call('pi-ager/status/temperature_avg', '12.3', qos=0, retain=False)


class NextionTest(unittest.TestCase):
    class Seriell:
        def __init__(self):
            self.geschrieben = []
            self.eingang = []

        def write(self, b):
            self.geschrieben.append(b)
            if b.startswith(b'get btn_piager.val'):
                self.eingang.append(b'\x71\x00\x00\x00\x00\xff\xff\xff')

        def read(self, n):
            time.sleep(0.01)
            return self.eingang.pop(0) if self.eingang else b''

        def close(self):
            pass

    def test_seiten_und_tasten(self):
        from piager.core import nextion
        s = self.Seriell()
        v = nextion.Verbindung(seriell=s)
        befehle = []
        z = {'zeit': time.time(), 'laeuft': True, 'messwerte': {'t': 12.34, 'rh': 81, 'soll_t': 12, 'soll_rh': 80},
             'abs_innen': 8.7, 'relais': {'kuehlen': True}}
        e = {'anbindung': {'display_typ': 3}, 'betrieb': {'soll_temperatur': 12, 'soll_feuchte': 80, 'modus': 4}}
        d = nextion.Display(v, befehl=lambda n, **w: befehle.append((n, w)), zustand=lambda: z, einstellungen=lambda: e)
        d.netzwerk = lambda: ('WLAN', '10.0.0.2')
        d.start()
        d.aktualisieren()
        text = b''.join(s.geschrieben)
        self.assertIn(b'txt_temp.txt="12.3"\xff\xff\xff', text)
        self.assertIn(b'values.displ_version.txt="NX3224T028"', text)
        s.geschrieben.clear()
        s.eingang.append(b'\x65\x01\x07\x01\xff\xff\xff')         # Seite 1, Menue
        time.sleep(0.1)
        d.ereignisse()
        self.assertIn(b'page 2\xff\xff\xff', s.geschrieben)
        d.tippen(2, 2)
        d.aktualisieren()
        self.assertIn(b'led_compressor.pic=47\xff\xff\xff', b''.join(s.geschrieben))
        d.tippen(1, 8)                                             # Licht
        self.assertEqual(befehle[-1], ('licht', {'an': True, 'minuten': 10}))
        d.tippen(17, 5)                                            # Start/Stopp-Knopf steht auf 0
        self.assertEqual(befehle[-1], ('stop', {}))
        d.tippen(2, 7)                                             # Thema wechseln
        self.assertEqual(d.thema, 'steak')
        self.assertEqual(d.seite, 10)
        v.schliessen()


class OnlineTest(unittest.TestCase):
    def test_versionen(self):
        from piager.werkzeuge import online
        self.assertEqual(online.anzeige('4.1.3-mod-1.0'), '4.1.3-mod 1.0')
        self.assertTrue(online.neuer('4.1.3-mod-1.1', '4.1.3-mod-1.0'))
        self.assertTrue(online.neuer('4.1.3-mod-1.0', '2026.12.6-MOD'))
        self.assertFalse(online.neuer('4.1.3-mod-1.0', '4.1.3-mod-1.0'))
        self.assertTrue(online.neuer('4.1.4-mod-1.0', '4.1.3-mod-2.3'))

    def _antworten(self, paket, summe_ok=True):
        rel = [{'tag_name': 'v4.1.3-mod-1.0', 'name': '4.1.3-mod 1.0', 'published_at': '2026-12-12T10:00:00Z',
                'body': 'neu', 'assets': [{'id': 1, 'name': 'pi-ager-4.1.3-mod-1.0.tar.gz', 'size': len(paket)},
                                          {'id': 2, 'name': 'SHA256SUMS'}]},
               {'tag_name': 'alt', 'assets': [{'id': 3, 'name': 'pi-ager-neu-2026.12.6-MOD.tar.gz'}]}]
        summe = hashlib.sha256(paket if summe_ok else b'x').hexdigest()
        gesehen = []

        def oeffnen(req, timeout=None):
            gesehen.append((req.full_url, req.unredirected_hdrs.get('Authorization')))
            if req.full_url.endswith('/releases?per_page=10'):
                return io.BytesIO(json.dumps(rel).encode())
            if req.full_url.endswith('/assets/2'):
                return io.BytesIO(f'{summe}  pi-ager-4.1.3-mod-1.0.tar.gz\n'.encode())
            if req.full_url.endswith('/assets/1'):
                return io.BytesIO(paket)
            raise AssertionError(req.full_url)
        return oeffnen, gesehen

    def test_suchen_und_laden(self):
        from piager.werkzeuge import online
        oeffnen, gesehen = self._antworten(b'PAKET' * 1000)
        with mock.patch('urllib.request.OpenerDirector.open', side_effect=lambda req, timeout=None: oeffnen(req)):
            info = online.suchen('reneklandt/pi-ager', 'geheim')
            self.assertEqual(info['version'], '4.1.3-mod-1.0')
            with tempfile.TemporaryDirectory() as t:
                pfad, v = online.laden('reneklandt/pi-ager', 'geheim', t)
                self.assertEqual(open(pfad, 'rb').read(), b'PAKET' * 1000)
        self.assertTrue(all(a == 'Bearer geheim' for _, a in gesehen))
        self.assertTrue(all('geheim' not in u for u, _ in gesehen))     # Token nie in der Adresse

    def test_falsche_pruefsumme(self):
        from piager.werkzeuge import online
        oeffnen, _ = self._antworten(b'PAKET', summe_ok=False)
        with mock.patch('urllib.request.OpenerDirector.open', side_effect=lambda req, timeout=None: oeffnen(req)):
            with tempfile.TemporaryDirectory() as t:
                with self.assertRaisesRegex(online.Fehler, 'Prüfsumme'):
                    online.laden('reneklandt/pi-ager', None, t)
                self.assertEqual(os.listdir(t), [])

    def test_weiterleitung_ohne_token(self):
        import urllib.request
        from piager.werkzeuge import online
        h = online._OhneAuthWeiter()
        req = urllib.request.Request('https://api.github.com/x')
        req.add_unredirected_header('Authorization', 'Bearer geheim')
        neu = h.redirect_request(req, None, 302, 'Found', {}, 'https://objects.githubusercontent.com/y?sig=1')
        self.assertNotIn('Authorization', neu.headers)
        self.assertNotIn('Authorization', neu.unredirected_hdrs)
        with self.assertRaises(online.Fehler):
            online._anfrage('https://example.org/x')

    def test_nfs_zeitplan_und_pruefung(self):
        from piager.werkzeuge import online
        e = {'nfs_aktiv': True, 'nfs_uhrzeit': '03:15'}
        lt = time.localtime()
        heute = lambda h, m: time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
        self.assertFalse(online.nfs_faellig(e, heute(3, 0)))
        self.assertTrue(online.nfs_faellig(e, heute(3, 16)))
        self.assertFalse(online.nfs_faellig(e, heute(3, 30), letzte=heute(3, 16)))
        self.assertTrue(online.nfs_faellig(e, heute(3, 30), letzte=heute(3, 15) - 86400))
        self.assertFalse(online.nfs_faellig(dict(e, nfs_aktiv=False), heute(4, 0)))
        for falsch in ('nas:/x; rm -rf /', 'nur-text', '$(id):/a'):
            with self.assertRaises(online.Fehler):
                online.nfs_sichern({'nfs_freigabe': falsch}, lambda: None)

    def test_nfs_sichern_rotiert(self):
        from piager.werkzeuge import online
        with tempfile.TemporaryDirectory() as t:
            quelle = os.path.join(t, 'q.tar.gz')
            open(quelle, 'wb').write(b'daten')
            mnt = os.path.join(t, 'mnt')
            os.makedirs(os.path.join(mnt, 'PiAgerBackup'))
            for i in range(4):
                open(os.path.join(mnt, 'PiAgerBackup', f'PiAgerBackup_2020-01-0{i + 1}_000000.tar.gz'), 'w').close()
            aufrufe = []
            with mock.patch('subprocess.run', side_effect=lambda a, **k: aufrufe.append(a) or
                            mock.Mock(returncode=0, stdout='', stderr='')):
                erg = online.nfs_sichern({'nfs_freigabe': 'nas:/backup', 'nfs_anzahl': 3}, lambda: quelle, mount=mnt)
            self.assertEqual(aufrufe[0][:4], ['mount', '-t', 'nfs', '-o'])
            self.assertIn('nfsvers=4', aufrufe[0][4])
            self.assertEqual(len(erg), 2)
            self.assertIn('unverschlüsselt', erg[1])           # ohne Schluessel: Hinweis, Datei nur 600
            self.assertEqual(len(os.listdir(os.path.join(mnt, 'PiAgerBackup'))), 3)
            self.assertEqual(os.stat(os.path.join(mnt, 'PiAgerBackup', erg[0])).st_mode & 0o777, 0o600)
            self.assertIn(['umount', mnt], aufrufe)

    def test_nfs_zeitueberschreitung_dann_version3(self):
        import subprocess
        from piager.werkzeuge import online
        with tempfile.TemporaryDirectory() as t:
            quelle = os.path.join(t, 'q.tar.gz')
            open(quelle, 'wb').write(b'daten')
            aufrufe = []

            def run(a, **k):
                aufrufe.append(a)
                if a[0] == 'mount' and 'nfsvers=4' in a[4]:
                    raise subprocess.TimeoutExpired(a, 45)
                return mock.Mock(returncode=0, stdout='', stderr='')
            with mock.patch('subprocess.run', side_effect=run):
                online.nfs_sichern({'nfs_freigabe': 'nas:/backup'}, lambda: quelle, mount=os.path.join(t, 'm'))
            self.assertIn('nfsvers=3', [a for a in aufrufe if a[0] == 'mount'][1][4])
            with mock.patch('subprocess.run', side_effect=subprocess.TimeoutExpired('mount', 45)):
                with self.assertRaisesRegex(online.Fehler, 'Firewall'):
                    online.nfs_sichern({'nfs_freigabe': 'nas:/backup'}, lambda: quelle, mount=os.path.join(t, 'n'))


class MigrationTest(unittest.TestCase):
    def test_zubehoer_aus_dem_original(self):
        from piager.settings import migrate_sqlite
        with tempfile.TemporaryDirectory() as t:
            db = sqlite3.connect(os.path.join(t, 'a.sqlite3'))
            db.executescript('''
              CREATE TABLE config (id INTEGER, key TEXT, value REAL, last_change INTEGER);
              INSERT INTO config VALUES (1, 'meat1_sensortype', 4, 0), (2, 'meat4_sensortype', 18, 0),
                                        (3, 'take_off_weight_scale1', 2500, 0), (4, 'tft_display_type', 3, 0);
              CREATE TABLE config_current_check (id INTEGER, current_check_active INTEGER, current_threshold REAL,
                                                 repeat_event_cycle INTEGER);
              INSERT INTO config_current_check VALUES (1, 1, 1.5, 20);
              CREATE TABLE scale1_settings (id INTEGER, key TEXT, value REAL, last_change INTEGER);
              INSERT INTO scale1_settings VALUES (1, 'referenceunit', 212.5, 0), (2, 'offset', 535.1, 0),
                                                 (3, 'samples', 20, 0), (4, 'gain', 128, 0);
              CREATE TABLE current_values (id INTEGER, key TEXT, value REAL, last_change INTEGER);
              INSERT INTO current_values VALUES (1, 'status_scale1', 1, 0);
              CREATE TABLE config_mqtt (id INTEGER, broker_address TEXT, port INTEGER, username TEXT, password TEXT,
                                        mqtt_active INTEGER);
              INSERT INTO config_mqtt VALUES (1, 'broker.lan', 1884, 'ha', 'pw', 1);
              CREATE TABLE config_nfs_backup (id INTEGER, nfsvol TEXT, number_of_backups INTEGER, backup_name TEXT,
                                              nfsopt TEXT, active INTEGER);
              INSERT INTO config_nfs_backup VALUES (1, 'nas:/backup', 5, 'PiAgerBackup', 'soft,nosuid,nodev', 1);
            ''')
            neu, _ = migrate_sqlite.einstellungen_aus(db)
        self.assertEqual(neu['fuehler']['fleisch1'], 4)
        self.assertEqual(neu['fuehler']['fleisch4'], 18)
        self.assertEqual(neu['fuehler']['strom_schwelle'], 1.5)
        self.assertEqual(neu['fuehler']['strom_wiederholen'], 20)
        self.assertEqual(neu['waagen']['waage1_referenz'], 212.5)
        self.assertEqual(neu['waagen']['waage1_nullpunkt'], 535.1)
        self.assertEqual(neu['waagen']['waage1_startgewicht'], 2500)
        self.assertTrue(neu['waagen']['waage1_aktiv'])
        self.assertEqual(neu['anbindung']['mqtt_broker'], 'broker.lan')
        self.assertEqual(neu['anbindung']['mqtt_port'], 1884)
        self.assertEqual(neu['anbindung']['display_typ'], 3)
        self.assertEqual(neu['sicherung']['nfs_freigabe'], 'nas:/backup')
        self.assertEqual(neu['sicherung']['nfs_anzahl'], 5)
        self.assertTrue(neu['sicherung']['nfs_aktiv'])
        from piager.settings import store
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.dict(os.environ, {'PIAGER_ETC': t}):
                store.aendern(neu)                                   # alles gueltig
                self.assertEqual(store.laden()['anbindung']['mqtt_passwort'], 'pw')


if __name__ == '__main__':
    unittest.main()


class WebZubehoerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN', 'PIAGER_HARDWARE')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        try:
            from piager.web import app as webapp, auth
        except ImportError:
            self.skipTest('flask fehlt')
        auth.passwort_setzen('testpasswort123')
        self.c = webapp.erzeugen().test_client()
        with self.c.session_transaction() as s:
            s.update(an=True, v=auth.sitzungs_version(), csrf='x')

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_seiten_mit_zubehoer(self):
        from piager.core import austausch
        from piager.settings import store
        store.aendern({'fuehler': {'fleisch1': 4, 'fleisch4': 18}, 'waagen': {'waage1_aktiv': True},
                       'anbindung': {'webcam_aktiv': True, 'mqtt_aktiv': True, 'mqtt_broker': 'b'},
                       'sicherung': {'nfs_aktiv': True, 'nfs_freigabe': 'nas:/x'}})
        austausch.zustand_schreiben({'zeit': time.time(), 'zubehoer': {
            'fleisch': {'fleisch1': 14.5}, 'strom': 2.3,
            'waagen': {'1': {'aktiv': True, 'wert': 1800.0, 'verlust': 10.0, 'kalibrierung': 2,
                             'kalibrierung_text': 'Gewicht auflegen'}}, 'mqtt': {'verbunden': True}}})
        h = self.c.get('/').get_data(as_text=True)
        self.assertIn('data-z="fleisch1"', h)
        self.assertIn('data-z="strom"', h)
        self.assertIn('data-z="waage1"', h)
        self.assertIn('/webcam.jpg', h)
        self.assertNotIn('data-z="fleisch2"', h)
        self.assertIn('Gewicht liegt auf', self.c.get('/einstellungen/waagen').get_data(as_text=True))
        s = self.c.get('/system/updates').get_data(as_text=True)
        self.assertIn('Nach Updates suchen', s) if os.access(os.path.join(os.environ['PIAGER_VAR'], 'update'), os.W_OK) \
            else self.assertIn('Update', s)
        self.assertIn('/einstellungen/sicherung#nas', s)
        self.assertIn('nas:/x', self.c.get('/einstellungen/sicherung').get_data(as_text=True))
        # nur ein Sicherungspunkt (Wunsch 18.12.2026)
        self.assertLessEqual(s.count('Jetzt sichern'), 1)
        self.assertNotIn('Einstellungen sichern', s)
        self.assertNotIn('Jetzt auf NAS sichern', s)
        from piager.web.app import VERSION
        from piager.werkzeuge import online
        self.assertIn(online.anzeige(VERSION), s)
        self.assertIn('id="diagramm-fl"', self.c.get('/diagramme').get_data(as_text=True))
        r = self.c.get('/webcam.jpg')
        self.assertEqual(r.status_code, 200)
        self.assertIn('svg', r.mimetype)
        u = self.c.get('/ueber').get_data(as_text=True)
        for text in ('github.com/Tronje-the-Falconer/Pi-Ager', 'reifeschranksteuerung-per-raspberry-pi-tutorial.231649',
                     'members/tommy_j.54659', 'members/svn.112183', 'GPL', 'kommerzielle'):
            self.assertIn(text, u)
        for g in ('fuehler', 'waagen', 'mqtt', 'webcam', 'display', 'sicherung'):
            self.assertEqual(self.c.get(f'/einstellungen/{g}').status_code, 200)
        self.assertNotIn('"pw"', self.c.get('/einstellungen/mqtt').get_data(as_text=True))
        self.assertEqual(self.c.get('/einstellungen/anbindung').status_code, 302)       # bis 1.7 eine Seite

    def test_csv_mit_fuehlern(self):
        from piager.core import verlauf
        verlauf.Verlauf().speichern(time.time() - 60, {'t': 12, 'fleisch1': 14.25, 'waage1': 1800.5}, {})
        t = self.c.get('/diagramme/csv?stunden=1').get_data(as_text=True)
        self.assertIn('Fühler 1 °C', t)
        self.assertIn('14,25', t)
        self.assertIn('1800,50', t)

    def test_update_suchen(self):
        from piager.werkzeuge import online
        with mock.patch.object(online, 'suchen', return_value={'version': '4.1.3-mod-9.1', 'anzeige': '4.1.3-mod 9.1',
                                                               'datum': '2026-12-20T00:00:00Z', 'notiz': 'x'}):
            r = self.c.post('/system/update/suchen', headers={'X-CSRF': 'x'}, data={'csrf': 'x'})
        self.assertEqual(r.status_code, 302)
        s = self.c.get('/system').get_data(as_text=True)
        self.assertIn('Neue Version 4.1.3-mod 9.1 verfügbar', s)


class FaviconTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN', 'PIAGER_HARDWARE')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        os.environ['PIAGER_HARDWARE'] = 'sim'
        try:
            from piager.web import app as webapp, auth
        except ImportError:
            self.skipTest('flask fehlt')
        auth.passwort_setzen('testpasswort123')
        self.c = webapp.erzeugen().test_client()

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_favicon_ohne_anmeldung(self):
        r = self.c.get('/favicon.ico')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data.startswith(b'\x00\x00\x01\x00'))
        r.close()
        for n in ('icon-192.png', 'apple-touch-icon.png', 'icon-32.png'):
            r = self.c.get('/static/icon/' + n)
            self.assertEqual(r.status_code, 200, n)
            self.assertTrue(r.data.startswith(b'\x89PNG'), n)
            r.close()

    def test_anmeldeseite_verweist_auf_icon(self):
        html = self.c.get('/anmelden').get_data(as_text=True)
        self.assertIn('/static/icon/favicon.ico', html)
        self.assertIn('apple-touch-icon', html)
        self.assertNotIn('href="data:,"', html)
