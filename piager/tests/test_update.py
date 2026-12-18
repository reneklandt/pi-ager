# -*- coding: utf-8 -*-
"""Update-Werkzeug, Paketbau und MiThermometer-Auswertung (ohne root, ohne systemd)."""
import io
import json
import os
import struct
import tarfile
import tempfile
import unittest


class MiThermometerTest(unittest.TestCase):
    def test_adresse(self):
        from piager.core.mithermometer import adresse
        self.assertEqual(adresse('ATC_c4c134'), 'A4:C1:38:C4:C1:34')
        self.assertEqual(adresse('a4:c1:38:01:02:03'), 'A4:C1:38:01:02:03')
        self.assertIsNone(adresse('irgendwas'))

    def test_pvvx(self):
        from piager.core.mithermometer import auswerten
        mac = bytes([0x34, 0xC1, 0xC4, 0x38, 0xC1, 0xA4])          # umgekehrt
        d = mac + struct.pack('<hHHBBB', 1234, 8150, 2950, 87, 5, 0)
        w = auswerten(d)
        self.assertEqual(w['mac'], 'A4:C1:38:C4:C1:34')
        self.assertAlmostEqual(w['temperatur'], 12.34)
        self.assertAlmostEqual(w['feuchte'], 81.5)
        self.assertAlmostEqual(w['akku_v'], 2.95)
        self.assertEqual(w['akku_prozent'], 87)

    def test_atc1441_negativ(self):
        from piager.core.mithermometer import auswerten
        d = bytes([0xA4, 0xC1, 0x38, 1, 2, 3]) + struct.pack('>hBBHB', -25, 77, 90, 3000, 1)
        w = auswerten(d)
        self.assertAlmostEqual(w['temperatur'], -2.5)
        self.assertEqual(w['feuchte'], 77.0)
        self.assertIsNone(auswerten(b'\x00' * 5))

    def test_bthome(self):
        from piager.core.mithermometer import auswerten_bthome
        d = bytes([0x40, 0x00, 7, 0x01, 88]) + bytes([0x02]) + struct.pack('<h', -123) + \
            bytes([0x03]) + struct.pack('<H', 8150) + bytes([0x0C]) + struct.pack('<H', 2950)
        w = auswerten_bthome(d)
        self.assertAlmostEqual(w['temperatur'], -1.23)
        self.assertAlmostEqual(w['feuchte'], 81.5)
        self.assertAlmostEqual(w['akku_v'], 2.95)
        self.assertEqual(w['akku_prozent'], 88)
        self.assertIsNone(auswerten_bthome(bytes([0x41, 0x02, 0, 0])))     # verschluesselt
        self.assertEqual(auswerten_bthome(bytes([0x40, 0x02, 0x10, 0x00, 0x99, 1])), {'temperatur': 0.16})


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_BASIS', 'PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN',
                                                   'PIAGER_OHNE_SYSTEMD', 'PIAGER_ALTE_DB')}
        os.environ.update(PIAGER_BASIS=f'{t}/opt', PIAGER_ETC=f'{t}/etc', PIAGER_VAR=f'{t}/var', PIAGER_RUN=f'{t}/run',
                          PIAGER_OHNE_SYSTEMD='1', PIAGER_ALTE_DB=f'{t}/alt.sqlite3')
        os.makedirs(f'{t}/etc')
        with open(f'{t}/etc/settings.json', 'w') as f:
            f.write('{"betrieb": {}}')
        import importlib
        import importlib.util
        from piager.werkzeuge import update
        self.u = importlib.reload(update)
        if importlib.util.find_spec('flask') is None:          # Entwicklungsrechner ohne Flask: nur uebersetzen
            import subprocess
            self.u._probe = lambda v: subprocess.run(['python3', '-m', 'compileall', '-q', 'piager'], cwd=v, check=True)

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def paket(self, version, extra=None):
        from piager.werkzeuge import paket_bauen
        if extra is None:
            d = os.path.join(self.tmp.name, f'dist-{version}')
            alt = open(os.path.join(paket_bauen.PAKET, 'VERSION')).read()
            try:
                with open(os.path.join(paket_bauen.PAKET, 'VERSION'), 'w') as f:
                    f.write(version + '\n')
                pfad, _ = paket_bauen.bauen(d)
            finally:
                with open(os.path.join(paket_bauen.PAKET, 'VERSION'), 'w') as f:
                    f.write(alt)
            return pfad
        pfad = os.path.join(self.tmp.name, 'boese.tar.gz')
        with tarfile.open(pfad, 'w:gz') as tar:
            for name, inhalt in extra.items():
                i = tarfile.TarInfo(name)
                i.size = len(inhalt)
                tar.addfile(i, io.BytesIO(inhalt))
        return pfad

    def test_pruefen_lehnt_ab(self):
        with self.assertRaises(self.u.Fehler):
            self.u.pruefen(self.paket('x', {'a/../../boese': b'x', 'a/piager/VERSION': b'1.0'}))
        with self.assertRaises(self.u.Fehler):
            self.u.pruefen(self.paket('x', {'a/piager/nichts.py': b''}))
        with self.assertRaises(self.u.Fehler):
            self.u.pruefen(self.paket('x', {'a/piager/VERSION': b'1.0', 'b/x': b''}))

    def test_sichern_installieren_zurueck(self):
        z = self.u.sichern('test')
        with tarfile.open(z) as tar:
            namen = tar.getnames()
        self.assertIn('etc/settings.json', namen)
        self.assertIn('SICHERUNG.txt', namen)

        self.assertEqual(self.u.installieren(self.paket('2099.1.0')), '2099.1.0')
        self.assertEqual(self.u.aktuelle_version(), '2099.1.0')
        self.assertEqual(self.u.installieren(self.paket('2099.2.0')), '2099.2.0')
        self.assertEqual(self.u.aktuelle_version(), '2099.2.0')
        st = json.load(open(os.path.join(self.tmp.name, 'var', 'update', 'status.json')))
        self.assertTrue(st['ok'])
        self.assertTrue(st['sicherung'].endswith('vor-update-2099.2.0.tar.gz'))
        self.assertEqual(self.u.zurueck(), '2099.1.0')
        l = self.u.liste()
        self.assertEqual({v['version'] for v in l['versionen']}, {'2099.1.0', '2099.2.0'})
        self.assertGreaterEqual(len(l['sicherungen']), 3)
        # Sicherungen enthalten nicht sich selbst
        with tarfile.open(os.path.join(self.tmp.name, 'var', 'sicherungen', l['sicherungen'][0])) as tar:
            self.assertFalse(any(n.startswith('var/sicherungen') for n in tar.getnames()))

    def test_auftrag_sichern(self):
        d = self.u.updateverzeichnis()
        with open(os.path.join(d, 'auftrag.json'), 'w') as f:
            json.dump({'aktion': 'sichern'}, f)
        self.u.auftrag()
        self.assertFalse(os.path.exists(os.path.join(d, 'auftrag.json')))
        self.assertEqual(json.load(open(os.path.join(d, 'status.json')))['phase'], 'fertig')


    def test_nur_fuenf_sicherungen_und_loeschen(self):
        import time as _t
        sd = os.path.join(self.tmp.name, 'var', 'sicherungen')
        os.makedirs(sd, exist_ok=True)
        for i in range(7):
            open(os.path.join(sd, f'2020-01-0{i + 1}_000000_alt.tar.gz'), 'wb').close()
        self.u.sichern('test')
        l = self.u.liste()['sicherungen']
        self.assertEqual(len(l), 5)
        self.assertTrue(l[0].endswith('_test.tar.gz'))
        self.assertNotIn('2020-01-01_000000_alt.tar.gz', l)
        d = self.u.updateverzeichnis()
        weg = l[-1]
        with open(os.path.join(d, 'auftrag.json'), 'w') as f:
            json.dump({'aktion': 'sicherung_loeschen', 'name': weg}, f)
        self.u.auftrag()
        self.assertNotIn(weg, self.u.liste()['sicherungen'])
        self.assertEqual(json.load(open(os.path.join(d, 'status.json')))['phase'], 'fertig')
        with open(os.path.join(d, 'auftrag.json'), 'w') as f:      # kein Pfad ausserhalb
            json.dump({'aktion': 'sicherung_loeschen', 'name': '../../etc/passwd'}, f)
        self.u.auftrag()
        self.assertEqual(json.load(open(os.path.join(d, 'status.json')))['phase'], 'fehler')
        self.assertEqual(len(self.u.liste()['sicherungen']), 4)


if __name__ == '__main__':
    unittest.main()
