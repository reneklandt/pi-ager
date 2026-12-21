# -*- coding: utf-8 -*-
"""Verschluesselte NAS-Sicherung: Schluessel aus dem Web-Passwort, Ver-/Entschluesseln, Ablage, Weboberflaeche"""
import io
import json
import os
import tarfile
import tempfile
import unittest
from unittest import mock

try:
    import cryptography  # noqa: F401
except ImportError:
    cryptography = None


@unittest.skipIf(cryptography is None, 'cryptography fehlt')
class VerschluesselungTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN', 'PIAGER_HARDWARE')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
            os.makedirs(os.environ['PIAGER_' + k])
        os.environ['PIAGER_HARDWARE'] = 'sim'
        from piager.werkzeuge import verschluesselung as v
        self.v = v
        self.kdf = mock.patch.dict(v.KDF, {'n': 2 ** 10})      # schnell im Test
        self.kdf.start()

    def tearDown(self):
        self.kdf.stop()
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_merken_nur_bei_neuer_passwort_version(self):
        self.assertIsNone(self.v.laden())
        self.assertTrue(self.v.merken('geheim-passwort', 1))
        self.assertEqual(os.stat(self.v.pfad()).st_mode & 0o777, 0o600)
        k = self.v.laden()
        self.assertFalse(self.v.merken('geheim-passwort', 1))           # gleiche Version: nicht neu
        self.assertEqual(self.v.laden()['schluessel'], k['schluessel'])
        self.assertTrue(self.v.merken('neues-passwort', 2))
        self.assertNotEqual(self.v.laden()['schluessel'], k['schluessel'])
        self.assertTrue(self.v.zustand()['aktiv'])

    def _verschluesselt(self, daten, pw='geheim-passwort'):
        self.v.merken(pw, 1, erzwingen=True)
        aus = io.BytesIO()
        self.v.verschluesseln(io.BytesIO(daten), aus, self.v.laden())
        return aus.getvalue()

    def test_hin_und_zurueck_grosse_datei(self):
        daten = os.urandom(3 * self.v.BLOCK + 123)
        enc = self._verschluesselt(daten)
        self.assertTrue(enc.startswith(self.v.KENNUNG))
        self.assertNotIn(daten[:64], enc)
        aus = io.BytesIO()
        self.v.entschluesseln(io.BytesIO(enc), aus, 'geheim-passwort')
        self.assertEqual(aus.getvalue(), daten)

    def test_falsches_passwort_veraendert_abgeschnitten(self):
        enc = self._verschluesselt(b'x' * 5000)
        with self.assertRaisesRegex(self.v.Fehler, 'Passwort falsch'):
            self.v.entschluesseln(io.BytesIO(enc), io.BytesIO(), 'falsch-falsch')
        kaputt = bytearray(enc)
        kaputt[-100] ^= 1
        with self.assertRaisesRegex(self.v.Fehler, 'beschädigt'):
            self.v.entschluesseln(io.BytesIO(bytes(kaputt)), io.BytesIO(), 'geheim-passwort')
        kopf = enc.split(b'\n', 2)
        with self.assertRaises(self.v.Fehler):
            self.v.entschluesseln(io.BytesIO(kopf[0] + b'\n' + kopf[1] + b'\n' + b'abc'), io.BytesIO(), 'geheim-passwort')
        with self.assertRaisesRegex(self.v.Fehler, 'Keine verschlüsselte'):
            self.v.entschluesseln(io.BytesIO(b'\x1f\x8b gzip'), io.BytesIO(), 'geheim-passwort')

    def test_kopf_ist_geschuetzt(self):
        enc = self._verschluesselt(b'daten' * 100)
        z1, z2, rest = enc.split(b'\n', 2)
        k = json.loads(z2)
        k['zeit'] += 1                                                     # Kopf veraendert: Tag passt nicht
        neu = z1 + b'\n' + json.dumps(k, separators=(',', ':')).encode() + b'\n' + rest
        with self.assertRaises(self.v.Fehler):
            self.v.entschluesseln(io.BytesIO(neu), io.BytesIO(), 'geheim-passwort')

    def test_kommandozeile(self):
        enc = self._verschluesselt(b'inhalt')
        datei = os.path.join(self.tmp.name, 'PiAgerBackup_x.tar.gz.enc')
        open(datei, 'wb').write(enc)
        with mock.patch('getpass.getpass', return_value='geheim-passwort'):
            self.assertEqual(self.v.main(['entschluesseln', datei]), 0)
        self.assertEqual(open(datei[:-4], 'rb').read(), b'inhalt')
        with mock.patch('getpass.getpass', return_value='falsch'):
            self.assertEqual(self.v.main(['entschluesseln', datei, datei + '.2']), 1)
        self.assertFalse(os.path.exists(datei + '.2') or os.path.exists(datei + '.2.tmp'))

    def test_nfs_ablage_verschluesselt_und_rotation_gemeinsam(self):
        from piager.werkzeuge import online
        self.v.merken('geheim-passwort', 1)
        quelle = os.path.join(self.tmp.name, 'q.tar.gz')
        open(quelle, 'wb').write(b'sicherung')
        mnt = os.path.join(self.tmp.name, 'mnt')
        ordner = os.path.join(mnt, 'PiAgerBackup')
        os.makedirs(ordner)
        for i in range(3):                                                 # drei alte unverschluesselte
            open(os.path.join(ordner, f'PiAgerBackup_2020-01-0{i + 1}_000000.tar.gz'), 'w').close()
        with mock.patch('subprocess.run', return_value=mock.Mock(returncode=0, stdout='', stderr='')):
            erg = online.nfs_sichern({'nfs_freigabe': 'nas:/backup', 'nfs_anzahl': 3}, lambda: quelle, mount=mnt,
                                     schluessel=self.v.laden())
        self.assertEqual(len(erg), 1)
        self.assertTrue(erg[0].endswith('.tar.gz.enc'))
        namen = sorted(os.listdir(ordner))
        self.assertEqual(len(namen), 3)                                    # aeltester unverschluesselter weg
        self.assertNotIn('PiAgerBackup_2020-01-01_000000.tar.gz', namen)
        pfad = os.path.join(ordner, erg[0])
        self.assertEqual(os.stat(pfad).st_mode & 0o777, 0o600)
        aus = io.BytesIO()
        with open(pfad, 'rb') as f:
            self.v.entschluesseln(f, aus, 'geheim-passwort')
        self.assertEqual(aus.getvalue(), b'sicherung')

    def test_sicherung_ohne_schluessel(self):
        from piager.werkzeuge import update
        from piager.web import auth
        with mock.patch.object(update, 'ETC', os.environ['PIAGER_ETC']), \
                mock.patch.object(update, 'VAR', os.environ['PIAGER_VAR']):
            auth.passwort_setzen('geheim-passwort')
            self.assertTrue(os.path.exists(self.v.pfad()))                # beim Setzen abgeleitet
            with tarfile.open(update.sichern('test')) as t:       # auch die Sicherungen auf dem Pi (1.6.9)
                namen = t.getnames()
                self.assertNotIn('etc/sicherung.key', namen)
                web = json.load(t.extractfile('etc/web.json'))
                self.assertIn('passwort', web)
                self.assertNotIn('schluessel', web)
                self.assertEqual(namen.count('etc/web.json'), 1)


