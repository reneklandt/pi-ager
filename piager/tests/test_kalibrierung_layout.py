"""Schrank-Kalibrierung (Ablauf im Schrankmodell, Uebernahme, Rueckgaengig, Abbruch) und Layout-Auswahl"""
import json
import os
import tempfile
import unittest

from piager.core.schrankkalibrierung import stufen_lesen
from piager.tests.test_automatik import DienstBasis


class StufenTest(unittest.TestCase):
    def test_lesen(self):
        self.assertEqual(stufen_lesen('4; 12.5 °C, 16,4'), [16.0, 12.5, 4.0])
        from piager.settings import schema, store
        self.assertEqual(store.pruefe_wert(schema.feld('kalibrierung', 'stufen'), '8;16 , 12.5'), '16, 12.5, 8')
        for falsch in ('', '40', 'abc', ', '.join(str(i) for i in range(9))):
            with self.assertRaises(ValueError):
                stufen_lesen(falsch)


class KalibrierungTest(DienstBasis):
    def setUp(self):
        super().setUp()
        from piager.settings import store
        store.aendern({'sensoren': {'aussen': 'sht3x_45'},
                       'kalibrierung': {'temperaturen': 'liste', 'stufen': '10', 'zyklen': 2, 'heiztest': True}})
        self.schritte(20)

    def laufen(self, h=12):
        n = 0
        while self.d.skal.aktiv and n < h * 720:
            self.schritte(1)
            n += 1

    def test_ablauf_und_uebernahme(self):
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.assertTrue(self.d.skal.aktiv)
        gleichzeitig = []
        n = 0
        while self.d.skal.aktiv and n < 12 * 720:
            self.schritte(1)
            r = self.d.relais
            if r['kuehlen'] and (r['befeuchter'] or r['heizung']):
                gleichzeitig.append(n)
            n += 1
        self.assertEqual(gleichzeitig, [], 'Kühlen nie zusammen mit Heizen oder Befeuchten')
        erg = self.d.skal.ergebnis
        self.assertEqual(erg['status'], 'fertig')
        s = erg['stufen'][0]
        self.assertEqual(s['geraet'], 'kuehlen')                      # außen 20 °C > 10 °C
        self.assertGreaterEqual(len(s['nach_aus']), 2)
        self.assertIsNotNone(s['anfahren_min'])
        self.assertIsNotNone(erg['heiztest']['nachlauf'])
        self.assertTrue(erg['uebernommen'])
        gel = self.d.temp.gelernt
        self.assertTrue(any('kuehlen_aus' in w for w in gel.values()))
        # dauerhaft gespeichert und in der Datei
        with open(os.path.join(os.environ['PIAGER_VAR'], 'kalibrierung.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['status'], 'fertig')
        # Rueckgaengig stellt das Gelernte von vorher wieder her (hier: leer)
        self.assertTrue(self.d.skal.rueckgaengig(self.d.temp, self.d.feuchte))
        self.assertEqual(self.d.temp.gelernt, {})
        self.assertTrue(any(m['art'] == 'kalibrierung' and 'abgeschlossen' in m['text'] for m in self.d.meldungen))

    def test_stopp_unterbricht_und_abbruch(self):
        from piager.core import austausch
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.schritte(10)
        austausch.befehl_senden('stop')
        self.schritte(2)
        self.assertTrue(self.d.skal.aktiv)
        self.assertTrue(self.d.skal.pausiert)
        self.assertEqual(self.d.skal.pause_grund, 'Regelung gestoppt')
        self.assertFalse(any(self.d.relais[g] for g in ('kuehlen', 'heizung', 'befeuchter')))
        austausch.befehl_senden('start')                 # nach Stopp geht es erst auf Knopfdruck weiter
        self.schritte(2)
        self.assertTrue(self.d.skal.pausiert)
        austausch.befehl_senden('schrankkalibrierung_abbruch')
        self.schritte(1)
        self.assertFalse(self.d.skal.aktiv)
        self.assertEqual(self.d.skal.ergebnis['status'], 'abgebrochen')
        self.assertFalse(os.path.exists(os.path.join(os.environ['PIAGER_VAR'], 'kalibrierung_lauf.json')))

    def bis_stufe_fertig(self, anzahl, h=12):
        n = 0
        while self.d.skal.aktiv and len(self.d.skal.info(self.d.uhr()).get('fertige', [])) < anzahl and n < h * 720:
            self.schritte(1)
            n += 1

    def test_unterbrechen_und_fortsetzen(self):
        from piager.core import austausch
        from piager.settings import store
        store.aendern({'kalibrierung': {'stufen': '14, 10', 'heiztest': False, 'befeuchter': False}})
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.bis_stufe_fertig(1)
        self.schritte(30)                                 # mitten in Stufe 2
        austausch.befehl_senden('schrankkalibrierung_pause')
        self.schritte(1)
        info = self.d.skal.info(self.d.uhr())
        self.assertTrue(info['pausiert'])
        self.assertEqual(len(info['fertige']), 1)
        self.assertEqual(info['phase_name'], 'Unterbrochen')
        # waehrend der Pause regelt der Dienst normal (Soll 12 °C aus den Testeinstellungen o. ae.)
        self.schritte(200)
        self.assertTrue(self.d.skal.pausiert)
        austausch.befehl_senden('schrankkalibrierung_weiter')
        self.schritte(1)
        self.assertFalse(self.d.skal.pausiert)
        self.laufen()
        erg = self.d.skal.ergebnis
        self.assertEqual(erg['status'], 'fertig')
        self.assertEqual([x['soll'] for x in erg['stufen']], [14.0, 10.0])
        texte = ' | '.join(e['text'] for e in erg['protokoll'])
        for wort in ('Start (Test)', 'Unterbrochen', 'Fortgesetzt', 'Nachlauf nach Aus', 'Fertig'):
            self.assertIn(wort, texte)
        self.assertGreater(erg['pause_min'], 0)

    def test_neustart_setzt_von_selbst_fort(self):
        from piager.core import schrankkalibrierung
        from piager.settings import store
        store.aendern({'kalibrierung': {'stufen': '14, 10', 'heiztest': False, 'befeuchter': False}})
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.bis_stufe_fertig(1)
        self.schritte(20)
        neu = schrankkalibrierung.SchrankKalibrierung()       # wie nach einem Neustart des Dienstes
        self.assertTrue(neu.aktiv and neu.pausiert)
        self.assertEqual(neu.pause_grund, 'Neustart')
        self.assertEqual(len(neu.stufen_erg), 1)
        self.d.skal = neu
        self.schritte(1)
        self.assertFalse(neu.pausiert)
        self.assertEqual(neu.info(self.d.uhr())['stufe'], 2)
        self.laufen()
        self.assertEqual(neu.ergebnis['status'], 'fertig')
        self.assertEqual(len(neu.ergebnis['stufen']), 2)

    def test_temperaturen_aus_der_kennlinie(self):
        from piager.settings import store
        store.aendern({'kalibrierung': {'temperaturen': 'kennlinie'}})
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.assertEqual(self.d.skal.stufen, [22.0, 18.0, 14.0, 10.0, 6.0, 2.0])
        self.d.skal.abbrechen(self.d.uhr())

    def test_bericht(self):
        from piager.core import schrankkalibrierung as sk
        self.d._skal_starten(self.d.uhr(), self.d._letzter_stand['t'], 'Test')
        self.laufen()
        erg = self.d.skal.ergebnis
        text = sk.bericht_text(erg, '2026.x')
        self.assertIn('Schrank-Kalibrierung', text)
        self.assertIn('Nachlauf nach Aus °C', text)
        self.assertIn('Protokoll:', text)
        csv = sk.bericht_csv(erg).splitlines()
        self.assertTrue(csv[0].startswith('Temperatur °C;außen °C'))
        self.assertTrue(csv[1].startswith('10;'))
        self.assertEqual(len({z.count(';') for z in csv}), 1)    # gleich viele Spalten, auch Heiztest
        self.assertNotIn('protokoll', self.d.skal.info(self.d.uhr())['ergebnis'])   # nicht in zustand.json

    def test_kein_autostart_in_tests_und_bei_uebernahme(self):
        self.assertFalse(self.d.skal.aktiv)                         # SimHardware(manuell=True)
        from piager.settings import migrate_sqlite
        import sqlite3
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE config (id INTEGER, key TEXT, value REAL, last_change INT)')
        neu, meldungen = migrate_sqlite.einstellungen_aus(db)
        db.close()
        self.assertFalse(neu['kalibrierung']['beim_ersten_start'])


class LichtUmluftTest(DienstBasis):
    def test_licht_dauerhaft_an_und_von_hand(self):
        from piager.core import austausch
        from piager.settings import store
        self.schritte(2)
        self.assertFalse(self.d.relais['licht'])
        store.aendern({'licht': {'licht_modus': 'an'}})
        self.schritte(2)
        self.assertTrue(self.d.relais['licht'])
        austausch.befehl_senden('licht', an=False, minuten=10)
        self.schritte(2)
        self.assertFalse(self.d.relais['licht'])
        austausch.befehl_senden('licht', an=None)
        self.schritte(2)
        self.assertTrue(self.d.relais['licht'])

    def test_knopf_20s_und_webcam_licht_getrennt(self):
        from piager.core import austausch
        self.schritte(2)
        self.assertFalse(self.d.relais['licht'])
        austausch.befehl_senden('licht', an=True, sekunden=15, webcam=True)     # Webcam-Bild
        self.schritte(2)
        self.assertTrue(self.d.relais['licht'])
        self.assertNotIn('licht', self.d.handbetrieb)                          # Knopf zeigt weiter „Licht 20 s“
        austausch.befehl_senden('licht', an=True, sekunden=20)                  # Knopf
        self.schritte(2)
        self.assertTrue(self.d.handbetrieb['licht'][0])
        austausch.befehl_senden('licht', an=None)                              # zweiter Klick: sofort aus
        self.schritte(2)
        self.assertFalse(self.d.relais['licht'])
        austausch.befehl_senden('licht', an=True, sekunden=20)
        self.schritte(40)                                                       # 40 Zyklen > 20 s
        self.assertFalse(self.d.relais['licht'])

    def test_umluft_dauerhaft(self):
        from piager.settings import store
        store.aendern({'luft': {'umluft_ein': 0, 'umluft_aus': 0}})
        aus = 0
        for _ in range(300):
            self.schritte(1)
            aus += not self.d.relais['umluft']
        self.assertGreater(aus, 0)                         # nach Zeit aus: Umluft nur mit den Geraeten
        store.aendern({'luft': {'umluft_modus': 'dauernd'}})
        for _ in range(300):
            self.schritte(1)
            self.assertTrue(self.d.relais['umluft'])


class LayoutTest(unittest.TestCase):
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

    def test_einstellung_und_geraet(self):
        from piager.settings import store
        self.assertIn('data-layout="auto"', self.c.get('/system').get_data(as_text=True))
        store.aendern({'system': {'layout': 'original'}})
        self.assertIn('data-layout="original"', self.c.get('/').get_data(as_text=True))
        self.c.set_cookie('layout', 'dunkel')
        self.assertIn('data-layout="dunkel"', self.c.get('/').get_data(as_text=True))
        self.c.set_cookie('layout', '"><script>')                    # unbekannt: Einstellung gilt
        self.assertIn('data-layout="original"', self.c.get('/').get_data(as_text=True))

    def test_systemseite_mit_ergebnis(self):
        from piager.core import austausch
        erg = {'status': 'fertig', 'start': 0, 'ende': 7200, 'hysterese': 1.6, 'uebernommen': True,
               'stufen': [{'soll': 12.0, 'geraet': 'kuehlen', 'anfahren_min': 20.0, 'anfahren_rate': 0.2,
                           'nach_aus': [0.3, 0.5], 'nach_ein': [0.1], 'lauf_min': [10], 'pause_min': [25],
                           'rate_an': [0.1], 'rate_aus': [0.05], 'rh_aenderung': [-1.5], 'hysterese_ist': 2.1,
                           'bef_nachlauf': 4.2, 'ta_mittel': 20.0, 'status': 'fertig'}],
               'heiztest': {'ziel': 15.0, 'dauer_min': 10.0, 'rate': 0.3, 'nachlauf': 0.5, 'status': 'fertig'},
               'startwerte': {'temperatur': {'10': {'kuehlen_aus': 0.4}}, 'feuchte': {'bef_aus@10': 2.4}}}
        austausch.zustand_schreiben({'zeit': 0, 'schrankkalibrierung': {'aktiv': False, 'ergebnis': erg}})
        seite = self.c.get('/einstellungen/kalibrierung').get_data(as_text=True)
        self.assertIn('Schrank kalibrieren', seite)
        self.assertIn('0,40 °C', seite)                               # Mittel Nachlauf nach Aus
        self.assertIn('−1,5 %', seite)
        self.assertIn('Übernahme rückgängig', seite)
        self.assertIn('Tabelle (CSV)', seite)
        csv = self.c.get('/system/kalibrierung/bericht.csv')
        self.assertEqual(csv.status_code, 200)
        self.assertIn('12;20;', csv.get_data(as_text=True))
        txt = self.c.get('/system/kalibrierung/bericht.txt').get_data(as_text=True)
        self.assertIn('Status: fertig', txt)

    def test_systemseite_unterbrochen(self):
        from piager.core import austausch
        sk = {'aktiv': True, 'pausiert': True, 'pause_grund': 'von Hand unterbrochen', 'seit_min': 300,
              'phase': 'anfahren', 'phase_name': 'Unterbrochen', 'stufe': 2, 'stufen': 3, 'ziel': 10.0,
              'temperaturen': [14.0, 10.0, 6.0], 'fertige': [{'soll': 14.0, 'geraet': 'kuehlen', 'nach_aus': [0.2],
              'nach_ein': [0.1], 'lauf_min': [9], 'pause_min': [20], 'rate_an': [], 'rate_aus': [], 'rh_aenderung': [],
              'hysterese_ist': 1.8, 'bef_nachlauf': None, 'ta_mittel': 20.0, 'anfahren_min': 30.0,
              'anfahren_rate': 0.1, 'status': 'fertig'}],
              'protokoll': [{'zeit': 100, 'text': 'Unterbrochen: von Hand unterbrochen'}], 'protokoll_alle': 1,
              'start': 0, 'ausloeser': 'Knopf', 'hysterese': 1.6, 'ergebnis': None}
        austausch.zustand_schreiben({'zeit': 0, 'schrankkalibrierung': sk})
        seite = self.c.get('/einstellungen/kalibrierung').get_data(as_text=True)
        self.assertIn('<span class="marke-zustand warn">unterbrochen</span>', seite)
        self.assertIn('style="width: 33%"', seite)                     # Fortschrittsbalken 1 von 3
        self.assertIn('Fortsetzen', seite)
        self.assertIn('1 von 3 Temperaturen fertig', seite)
        self.assertIn('Unterbrochen: von Hand unterbrochen', seite)
        txt = self.c.get('/system/kalibrierung/bericht.txt').get_data(as_text=True)
        self.assertIn('Status: unterbrochen', txt)

    def test_lichtseite_mit_knoepfen(self):
        seite = self.c.get('/einstellungen/licht').get_data(as_text=True)
        self.assertIn('Licht und UV schalten', seite)
        self.assertIn('dauerhaft an', seite)
        self.assertIn('data-live="licht"', seite)


class BedingungTest(unittest.TestCase):
    """abhaengige Felder: gleiche Regeln wie im JavaScript (app.js)"""
    def test_regeln(self):
        from piager.settings.schema import bedingung_erfuellt as ok
        self.assertTrue(ok('', {}))
        self.assertTrue(ok('mqtt_aktiv', {'mqtt_aktiv': True}))
        self.assertFalse(ok('mqtt_aktiv', {'mqtt_aktiv': False}))
        self.assertTrue(ok('licht_modus=zyklus,uhrzeit', {'licht_modus': 'uhrzeit'}))
        self.assertFalse(ok('entfeuchten_mit!=keins', {'entfeuchten_mit': 'keins'}))
        self.assertTrue(ok('innen=mithermometer | aussen=mithermometer', {'innen': 'sht3x', 'aussen': 'mithermometer'}))
        self.assertFalse(ok('strom_pruefen & fleisch4=18,19', {'strom_pruefen': True, 'fleisch4': 1}))

    def test_jedes_feld_genau_einmal_und_bedingungen_bekannt(self):
        from piager.settings import schema
        for g in schema.GRUPPEN:
            namen = [n for _, ns, _, _ in g.abschnitte for n in ns]
            self.assertEqual(sorted(namen), sorted(f.name for f in g.felder), g.name)
            bekannt = {f.name for f in g.felder}
            for f in g.felder:
                self.assertLessEqual(schema._bedingung_namen(f.wenn), bekannt, f'{g.name}.{f.name}')
