"""Benachrichtigungen wie im Original: Zuordnung je Ereignis, Versand, Summer, Schutz der Zugangsdaten"""
import os
import tempfile
import unittest
from unittest import mock

from piager.core import benachrichtigung as bn


def einst(**ereignisse):
    e = {'benachrichtigung': {'ereignisse': bn.pruefen_ereignisse(ereignisse), 'behoben_senden': True,
                              '_test_sammeln': True}}
    return e


class BoteTest(unittest.TestCase):
    def setUp(self):
        self.t = [1000.0]
        self.bote = bn.Bote(uhr=lambda: self.t[0], sofort=True)

    def test_kanaele_je_ereignis(self):
        e = einst(netz={'email': True, 'telegram': True})
        self.bote.melden(e, 'netz', 'Netzausfall')
        self.assertEqual([k for k, _, _ in self.bote.gesendet], ['email', 'telegram', 'gotify'])   # Gotify vorbelegt
        self.assertIn('Netzausfall', self.bote.gesendet[0][1])
        self.bote.melden(einst(akku={'gotify': False}), 'akku', 'USV-Akku leer')   # keine Kanaele angekreuzt
        self.assertEqual(len(self.bote.gesendet), 3)

    def test_behoben_und_sperre(self):
        e = einst(netz={'pushover': True, 'gotify': False})
        self.bote.melden(e, 'netz', 'x')
        self.bote.melden(e, 'netz', 'x')                      # innerhalb 60 s: nicht doppelt
        self.bote.melden(e, 'netz', '', behoben=True)
        self.assertEqual(len(self.bote.gesendet), 2)
        self.assertIn('behoben', self.bote.gesendet[1][1])
        e['benachrichtigung']['behoben_senden'] = False
        self.t[0] += 120
        self.bote.melden(e, 'netz', '', behoben=True)
        self.assertEqual(len(self.bote.gesendet), 2)

    def test_summermuster(self):
        e = einst(tuer={'summer': 'kurz'})
        self.assertEqual(self.bote.melden(e, 'tuer', 'Tür offen'), 'kurz')
        self.assertEqual(self.bote.melden(einst(), 'temp_max', 'x'), 'dauernd')   # Standard wie bisher

    def test_ohne_zugangsdaten_still(self):
        # Gotify ist fuer netz vorbelegt, aber ohne Server: kein Versuch, kein Fehlerstatus
        b = {'ereignisse': bn.pruefen_ereignisse({}), 'behoben_senden': True}
        with mock.patch.object(bn, '_json_post') as p:
            self.bote.melden({'benachrichtigung': b}, 'netz', 'Netzausfall')
            p.assert_not_called()
        self.assertNotIn('gotify', self.bote.status)

    def test_fehler_stoert_nicht(self):
        b = {'email_server': '', 'email_empfaenger': ''}
        self.bote._ausfuehren(b, ['email'], 'Betreff', 'Text')
        self.assertFalse(self.bote.status['email']['ok'])


    def test_monitor64_zustand_und_herzschlag(self):
        e = einst(temp_max={'monitor64': True}, sensor_aussen={'monitor64': False})
        e['benachrichtigung'].update(monitor64_url='http://n/api/push/x', monitor64_herzschlag=5)
        m64 = lambda: [g for g in self.bote.gesendet if g[0] == 'monitor64']
        self.bote.herzschlag(e, 'Regelung läuft')
        self.assertEqual(m64()[-1][1:], ('up', 'Regelung läuft'))
        self.t[0] += 10
        self.bote.herzschlag(e, 'Regelung läuft')            # nichts geaendert, Herzschlag noch nicht faellig
        self.assertEqual(len(m64()), 1)
        self.bote.melden(e, 'sensor_aussen', 'weg')            # nicht angekreuzt: kein down
        self.bote.melden(e, 'temp_max', '27 °C')
        self.t[0] += 3
        self.bote.herzschlag(e, 'x')
        self.assertEqual(m64()[-1][1], 'down')
        self.assertIn('27 °C', m64()[-1][2])
        self.assertNotIn('weg', m64()[-1][2])
        self.bote.melden(e, 'temp_max', '', behoben=True)
        self.t[0] += 3
        self.bote.herzschlag(e, 'ok')
        self.assertEqual(m64()[-1][1:], ('up', 'ok'))
        self.t[0] += 301
        self.bote.herzschlag(e, 'ok')                          # Herzschlag nach 5 min
        self.assertEqual(len(m64()), 4)

    def test_monitor64_info_ereignis_ohne_zustand(self):
        z = bn.pruefen_ereignisse({'start': {'monitor64': True}})
        self.assertFalse(z['start']['monitor64'])

    def test_gotify_prioritaet_und_token_im_kopf(self):
        b = {'ereignisse': bn.pruefen_ereignisse({'netz': {'gotify': True}}), 'gotify_url': 'https://g/',
             'gotify_token': 'T'}
        with mock.patch.object(bn, '_json_post', return_value={'id': 1}) as p:
            self.bote.melden({'benachrichtigung': b}, 'netz', 'aus')
            self.assertEqual(p.call_args[0][0], 'https://g/message')
            self.assertEqual(p.call_args[0][1]['priority'], 8)
            self.assertEqual(p.call_args[0][2], {'X-Gotify-Key': 'T'})
            self.t[0] += 100
            self.bote.melden({'benachrichtigung': b}, 'netz', '', behoben=True)
            self.assertEqual(p.call_args[0][1]['priority'], 5)


