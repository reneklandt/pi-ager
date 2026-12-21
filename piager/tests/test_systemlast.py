# -*- coding: utf-8 -*-
"""System → Gerät → Systemlast: Messung aus /proc, Verlauf, Prozessliste und API"""
import json
import os
import tempfile
import unittest

from piager.core import systemlast


class FakeProc:
    def __init__(self, wurzel):
        self.w = wurzel
        self.stat(100, 0, 50, 850, 0)
        self.datei('meminfo', 'MemTotal:  400000 kB\nMemFree: 50000 kB\nMemAvailable:  300000 kB\n'
                              'SwapTotal: 100000 kB\nSwapFree: 75000 kB\n')
        self.datei('loadavg', '0.80 0.40 0.20 1/123 4567\n')

    def datei(self, name, text):
        pfad = os.path.join(self.w, name)
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, 'w') as f:
            f.write(text)

    def stat(self, user, nice, system, idle, iowait):
        z = f'cpu  {user} {nice} {system} {idle} {iowait} 0 0 0 0 0\n'
        self.datei('stat', z + ''.join(f'cpu{i} 1 1 1 1 1 0 0 0 0 0\n' for i in range(4)) + 'intr 1\n')

    def prozess(self, pid, name, jiffies, seiten, cmd, cgroup=''):
        felder = ['S', '1'] + ['0'] * 9 + [str(jiffies), '0'] + ['0'] * 10
        self.datei(f'{pid}/stat', f'{pid} ({name}) ' + ' '.join(felder) + '\n')
        self.datei(f'{pid}/statm', f'1000 {seiten} 0 0 0 0 0\n')
        self.datei(f'{pid}/cmdline', '\x00'.join(cmd) + ('\x00' if cmd else ''))
        self.datei(f'{pid}/cgroup', cgroup)


class Uhr:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class SystemlastTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = FakeProc(os.path.join(self.tmp.name, 'proc'))
        self.uhr = Uhr()
        self.s = systemlast.Sammler(self.p.w, self.uhr, datei=os.path.join(self.tmp.name, 'last.json'))
        self.s.tick = 100

    def tearDown(self):
        self.tmp.cleanup()

    def test_lesen(self):
        self.assertEqual(systemlast.kerne(self.p.w), 4)
        self.assertEqual(systemlast.cpu_zeiten(self.p.w), (150, 1000))
        sp = systemlast.speicher(self.p.w)
        self.assertEqual((sp['gesamt'], sp['belegt'], sp['swap_belegt']), (400000, 100000, 25000))
        self.assertEqual(systemlast.lastmittel(self.p.w), [0.8, 0.4, 0.2])

    def test_verlauf(self):
        self.assertIsNone(self.s.messen()['cpu'])             # erste Messung: noch keine Differenz
        self.assertEqual(len(self.s.verlauf), 0)
        self.p.stat(400, 0, 50, 1550, 0)                       # +300 beschaeftigt von +1000
        self.uhr.t += 30
        pkt = self.s.messen()
        self.assertEqual((pkt['cpu'], pkt['ram'], pkt['last']), (30.0, 25.0, 20.0))
        d = self.s.daten(1)
        self.assertEqual(len(d['daten']), 1)
        self.assertEqual(d['kerne'], 4)
        self.assertEqual(d['aktuell']['ram_belegt'], 100000)
        self.uhr.t += 2 * 3600                                 # aelter als der Zeitraum
        self.assertEqual(self.s.daten(1)['daten'], [])

    def test_alte_punkte_fallen_weg_und_datei(self):
        self.s.verlauf.extend({'zeit': self.uhr.t - systemlast.DAUER - 60 + i, 'cpu': 1, 'ram': 1, 'last': 1} for i in range(3))
        self.s.verlauf.append({'zeit': self.uhr.t - 10, 'cpu': 5, 'ram': 6, 'last': 7})
        self.s.messen()
        self.assertEqual([p['cpu'] for p in self.s.verlauf], [5])
        self.s.sichern()
        neu = systemlast.Sammler(self.p.w, self.uhr, datei=self.s.datei)
        self.assertEqual(list(neu.verlauf), list(self.s.verlauf))

    def test_prozesse(self):
        self.p.prozess(10, 'python3', 100, 5000, ['/opt/piager/venv/bin/python', '-m', 'gunicorn', '--workers', '1'],
                       '0::/system.slice/piager-web.service\n')
        self.p.prozess(11, 'kworker/0:1', 0, 0, [])
        self.p.prozess(12, 'python3', 500, 2500, ['/usr/bin/python3', '/opt/x/skript.py'])
        self.s.top(warten=lambda s: None)                      # Ausgangsstand
        self.p.prozess(10, 'python3', 160, 5000, ['/opt/piager/venv/bin/python', '-m', 'gunicorn'],
                       '0::/system.slice/piager-web.service\n')
        self.p.prozess(12, 'python3', 520, 2500, ['/usr/bin/python3', '/opt/x/skript.py'])
        self.uhr.t += 10
        r = self.s.top(2, warten=lambda s: None)
        self.assertEqual(r['anzahl'], 3)
        a, b = r['prozesse']
        self.assertEqual((a['pid'], a['befehl'], a['dienst']), (10, 'gunicorn', 'piager-web'))
        self.assertEqual(a['cpu'], 1.5)                        # 60 Jiffies / 100 / 10 s / 4 Kerne
        self.assertEqual((b['pid'], b['befehl'], b['cpu']), (12, 'skript.py', 0.5))
        seite = os.sysconf('SC_PAGE_SIZE') // 1024
        self.assertEqual(a['ram'], 5000 * seite)
        self.assertIn('nutzer', a)

    def test_neue_pid_gleicher_nummer_zaehlt_nicht(self):
        self.p.prozess(20, 'alt', 1000, 1, ['alt'])
        self.s.top(warten=lambda s: None)
        self.p.prozess(20, 'neu', 50, 1, ['neu'])
        self.uhr.t += 5
        self.assertEqual(self.s.top(warten=lambda s: None)['prozesse'][0]['cpu'], 0)

    def test_erste_abfrage_wartet_eine_sekunde(self):
        gewartet = []
        self.s.top(warten=lambda s: (gewartet.append(s), setattr(self.uhr, 't', self.uhr.t + s)))
        self.assertEqual(gewartet, [1])


class SystemlastWebTest(unittest.TestCase):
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
        self.auth = auth

    def tearDown(self):
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_nur_angemeldet(self):
        self.assertEqual(self.c.get('/api/systemlast').status_code, 302)
        self.assertEqual(self.c.get('/api/prozesse').status_code, 302)

    def test_api_und_seite(self):
        with self.c.session_transaction() as s:
            s.update(an=True, v=self.auth.sitzungs_version(), csrf='x')
        d = json.loads(self.c.get('/api/systemlast?stunden=99').get_data(as_text=True))
        self.assertLessEqual(d['bis'] - d['von'], 24 * 3600 + 1)
        self.assertIn('ram_gesamt', d['aktuell'])
        p = json.loads(self.c.get('/api/prozesse?anzahl=3').get_data(as_text=True))
        self.assertLessEqual(len(p['prozesse']), 3)
        self.assertTrue(p['prozesse'])
        html = self.c.get('/system/last').get_data(as_text=True)
        self.assertIn('id="diagramm-last"', html)
        self.assertIn('systemlast.js', html)
        self.assertIn('Prozesse mit der meisten Last', html)
