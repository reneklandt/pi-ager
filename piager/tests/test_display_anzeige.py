"""Display und Übersicht: Durchschnitt, Blinken bei Abweichung/Störung, Helligkeit nachts (18.12.2026)"""
import datetime
import time
import unittest

from piager.core import anzeige


def zustand(**k):
    z = {'zeit': time.time(), 'laeuft': True, 'modus': 0,
         'messwerte': {'t': 3.3, 'rh': 77, 'soll_t': 3, 'soll_rh': 70}, 'abs_innen': 4.6,
         'mittel_1h': {'t': 3.0, 'rh': 76.4, 'abs': 4.56, 'minuten': 180, 'stunden': 3},
         'temperatur': {'schwellen': {'kuehlen_ein': 4.42, 'kuehlen_aus': 3.03, 'heizen_ein': 0.5, 'heizen_aus': 2.3}},
         'feuchte': {'schwellen': {'bef_ein': 67, 'bef_aus': 70, 'ent_ein': 75, 'ent_aus': 72}},
         'abtauen': {'phase': 'aus'}, 'relais': {}, 'aktive_meldungen': []}
    z.update(k)
    return z


class AbweichungTest(unittest.TestCase):
    def test_kuehlen(self):
        self.assertEqual(anzeige.abweichung(zustand()), {'t': True, 'rh': False})      # 3,0 < Aus 3,03
        z = zustand(mittel_1h={'t': 3.5, 'rh': 50, 'minuten': 60})
        self.assertEqual(anzeige.abweichung(z), {'t': False, 'rh': False})             # Feuchte nicht geregelt

    def test_gelerntes_zaehlt_nicht(self):
        # Am Schrank 19.12.2026: Mittel 3,0 °C bei Soll 3, Schaltpunkte 4,13/3,53 inkl. gelernt +0,40/+0,60 K.
        # Ohne Gelerntes 3,73/2,93 -> 3,0 liegt im Bereich, kein Blinken
        z = zustand(temperatur={'stufe': 'ohne', 'schwellen': {'kuehlen_ein': 4.125, 'kuehlen_aus': 3.525}},
                    gelernt={'temperatur': {'ohne': {'kuehlen_ein': 0.4, 'kuehlen_aus': 0.6}}})
        self.assertFalse(anzeige.abweichung(z)['t'])
        z['mittel_1h'] = {'t': 2.7, 'minuten': 180}
        self.assertTrue(anzeige.abweichung(z)['t'])                                     # wirklich zu kalt
        z['mittel_1h'] = {'t': 3.9, 'minuten': 180}
        self.assertTrue(anzeige.abweichung(z)['t'])                                     # zu warm
        z['gelernt'] = {'temperatur': {'5': {'kuehlen_ein': 0.4, 'kuehlen_aus': 0.6}}}  # andere Stufe zaehlt nicht
        z['mittel_1h'] = {'t': 3.0, 'minuten': 180}
        self.assertTrue(anzeige.abweichung(z)['t'])

    def test_befeuchten_und_entfeuchten(self):
        self.assertTrue(anzeige.abweichung(zustand(modus=1, mittel_1h={'t': 3.5, 'rh': 60, 'minuten': 60}))['rh'])
        self.assertFalse(anzeige.abweichung(zustand(modus=1, mittel_1h={'t': 3.5, 'rh': 80, 'minuten': 60}))['rh'])
        self.assertTrue(anzeige.abweichung(zustand(modus=4, mittel_1h={'t': 2, 'rh': 80, 'minuten': 60}))['rh'])
        # Modus 4: Band ueber Kuehlen und Heizen -> 2,0 liegt drin
        self.assertFalse(anzeige.abweichung(zustand(modus=4, mittel_1h={'t': 2, 'rh': 70, 'minuten': 60}))['t'])

    def test_ausnahmen(self):
        for k in ({'tuer_offen': True}, {'abtauen': {'phase': 'abtauen'}}, {'laeuft': False},
                  {'mittel_1h': {'t': 9, 'rh': 9, 'minuten': 5}},
                  {'schrankkalibrierung': {'aktiv': True, 'pausiert': False}}):
            self.assertEqual(anzeige.abweichung(zustand(**k)), {'t': False, 'rh': False}, k)

    def test_stoerung(self):
        self.assertFalse(anzeige.stoerung(zustand(aktive_meldungen=['mi_akku', 'tuer', 'abtauen'])))
        self.assertTrue(anzeige.stoerung(zustand(aktive_meldungen=['mi_akku', 'temp_max'])))


class Seriell:
    def __init__(self):
        self.geschrieben, self.eingang = [], []

    def write(self, b):
        self.geschrieben.append(b)
        if b.startswith(b'get txt_temp.pco') or b.startswith(b'get txt_humid.pco'):
            self.eingang.append(b'\x71\xff\xff\x00\x00\xff\xff\xff')           # 65535 weiss

    def read(self, n):
        time.sleep(0.005)
        return self.eingang.pop(0) if self.eingang else b''

    def close(self):
        pass