class VersandTest(unittest.TestCase):
    def test_monitor64_token_nicht_im_fehler(self):
        with mock.patch('urllib.request.urlopen', side_effect=OSError('http://n/api/push/GEHEIM?status=up')):
            f = bn.test_senden({'monitor64_url': 'http://n/api/push/GEHEIM'}, 'monitor64')
        self.assertNotIn('GEHEIM', f)

    def test_monitor64_adresse(self):
        antwort = mock.MagicMock()
        antwort.__enter__.return_value.read.return_value = b'{"status": "ok"}'
        with mock.patch('urllib.request.urlopen', return_value=antwort) as u:
            bn.monitor64_senden({'monitor64_url': 'http://n/api/push/x'}, 'down', 'Temperatur zu hoch')
        self.assertEqual(u.call_args[0][0].full_url, 'http://n/api/push/x?status=down&msg=Temperatur+zu+hoch')

    def test_email_587_starttls(self):
        with mock.patch('smtplib.SMTP') as smtp:
            bn.email_senden({'email_server': 'mail.example', 'email_port': 587, 'email_benutzer': 'u',
                             'email_passwort': 'p', 'email_empfaenger': 'a@example, b@example'}, 'B', 'T')
            s = smtp.return_value
            s.starttls.assert_called_once()
            s.login.assert_called_once_with('u', 'p')
            self.assertEqual(s.send_message.call_args[0][0]['To'], 'a@example, b@example')

    def test_telegram_token_nicht_im_fehler(self):
        with mock.patch('urllib.request.urlopen', side_effect=OSError('https://api.telegram.org/botGEHEIM/x')):
            f = bn.test_senden({'telegram_token': 'GEHEIM', 'telegram_chat': '1'}, 'telegram')
        self.assertNotIn('GEHEIM', f)

    def test_pushover(self):
        antwort = mock.MagicMock()
        antwort.__enter__.return_value.read.return_value = b'{"status": 1}'
        with mock.patch('urllib.request.urlopen', return_value=antwort) as u:
            bn.pushover_senden({'pushover_benutzer': 'u', 'pushover_token': 't'}, 'B', 'T')
            self.assertIn(b'token=t', u.call_args[0][0].data)


class SummerTest(unittest.TestCase):
    def test_muster_und_dauerton(self):
        hw = mock.MagicMock()
        s = bn.Summer(hw)
        s.dauernd(True)
        hw.summer.assert_called_with(True)
        s.dauernd(False)
        warte = []
        with mock.patch('threading.Thread') as th:
            s.muster('lang', warten=warte.append)
            th.call_args[1]['target']()
        self.assertEqual(warte, [3.0] * 6)
        hw.summer.assert_called_with(False)


