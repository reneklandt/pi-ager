"""Versionsgeschichte in der Software (Wunsch 18.12.2026)"""
import os
import unittest

from piager.web import changelog

VERSION = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'VERSION')).read().strip()


class ChangelogTest(unittest.TestCase):
    def test_aktuelle_version_steht_oben(self):
        from piager.werkzeuge.online import anzeige
        for sp in ('de', 'en'):
            v = changelog.versionen(sp)
            self.assertEqual(v[0], anzeige(VERSION), f'{sp}: VERSION {VERSION} fehlt oben in der Versionsgeschichte')

    def test_beide_sprachen_gleiche_versionen(self):
        self.assertEqual(changelog.versionen('de')[:10], changelog.versionen('en')[:10])
        self.assertEqual(changelog.lesen('xx'), changelog.lesen('de'))

    def test_html_sicher(self):
        h = str(changelog.html('## 1.0 (heute)\n- **neu** `code` <script>x</script>\n- zwei\n\nText *a*'))
        self.assertIn('<h2 id="v-1-0-heute">1.0 (heute)</h2>', h)
        self.assertIn('<li><strong>neu</strong> <code>code</code> &lt;script&gt;x&lt;/script&gt;</li>', h)
        self.assertIn('</ul>\n<p>Text *a*</p>', h)
        self.assertNotIn('<script>', h)

    def test_seite(self):
        from piager.tests import sprache_hilfe as h
        with h.Umgebung() as u:
            r = u.c.get('/ueber/versionen')
            self.assertEqual(r.status_code, 200)
            t = r.get_data(as_text=True)
            self.assertIn('Versionsgeschichte', t)
            self.assertIn('4.1.3-mod 1.4.2', t)
            self.assertIn('/ueber/versionen', u.c.get('/system/updates').get_data(as_text=True))
            u.c.set_cookie('sprache', 'en')
            t = u.c.get('/ueber/versionen').get_data(as_text=True)
            self.assertIn('compressor statistics', t)
            self.assertNotIn('Neueste Version', t)


if __name__ == '__main__':
    unittest.main()