class DisplayTest(unittest.TestCase):
    def setUp(self):
        from piager.core import nextion
        self.s = Seriell()
        self.v = nextion.Verbindung(seriell=self.s)
        self.z = zustand()
        self.z['abweichung'] = anzeige.abweichung(self.z)
        self.uhrzeit = datetime.datetime(2026, 12, 18, 12, 0).timestamp()
        self.e = {'anbindung': {'display_typ': 1}, 'betrieb': {'soll_temperatur': 3, 'soll_feuchte': 70, 'modus': 0}}
        self.d = nextion.Display(self.v, befehl=lambda n, **w: None, zustand=lambda: self.z,
                                 einstellungen=lambda: self.e, uhr=lambda: self.uhrzeit)
        self.d.netzwerk = lambda: ('WLAN', '10.0.0.2')

    def tearDown(self):
        self.v.schliessen()

    def text(self):
        t = b''.join(self.s.geschrieben)
        self.s.geschrieben.clear()
        return t

    def test_durchschnitt_und_aktuell(self):
        self.d.start(); self.d.aktualisieren()
        t = self.text()
        self.assertIn(b'txt_temp.txt="3.0"', t)
        self.assertIn(b'txt_humid.txt="76.4"', t)
        self.assertIn(b'thsp=60', t)
        self.e['anbindung']['display_werte'] = 'aktuell'
        self.d._einst = None
        self.d.aktualisieren()
        self.assertIn(b'txt_temp.txt="3.3"', self.text())

    def test_blinkt_rot_und_stellt_farbe_wieder_her(self):
        self.d.start()
        farben = []
        for _ in range(4):
            self.d.aktualisieren()
            t = self.text()
            farben.append(b'txt_temp.pco=63488' in t and 'rot' or b'txt_temp.pco=65535' in t and 'weiss' or '-')
        self.assertEqual(farben, ['rot', 'weiss', 'rot', 'weiss'])
        self.z['abweichung'] = {'t': False, 'rh': False}
        for _ in range(3):
            self.d.aktualisieren()
            self.assertNotIn(b'pco=63488', self.text())
        self.e['anbindung']['display_warnen'] = False
        self.d._einst = None
        self.z['abweichung'] = {'t': True, 'rh': True}
        for _ in range(2):
            self.d.aktualisieren()
            self.assertNotIn(b'pco=63488', self.text())

    def test_stoerung_blinkt_temperatur(self):
        self.z['abweichung'] = {'t': False, 'rh': False}
        self.z['stoerung'] = True
        self.d.start()
        self.d.aktualisieren(); self.d.aktualisieren()
        t = self.text()
        self.assertIn(b'txt_temp.pco=63488', t)
        self.assertNotIn(b'txt_humid.pco=63488', t)

    def test_helligkeit_tag_und_nacht(self):
        self.d.start()
        self.assertIn(b'dim=100', self.text())
        self.d.aktualisieren()
        self.assertNotIn(b'dim=', self.text())                       # nur bei Aenderung
        self.uhrzeit = datetime.datetime(2026, 12, 18, 23, 30).timestamp()
        self.d.aktualisieren()
        self.assertIn(b'dim=20', self.text())
        self.uhrzeit = datetime.datetime(2026, 12, 19, 6, 0).timestamp()
        self.d.aktualisieren()
        self.assertIn(b'dim=100', self.text())

    def test_nacht(self):
        from piager.core.nextion import nacht
        d = lambda h, m=0: datetime.datetime(2026, 1, 1, h, m)
        self.assertTrue(nacht(d(23), '22:00', '06:00'))
        self.assertTrue(nacht(d(5, 59), '22:00', '06:00'))
        self.assertFalse(nacht(d(6), '22:00', '06:00'))
        self.assertTrue(nacht(d(13), '12:00', '14:00'))
        self.assertFalse(nacht(d(13), '12:00', '12:00'))
        self.assertFalse(nacht(d(13), 'x', '12:00'))


if __name__ == '__main__':
    unittest.main()


class QrCodeTest(DisplayTest):
    """Wunsch 20.12.2026: QR-Code der Info-Seite zeigt auf die eigene Adresse statt pi-ager.org"""
    def test_info_seite_ueber_menue(self):
        self.e['anbindung']['display_qr'] = 'https://piager.kloudt.de'
        self.text()
        self.d.tippen(2, 5)                                 # Menue -> Info (Thema fridge)
        self.assertIn(b'page 6\xff\xff\xffqr0.txt="https://piager.kloudt.de"', self.text())

    def test_firmware_wechselt_selbst_und_laenge(self):
        self.e['anbindung']['display_qr'] = 'https://' + 'x' * 40
        self.text()
        self.d.tippen(14, 0)                                # Firmware hat schon Seite 14 gezeigt
        t = self.text()
        self.assertIn(b'qr0.txt="https://' + b'x' * 22 + b'"', t)   # auf 30 Zeichen gekuerzt

    def test_andere_seite_und_leer(self):
        self.e['anbindung']['display_qr'] = ''
        self.text()
        self.d.tippen(2, 5)
        self.assertNotIn(b'qr0.txt', self.text())
        self.e['anbindung']['display_qr'] = 'https://piager.kloudt.de'
        self.d._einst = None
        self.d.wechseln(1)
        self.assertNotIn(b'qr0.txt', self.text())