class UebernahmeTest(unittest.TestCase):
    def test_aus_alter_datenbank(self):
        import sqlite3
        from piager.settings import migrate_sqlite, store
        db = sqlite3.connect(':memory:')
        db.executescript("""
            CREATE TABLE config (id INTEGER PRIMARY KEY, key TEXT, value TEXT);
            CREATE TABLE config_messenger_event (id INTEGER, event TEXT, "e-mail" INT, pushover INT, telegram INT,
                alarm TEXT, event_text TEXT, active INT);
            INSERT INTO config_messenger_event VALUES (1, 'powerfail', 1, 0, 1, 'short', '', 1),
                                                      (2, 'switch_on', 1, 1, 1, '', '', 0);
            CREATE TABLE config_email_server (id INTEGER, server TEXT, user TEXT, password TEXT, port INT);
            INSERT INTO config_email_server VALUES (1, 'smtp.example', 'u@example', 'gAAAAABverschluesselt', 465);
            CREATE TABLE config_email_recipient (id INTEGER, to_mail TEXT, active INT);
            INSERT INTO config_email_recipient VALUES (1, 'a@example', 1), (2, 'b@example', 0);
            CREATE TABLE config_telegram (id INTEGER, bot_token TEXT, bot_chatID TEXT, active INT);
            INSERT INTO config_telegram VALUES (1, 'tok', '42', 1);
        """)
        neu, meldungen = migrate_sqlite.einstellungen_aus(db)
        b = store.bereinigen(neu)['benachrichtigung']
        self.assertTrue(b['ereignisse']['netz']['email'] and b['ereignisse']['netz']['telegram'])
        self.assertEqual(b['ereignisse']['netz']['summer'], 'kurz')
        self.assertFalse(b['ereignisse']['schalter']['email'])          # inaktive Zeile
        self.assertEqual((b['email_server'], b['email_port'], b['email_empfaenger']), ('smtp.example', 465, 'a@example'))
        self.assertEqual((b['telegram_token'], b['telegram_chat']), ('tok', '42'))
        self.assertTrue(any('Passwort' in m for m in meldungen))         # ohne Schluesseldatei


class WebTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ('PIAGER_ETC', 'PIAGER_VAR', 'PIAGER_RUN')}
        for k in ('ETC', 'VAR', 'RUN'):
            os.environ['PIAGER_' + k] = os.path.join(self.tmp.name, k.lower())
        try:
            from piager.web import app as webapp, auth
        except ImportError:
            self.skipTest('flask fehlt')
        auth.passwort_setzen('testpasswort123')
        self.app = webapp.erzeugen()
        self.c = self.app.test_client()
        with self.c.session_transaction() as s:
            s.update(an=True, v=auth.sitzungs_version(), csrf='x')

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_geheimnis_bleibt_und_wird_nie_angezeigt(self):
        from piager.settings import store
        store.aendern({'benachrichtigung': {'email_passwort': 'S3cret!'}})
        seite = self.c.get('/einstellungen/benachrichtigung').get_data(as_text=True)
        self.assertNotIn('S3cret!', seite)
        self.assertIn('gespeichert', seite)
        r = self.c.post('/einstellungen/benachrichtigung', data={'csrf': 'x', 'email_port': '465',
                                                                 'ereignisse__netz__email': 'on',
                                                                 'ereignisse__netz__summer': 'kurz'})
        self.assertEqual(r.status_code, 302)
        b = store.laden()['benachrichtigung']
        self.assertEqual(b['email_passwort'], 'S3cret!')
        self.assertEqual(b['email_port'], 465)
        self.assertTrue(b['ereignisse']['netz']['email'])
        self.assertEqual(b['ereignisse']['netz']['summer'], 'kurz')


if __name__ == '__main__':
    unittest.main()
