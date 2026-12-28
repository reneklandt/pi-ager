"""Erster Start des SD-Karten-Images (werkzeuge/erststart.py): pi-ager.txt und Display-Erkennung"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from piager.settings import store
from piager.werkzeuge import erststart as e
from piager.werkzeuge import nextion_flash, update

VORLAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'paket', 'image', 'pi-ager.txt')


class Basis(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        for name in ('etc', 'var', 'run', 'boot'):
            os.makedirs(os.path.join(self.d, name))
        p = mock.patch.dict(os.environ, PIAGER_ETC=self.d + '/etc', PIAGER_VAR=self.d + '/var', PIAGER_RUN=self.d + '/run')
        p.start()
        self.addCleanup(p.stop)
        self.lauf = mock.patch.object(e.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout='', stderr=''))
        self.run_ = self.lauf.start()
        self.addCleanup(self.lauf.stop)
        for name in ('MERKER', 'MERKER_DISPLAY', 'PRESET'):
            pfad = os.path.join(self.d, name)
            open(pfad, 'w').close()
            q = mock.patch.object(e, name, pfad)
            q.start()
            self.addCleanup(q.stop)


class TestDatei(Basis):
    def test_lesen(self):
        w = e.lesen("\ufeff# x\r\nwlan_name = Mein Netz \r\nwlan_kennwort='a#b=c \"d'\r\nleer=\r\n#land=AT\r\n")
        self.assertEqual(w, {'wlan_name': 'Mein Netz', 'wlan_kennwort': 'a#b=c "d', 'leer': ''})

    def test_kennwoerter_verschwinden_der_rest_bleibt(self):
        t = 'wlan_name=Netz\r\nwlan_kennwort=geheim123\r\n ssh_kennwort = auch=geheim\r\n# web_kennwort=Hinweis\r\n'
        n = e.ohne_kennwoerter(t)
        self.assertEqual(n, 'wlan_name=Netz\r\nwlan_kennwort=\r\n ssh_kennwort =\r\n# web_kennwort=Hinweis\r\n')

    def test_leere_zeile_frisst_naechste_nicht(self):
        t = 'wlan_kennwort=\nland=DE\n'
        self.assertEqual(e.ohne_kennwoerter(t), t)

    def test_vorlage_ist_gueltig(self):
        with open(VORLAGE, encoding='utf-8') as f:
            w = e.lesen(f.read())
        self.assertEqual((w['hotspot'], w['display'], w['land']), ('dauerhaft', 'auto', 'DE'))
        self.assertFalse(any(w[k] for k in e.GEHEIM))


class TestEinrichten(Basis):
    def einrichten(self, text):
        self.datei = self.d + '/boot/pi-ager.txt'
        with open(self.datei, 'w', newline='') as f:
            f.write(text)
        self.wlan = mock.Mock()
        with mock.patch.object(e, 'DATEIEN', (self.datei,)), mock.patch.object(e, '_wlan', self.wlan), \
                mock.patch.object(e, '_hostname') as self.host, mock.patch.object(e, '_zeitzone'):
            return e.einrichten()

    def test_uebernahme(self):
        self.einrichten('hotspot=ersatz\nhotspot_kennwort=meinHotspot\nwlan_name=N\nwlan_kennwort=12345678\nrechnername=reife\n')
        w = store.laden()['wlan']
        self.assertEqual((w['hotspot'], w['hotspot_kennwort']), ('ersatz', 'meinHotspot'))
        self.wlan.assert_called_once_with('N', '12345678')
        self.host.assert_called_once_with('reife')
        with open(self.datei) as f:
            self.assertNotIn('meinHotspot', f.read())
        with open(self.d + '/boot/pi-ager-ergebnis.txt') as f:
            ergebnis = f.read()
        self.assertIn('wlan: übernommen', ergebnis)
        self.assertNotIn('12345678', ergebnis)
        self.assertFalse(os.path.exists(e.MERKER))
        self.assertFalse(os.path.exists(e.PRESET))
        self.assertTrue(os.path.exists(e.MERKER_DISPLAY))

    def test_falscher_wert_haelt_den_rest_nicht_auf(self):
        m = self.einrichten('hotspot_kennwort=kurz\nwlan_name=N\ndisplay=aus\n')
        self.assertTrue(any(x.startswith('hotspot: NICHT') for x in m))
        self.assertIn('wlan: übernommen', m)
        self.assertEqual(store.laden()['wlan']['hotspot_kennwort'], '1234567890')   # Hotspot bleibt erreichbar
        self.assertFalse(os.path.exists(e.MERKER_DISPLAY))

    def test_ohne_datei(self):
        with mock.patch.object(e, 'DATEIEN', ()):
            self.assertEqual(e.einrichten(), ['land: übernommen'])


class TestDisplay(Basis):
    def lauf_display(self, antworten, uebertragen=None):
        self.antworten, self.pausen = list(antworten), []
        self.flash = uebertragen or mock.Mock()

        def verbinden(port):
            a = self.antworten.pop(0)
            if a is None:
                raise nextion_flash.Fehler('antwortet nicht')
            return mock.Mock(), 9600, a
        return e.display(verbinden=verbinden, uebertragen=self.flash, warten=self.pausen.append)

    def test_alle_typen(self):
        for nr, name in update.DISPLAY_TYPEN.items():
            self.assertEqual(e.typ_von_modell(name + '_011R'), nr)
            self.assertTrue(update.eingebaute_firmware(nr))
        for m in ('NX4832T035_011R', 'TJC3224T024_011R', '', None):
            self.assertIsNone(e.typ_von_modell(m))

    def test_erkannt_uebertragen_eingeschaltet(self):
        self.assertEqual(self.lauf_display([None, 'NX3224F028_011']), 'fertig')
        self.assertIn('NX3224F028', self.flash.call_args[0][0])
        self.assertEqual(self.flash.call_args[1]['typ'], 2)
        a = store.laden()['anbindung']
        self.assertEqual((a['display_aktiv'], a['display_typ']), (True, 2))
        self.assertFalse(os.path.exists(e.MERKER_DISPLAY))
        self.assertEqual(len(self.pausen), 1)

    def test_kein_display_spaeter_erneut(self):
        self.assertEqual(self.lauf_display([None] * e.VERSUCHE), 'kein Display')
        self.flash.assert_not_called()
        self.assertTrue(os.path.exists(e.MERKER_DISPLAY))

    def test_fremdes_display_wird_nie_beschrieben(self):
        self.assertEqual(self.lauf_display(['NX4832T035_011R']), 'unbekannt')
        self.flash.assert_not_called()

    def test_abbruch_wird_beim_naechsten_start_wiederholt(self):
        self.assertEqual(self.lauf_display(['NX3224T028_011R'], mock.Mock(side_effect=update.Fehler('ab'))), 'Fehler')
        self.assertFalse(store.laden()['anbindung']['display_aktiv'])
        self.assertTrue(os.path.exists(e.MERKER_DISPLAY))

    def test_von_hand_eingerichtet(self):
        store.aendern({'anbindung': {'display_aktiv': True}})
        self.assertEqual(self.lauf_display([]), 'schon eingerichtet')
        self.assertFalse(os.path.exists(e.MERKER_DISPLAY))


if __name__ == '__main__':
    unittest.main()
