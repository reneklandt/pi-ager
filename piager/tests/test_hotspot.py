"""Hotspot-Steuerung (werkzeuge/hotspot.py) mit nachgebildetem NetworkManager"""
import unittest

from piager.werkzeuge import hotspot as h
from piager.werkzeuge import wlan


class FakeNm:
    def __init__(self, sta=True, profile=('Heim',), kanal=1):
        self.sta, self.sta_kanal, self.profile = sta, kanal, list(profile)
        self.ap = None
        self.ap_kanal = None
        self.ap0 = False
        self.gaeste = 0
        self.netz_da = sta          # kann sta_verbinden gelingen?
        self.sichtbar_wert = False
        self.profil = None
        self.forward = {}
        self.aufrufe = []

    def lage(self):
        return {'sta': self.sta, 'sta_kanal': self.sta_kanal if self.sta else None, 'sta_ssid': 'Heim' if self.sta else '',
                'ap': self.ap, 'ap_kanal': self.ap_kanal, 'profile': list(self.profile), 'ap0': self.ap0,
                'gaeste': self.gaeste if self.ap else 0}

    def sichtbar(self, namen):
        self.aufrufe.append('sichtbar')
        return self.sichtbar_wert

    def profil_schreiben(self, text):
        self.profil = text
        return True

    def profil_loeschen(self):
        self.aufrufe.append('profil_loeschen')
        self.profil = None

    def ap_hoch(self, dev):
        self.aufrufe.append(('ap_hoch', dev))
        kanal = int(self.profil.split('channel=')[1].split('\n')[0])
        if dev == h.STA_IF:
            self.sta = False
        self.ap, self.ap_kanal = dev, kanal
        return True

    def ap_runter(self):
        self.aufrufe.append('ap_runter')
        self.ap = self.ap_kanal = None

    def sta_verbinden(self):
        self.aufrufe.append('sta_verbinden')
        if self.ap == h.STA_IF:
            self.ap = None
        self.sta = self.netz_da and bool(self.profile)
        return self.sta

    def ap0_anlegen(self):
        self.ap0 = True
        return True

    def ap0_entfernen(self):
        self.aufrufe.append('ap0_entfernen')
        self.ap0 = False
        if self.ap == h.AP_IF:
            self.ap = None

    def weiterleiten(self, dev, an):
        self.forward[dev] = an

    def stromsparen_aus(self):
        self.aufrufe.append('stromsparen_aus')


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def einst(modus='ersatz', **w):
    e = {'hotspot': modus, 'hotspot_name': 'pi-ager', 'hotspot_kennwort': 'geheim123', 'hotspot_internet': False}
    e.update(w)
    return e


