# -*- coding: utf-8 -*-
"""Englische Oberflaeche: keine deutschen Texte, Muster, JSON, JavaScript-Texte, Benachrichtigungen"""
import json
import unittest

try:
    import flask  # noqa: F401
except ImportError:
    flask = None


class SpracheText(unittest.TestCase):
    def test_genau_und_muster(self):
        from piager.web import sprache
        self.assertEqual(sprache.text('Speichern', 'en'), 'Save')
        self.assertEqual(sprache.text('  Speichern ', 'en'), '  Save ')
        self.assertEqual(sprache.text('1 bis 30 %', 'en'), '1 to 30 %')
        self.assertEqual(sprache.text('Abtauen: E-Mail', 'en'), 'Defrost: E-mail')
        t = sprache.text('Abweichung von der Reifetabelle: 17,8 °C / 86 % statt 18 °C / 90 %', 'en')
        self.assertEqual(sprache.zahl(t, 'en'), 'Deviation from the curing schedule: 17.8 °C / 86 % instead of 18 °C / 90 %')
        self.assertEqual(sprache.text('Speichern', 'de'), 'Speichern')
        self.assertEqual(sprache.text('völlig unbekannter Satz', 'en'), 'völlig unbekannter Satz')

    def test_seite(self):
        from piager.web import sprache
        h = ('<html lang="de"><p title="Hilfe">Speichern <b>18,5</b></p><script>var a = "Speichern";</script>'
             '<pre>Speichern</pre></html>')
        e = sprache.seite(h, 'en')
        self.assertIn('lang="en"', e)
        self.assertIn('title="Help"', e)
        self.assertIn('<p title="Help">Save <b>18.5</b></p>', e)
        self.assertIn('var a = "Speichern"', e)          # Skripte bleiben unveraendert
        self.assertIn('<pre>Speichern</pre>', e)          # Protokolle auch
        self.assertEqual(sprache.seite(h, 'de'), h)

    def test_waehlen(self):
        from piager.web import sprache
        self.assertEqual(sprache.waehlen('en', 'de', None), 'en')
        self.assertEqual(sprache.waehlen('', 'de', None), 'de')
        self.assertEqual(sprache.waehlen('', 'auto', None), 'de')

    def test_js_platzhalter_vollstaendig(self):
        """jeder JS-Text behaelt seine Platzhalter"""
        import re
        from piager.web import sprache
        for de, en in sprache.woerterbuch('en')['js'].items():
            self.assertEqual(sorted(re.findall(r'\{\w+\}', de)), sorted(re.findall(r'\{\w+\}', en)), de)
        for m, en in sprache.woerterbuch('en')['muster']:
            self.assertEqual(sorted(m.groupindex), sorted(re.findall(r'\{(\w+)\}', en)), m.pattern)


@unittest.skipIf(flask is None, 'flask fehlt')
class SpracheSeiten(unittest.TestCase):
    def test_keine_deutschen_texte(self):
        from piager.tests import sprache_hilfe as h
        with h.Umgebung() as u:
            reste = {}
            for adr, inhalt in u.seiten('en').items():
                self.assertIn('lang="en"', inhalt, adr)
                for t in h.texte_aus_html(inhalt):
                    if h.wirkt_deutsch(t):
                        reste.setdefault(t, adr)
        self.maxDiff = None; self.assertEqual(reste, {}, 'nicht übersetzt (i18n/en.json ergänzen)')

    def test_deutsch_unveraendert_und_js(self):
        from piager.tests import sprache_hilfe as h
        with h.Umgebung() as u:
            u.c.set_cookie('sprache', 'de')
            self.assertIn('Speichern', u.c.get('/einstellungen/betrieb').get_data(as_text=True))
            r = u.c.get('/sprache.js')
            self.assertIn('window.SPRACHE = "de"', r.get_data(as_text=True))
            u.c.set_cookie('sprache', 'en')
            js = u.c.get('/sprache.js').get_data(as_text=True)
            self.assertIn('window.SPRACHE = "en"', js)
            self.assertIn('"alles in Ordnung": "all OK"', js)

    def test_json_meldungen(self):
        from piager.tests import sprache_hilfe as h
        from piager.core import austausch
        with h.Umgebung() as u:
            austausch.zustand_schreiben({'zeit': 1e12, 'simulation': True, 'meldungen': [
                {'zeit': 1, 'art': 'netz', 'aktiv': True, 'text': 'Netzausfall – Pi-Ager läuft auf USV'}],
                'abtauen': {'phase': 'aus', 'grund': ''}})
            u.c.set_cookie('sprache', 'en')
            z = json.loads(u.c.get('/api/zustand').get_data(as_text=True))
            self.assertEqual(z['meldungen'][0]['text'], 'Power failure – Pi-Ager running on UPS')
            self.assertEqual(z['meldungen'][0]['art'], 'netz')            # Schluessel bleiben


class SpracheBenachrichtigung(unittest.TestCase):
    def test_englisch_nur_wenn_eingestellt(self):
        from piager.core import benachrichtigung as b
        self.assertTrue(b._betreff('netz', False, 'en').endswith(': Power failure'))
        self.assertTrue(b._betreff('netz', True, 'de').endswith(': Netzausfall – behoben'))
        self.assertEqual(b._sprache({'system': {'sprache': 'auto'}}), 'de')
        self.assertEqual(b._sprache({'system': {'sprache': 'en'}}), 'en')


if __name__ == '__main__':
    unittest.main()