@unittest.skipIf(cryptography is None, 'cryptography fehlt')
class VerschluesselungWebTest(VerschluesselungTest):
    def setUp(self):
        super().setUp()
        try:
            from piager.web import app as webapp, auth
        except ImportError:
            self.skipTest('flask fehlt')
        self.auth = auth
        auth.passwort_setzen('geheim-passwort')
        os.remove(self.v.pfad())                                           # wie vor dem Update: noch kein Schluessel
        self.c = webapp.erzeugen().test_client()

    def test_anmeldung_leitet_ab_und_seite_zeigt_zustand(self):
        self.store_nfs()
        r = self.c.post('/anmelden', data={'passwort': 'geheim-passwort'})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(os.path.exists(self.v.pfad()))
        html = self.c.get('/einstellungen/sicherung').get_data(as_text=True)
        self.assertIn('Verschlüsselt', html)
        self.assertIn('Verschlüsselte Sicherung entschlüsseln', html)
        self.assertIn('Jetzt auf NAS sichern', html)
        # NAS-Sicherung nur an einer Stelle: unter System nur der Verweis (Wunsch 21.12.2026)
        s = self.c.get('/system/updates').get_data(as_text=True)
        self.assertNotIn('Verschlüsselte Sicherung entschlüsseln', s)
        self.assertNotIn('Jetzt auf NAS sichern', s)
        self.assertIn('/einstellungen/sicherung#nas', s)

    def store_nfs(self):
        from piager.settings import store
        store.aendern({'sicherung': {'nfs_aktiv': True, 'nfs_freigabe': 'nas:/x'}})

    def test_seite_ohne_schluessel_mahnt(self):
        self.store_nfs()
        with self.c.session_transaction() as s:
            s.update(an=True, v=self.auth.sitzungs_version(), csrf='x')
        self.assertIn('Noch nicht verschlüsselt', self.c.get('/einstellungen/sicherung').get_data(as_text=True))

    def test_entschluesseln_per_upload(self):
        enc = self._verschluesselt(b'tar-inhalt')
        with self.c.session_transaction() as s:
            s.update(an=True, v=self.auth.sitzungs_version(), csrf='x')
        r = self.c.post('/system/sicherung/entschluesseln', headers={'X-CSRF': 'x'}, content_type='multipart/form-data',
                        data={'passwort': 'geheim-passwort', 'datei': (io.BytesIO(enc), 'PiAgerBackup_1.tar.gz.enc')})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, b'tar-inhalt')
        self.assertIn('PiAgerBackup_1.tar.gz', r.headers['Content-Disposition'])
        r.close()
        r = self.c.post('/system/sicherung/entschluesseln', headers={'X-CSRF': 'x'}, content_type='multipart/form-data',
                        data={'passwort': 'falsch-falsch', 'datei': (io.BytesIO(enc), 'a.tar.gz.enc')})
        self.assertEqual(r.status_code, 302)
        self.assertIn('/einstellungen/sicherung#entschluesseln', r.headers['Location'])
        self.assertIn('Passwort falsch', self.c.get('/einstellungen/sicherung').get_data(as_text=True))

    def _anmelden(self):
        with self.c.session_transaction() as s:
            s.update(an=True, v=self.auth.sitzungs_version(), csrf='x')

    def test_download_vom_pi_nur_mit_passwort_und_verschluesselt(self):
        ordner = os.path.join(os.environ['PIAGER_VAR'], 'sicherungen')
        os.makedirs(ordner, exist_ok=True)
        name = '2026-12-21_090000_test.tar.gz'
        with open(os.path.join(ordner, name), 'wb') as f:
            f.write(b'tar-inhalt-mit-zugangsdaten')
        self._anmelden()
        self.assertIn(self.c.get('/system/sicherung/' + name).status_code, (404, 405))   # kein direkter Link mehr
        r = self.c.post('/system/sicherung/laden', data={'csrf': 'x', 'name': name, 'passwort': 'falsch-falsch'})
        self.assertEqual(r.status_code, 302)
        self.assertNotIn(b'tar-inhalt', r.data)
        r = self.c.post('/system/sicherung/laden', data={'csrf': 'x', 'name': '../web.json', 'passwort': 'geheim-passwort'})
        self.assertEqual(r.status_code, 302)
        r = self.c.post('/system/sicherung/laden', data={'csrf': 'x', 'name': name, 'passwort': 'geheim-passwort'})
        self.assertEqual(r.status_code, 200)
        self.assertIn(name + '.enc', r.headers['Content-Disposition'])
        daten = r.data
        r.close()
        self.assertNotIn(b'tar-inhalt', daten)
        aus = io.BytesIO()
        self.v.entschluesseln(io.BytesIO(daten), aus, 'geheim-passwort')
        self.assertEqual(aus.getvalue(), b'tar-inhalt-mit-zugangsdaten')
        html = self.c.get('/system/updates').get_data(as_text=True)
        self.assertNotIn('/system/sicherung/' + name, html)

    def test_zip_export_nur_mit_passwort(self):
        self._anmelden()
        self.assertEqual(self.c.get('/system/export').status_code, 405)
        r = self.c.post('/system/export', data={'csrf': 'x', 'passwort': 'falsch-falsch'})
        self.assertEqual(r.status_code, 302)
        self.assertIn('#einstellungen-zip', r.headers['Location'])
        r = self.c.post('/system/export', data={'csrf': 'x', 'passwort': 'geheim-passwort'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, 'application/zip')
        r.close()


if __name__ == '__main__':
    unittest.main()