class HotspotTest(unittest.TestCase):
    def setUp(self):
        self.uhr = Uhr()

    def lauf(self, nm, e, sekunden, takt=10):
        st = h.Steuerung(nm, self.uhr) if not hasattr(self, 'st') else self.st
        self.st = st
        ende = self.uhr.t + sekunden
        while True:
            st.schritt(e)
            if self.uhr.t >= ende:
                break
            self.uhr.t += takt
        return st

    def test_profil_text(self):
        t = h.profil_text('pi-ager', 'geheim123', 'ap0', 11)
        self.assertIn('mode=ap', t)
        self.assertIn('channel=11', t)
        self.assertIn('interface-name=ap0', t)
        self.assertIn('autoconnect=false', t)
        self.assertIn('method=shared', t)
        with self.assertRaises(wlan.Fehler):
            h.profil_text('pi-ager', 'kurz', 'ap0', 1)
        with self.assertRaises(wlan.Fehler):
            h.profil_text('x' * 33, 'geheim123', 'ap0', 1)

    def test_ersatz_wlan_da_kein_hotspot(self):
        nm = FakeNm(sta=True)
        st = self.lauf(nm, einst(), 600)
        self.assertIsNone(nm.ap)
        self.assertNotIn(('ap_hoch', 'wlan0'), nm.aufrufe)
        self.assertIn('stromsparen_aus', nm.aufrufe)
        self.assertEqual(nm.aufrufe.count('stromsparen_aus'), 1)
        self.assertIn('verbunden', st.text)

    def test_ersatz_ohne_profil_nach_schonzeit(self):
        nm = FakeNm(sta=False, profile=())
        self.lauf(nm, einst(), 50)
        self.assertIsNone(nm.ap, 'Schonzeit nach dem Start')
        self.lauf(nm, einst(), 20)
        self.assertEqual(nm.ap, 'wlan0')
        self.assertEqual(nm.ap_kanal, h.STANDARD_KANAL)
        self.assertIs(nm.forward['wlan0'], False)

    def test_ersatz_wlan_weg(self):
        nm = FakeNm(sta=True)
        self.lauf(nm, einst(), 100)
        nm.sta = nm.netz_da = False
        self.lauf(nm, einst(), 100)
        self.assertIsNone(nm.ap, 'erst nach ERSATZ_NACH')
        self.lauf(nm, einst(), 30)
        self.assertEqual(nm.ap, 'wlan0')
        # nach WIEDER_VERSUCH: Versuch, Netz weiterhin weg -> Hotspot wieder an
        nm.aufrufe.clear()
        self.lauf(nm, einst(), h.WIEDER_VERSUCH)
        self.assertIn('sta_verbinden', nm.aufrufe)
        self.assertEqual(nm.ap, 'wlan0')
        # Netz wieder da -> beim nächsten Versuch zurück, Hotspot aus
        nm.netz_da = True
        self.lauf(nm, einst(), h.WIEDER_VERSUCH)
        self.assertTrue(nm.sta)
        self.assertIsNone(nm.ap)

    def test_ersatz_gaeste_werden_nicht_gestoert(self):
        nm = FakeNm(sta=False)
        self.lauf(nm, einst(), h.ERSATZ_NACH + 70)
        self.assertEqual(nm.ap, 'wlan0')
        nm.gaeste = 1
        nm.netz_da = True
        nm.aufrufe.clear()
        self.lauf(nm, einst(), h.WIEDER_VERSUCH + 20)
        self.assertIn('sichtbar', nm.aufrufe)
        self.assertNotIn('sta_verbinden', nm.aufrufe)
        self.assertEqual(nm.ap, 'wlan0')
        nm.sichtbar_wert = True       # Heimnetz in Reichweite -> doch zurück
        self.lauf(nm, einst(), h.WIEDER_VERSUCH + 20)
        self.assertTrue(nm.sta)
        self.assertIsNone(nm.ap)

    def test_dauerhaft_folgt_kanal(self):
        nm = FakeNm(sta=True, kanal=1)
        self.lauf(nm, einst('dauerhaft'), 10)
        self.assertEqual((nm.ap, nm.ap_kanal), ('ap0', 1))
        self.assertTrue(nm.sta)
        nm.sta_kanal = 11          # Router wechselt den Kanal
        nm.aufrufe.clear()
        self.lauf(nm, einst('dauerhaft'), 10)
        self.assertEqual((nm.ap, nm.ap_kanal), ('ap0', 11))
        self.assertIn('ap_runter', nm.aufrufe)
        nm.aufrufe.clear()
        self.lauf(nm, einst('dauerhaft'), 30)
        self.assertNotIn(('ap_hoch', 'ap0'), nm.aufrufe, 'kein unnötiger Neustart')
        self.assertIs(nm.forward['ap0'], False)
        self.assertIs(nm.forward['wlan0'], False)

    def test_dauerhaft_internet(self):
        nm = FakeNm(sta=True)
        self.lauf(nm, einst('dauerhaft', hotspot_internet=True), 10)
        self.assertIs(nm.forward['ap0'], True)
        self.assertIs(nm.forward['wlan0'], True)

    def test_dauerhaft_ohne_wlan_versucht_zurueck(self):
        nm = FakeNm(sta=True)
        self.lauf(nm, einst('dauerhaft'), 10)
        nm.sta = nm.netz_da = False
        nm.aufrufe.clear()
        self.lauf(nm, einst('dauerhaft'), 120)
        self.assertEqual(nm.aufrufe.count('sta_verbinden'), 1)
        self.assertEqual(nm.ap, 'ap0', 'Hotspot bleibt nach dem Versuch an')
        nm.netz_da = True
        self.lauf(nm, einst('dauerhaft'), h.WIEDER_VERSUCH)
        self.assertTrue(nm.sta)
        self.assertEqual(nm.ap, 'ap0')

    def test_wechsel_ersatz_dauerhaft_aus(self):
        nm = FakeNm(sta=False)
        self.lauf(nm, einst(), h.ERSATZ_NACH + 70)
        self.assertEqual(nm.ap, 'wlan0')
        nm.netz_da = True
        self.lauf(nm, einst('dauerhaft'), 20)
        self.assertTrue(nm.sta)
        self.assertEqual(nm.ap, 'ap0')
        self.lauf(nm, einst('ersatz'), 10)
        self.assertIsNone(nm.ap)
        self.assertFalse(nm.ap0)
        self.lauf(nm, einst('dauerhaft'), 10)
        self.assertEqual(nm.ap, 'ap0')
        self.lauf(nm, einst('aus'), 10)
        self.assertIsNone(nm.ap)
        self.assertFalse(nm.ap0)
        self.assertIsNone(nm.profil)
        self.assertTrue(nm.sta)

    def test_aus_holt_wlan_zurueck(self):
        nm = FakeNm(sta=False, profile=())
        self.lauf(nm, einst(), 70)
        self.assertEqual(nm.ap, 'wlan0')
        nm.profile, nm.netz_da = ['Heim'], True
        self.lauf(nm, einst('aus'), 10)
        self.assertIsNone(nm.ap)
        self.assertTrue(nm.sta)

    def test_falsches_kennwort(self):
        nm = FakeNm(sta=False, profile=())
        st = self.lauf(nm, einst(hotspot_kennwort='kurz'), 70)
        self.assertIsNone(nm.ap)
        self.assertIn('8 bis 63', st.fehler)


class TaktTest(unittest.TestCase):
    def test_ruhig_nur_bei_stabilem_wlan(self):
        l = {'sta': True, 'sta_kanal': 1, 'ap': None}
        self.assertEqual(h.takt(dict(l), l), h.TAKT_RUHIG)
        self.assertEqual(h.takt(None, l), h.TAKT)
        self.assertEqual(h.takt(dict(l, sta_kanal=6), l), h.TAKT)
        w = dict(l, sta=False)
        self.assertEqual(h.takt(dict(w), w), h.TAKT)


class HotspotSchemaTest(unittest.TestCase):
    def test_pruefung(self):
        from piager.settings import store
        d = store.bereinigen({})
        self.assertEqual(d['wlan']['hotspot'], 'ersatz')
        for feld, wert in (('hotspot_kennwort', 'kurz'), ('hotspot_name', ''), ('hotspot_name', 'x' * 33)):
            with self.assertRaises(store.Fehler) as f:
                store.bereinigen({'wlan': {feld: wert}})
            self.assertIn('wlan.' + feld, f.exception.felder)


if __name__ == '__main__':
    unittest.main()
