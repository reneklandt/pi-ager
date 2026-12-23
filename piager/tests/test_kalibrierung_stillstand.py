# -*- coding: utf-8 -*-
"""Schrank-Kalibrierung: nicht erreichbare Temperaturen werden erkannt und ausgelassen"""
import math
import os
import tempfile
import unittest
from unittest import mock

PT = {'kompressor_pause': 300, 'kompressor_mindestlauf': 120}


class StillstandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {'PIAGER_VAR': self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        from piager.core import schrankkalibrierung as sk
        self.sk = sk

    def lauf(self, stufen, t, ta, heiz_max, kuehl_min, tau_h=1.0, stunden=30, tuer=lambda z: False,
             hoechstdauer=240):
        """einfacher Schrank: laeuft mit Zeitkonstante tau auf Heiz-/Kuehlgrenze bzw. Aussentemperatur zu"""
        k = self.sk.SchrankKalibrierung()
        k.starten(0, {'stufen': stufen, 'zyklen': 2, 'hysterese': 1.6, 'hoechstdauer': hoechstdauer, 'heiztest': False,
                      'befeuchter': False}, t)
        z, verlauf = 0, []
        while k.aktiv and z < stunden * 3600:
            an_k, an_h, _ = k.schritt(z, t, 80.0, ta, PT, 95, tuer(z))
            self.assertFalse(an_k and an_h)
            grenze = kuehl_min if an_k else heiz_max if an_h else ta
            t += (grenze - t) * (1 - math.exp(-20 / (tau_h * 3600)))
            verlauf.append((z, t, k.idx))
            z += 20
        self.assertFalse(k.aktiv, 'nicht fertig geworden')
        return k, verlauf

    def test_heizung_zu_schwach_wie_am_echten_schrank(self):
        k, _ = self.lauf('22, 18, 14, 10, 6', 4.7, 6.5, heiz_max=15.0, kuehl_min=-5)
        erg = {s['soll']: s for s in k.ergebnis['stufen']}
        self.assertEqual([s['soll'] for s in k.ergebnis['stufen']], [22, 18, 14, 10, 6])
        self.assertEqual([erg[z]['status'] for z in (22, 18, 14)], ['nicht erreichbar'] * 3)
        self.assertGreaterEqual(erg[22]['dauer_min'], 45)
        self.assertLess(erg[22]['dauer_min'], 200)                       # nicht bis zur Hoechstdauer
        self.assertEqual((erg[18]['dauer_min'], erg[18]['nach_aus']), (0, []))
        self.assertEqual((erg[10]['status'], erg[10]['geraet']), ('fertig', 'heizen'))
        self.assertTrue(erg[10]['nach_aus'])
        self.assertEqual(sum('erreichbar' in h for h in k.hinweise), 1)
        self.assertEqual(erg[6]['status'], 'hält von selbst')            # außen 6,5 °C
        self.assertIn('22 °C nicht erreichbar: Heizung kommt nicht über 14,', k.hinweise[0])
        self.assertIn('auch 18, 14 °C ausgelassen', k.hinweise[0])
        temp, _ = k.startwerte(1.6, 5)                                   # nur aus gemessenen Stufen
        self.assertTrue(temp)
        self.assertIn('nicht erreichbar', self.sk.bericht_text(k.ergebnis, 'x'))
        self.assertEqual(len({z.count(';') for z in self.sk.bericht_csv(k.ergebnis).splitlines()}), 1)

    def test_kompressor_zu_schwach(self):
        k, _ = self.lauf('10, 4, 2', 20, 25, heiz_max=40, kuehl_min=5.0)
        self.assertEqual([s['status'] for s in k.ergebnis['stufen']], ['fertig', 'nicht erreichbar', 'nicht erreichbar'])
        self.assertIn('Kompressor kommt nicht unter 5,', k.hinweise[0])

    def test_langsam_aber_erreichbar_wird_abgewartet(self):
        k, _ = self.lauf('14', 5, 6.5, heiz_max=17.0, kuehl_min=-5, tau_h=1.2)
        self.assertEqual(k.ergebnis['stufen'][0]['status'], 'fertig')
        self.assertEqual(k.hinweise, [])

    def test_offene_tuer_zaehlt_nicht_als_stillstand(self):
        k, v = self.lauf('22, 10', 5, 6.5, heiz_max=15.0, kuehl_min=-5, tuer=lambda z: z < 3 * 3600)
        self.assertGreater(k.ergebnis['stufen'][0]['dauer_min'], 180)

    def test_haelt_von_selbst(self):
        """Stufe nahe an der Aussentemperatur (Garage 6,6 °C): vorzeitig beenden statt 4 h auf Takte warten"""
        k, _ = self.lauf('10, 6', 12, 6.6, heiz_max=15.0, kuehl_min=-5, tau_h=2.0, hoechstdauer=300)
        erg = {s['soll']: s for s in k.ergebnis['stufen']}
        self.assertEqual(erg[10]['status'], 'fertig')
        self.assertEqual(erg[6]['status'], 'hält von selbst')
        self.assertNotIn('haelt', erg[6])
        self.assertLess(erg[6]['dauer_min'], 200)
        self.assertIn('6 °C hält der Schrank von selbst (Schrank', k.hinweise[-1])
        self.assertIn('außen 6,6 °C)', k.hinweise[-1])
        self.assertEqual(erg[6]['nach_aus'], [])                         # Anfahren zaehlt nicht
        k.ergebnis['stufen'] = [erg[6]]
        self.assertEqual(k.startwerte(1.6, 5)[0], {})

    def test_lange_kompressorpause_ist_kein_selbsthalten(self):
        """gut gedaemmter Schrank bei 2 °C, Garage 6,6 °C: Pausen ueber eine Stunde, trotzdem alle Takte messen"""
        k, v = self.lauf('2', 5, 6.6, heiz_max=15.0, kuehl_min=-8, tau_h=4.0, hoechstdauer=720)
        s = k.ergebnis['stufen'][0]
        self.assertEqual(s['status'], 'fertig')
        self.assertGreater(max(s['pause_min']), 60)
        self.assertGreaterEqual(len(s['nach_ein']), 2)

    def traeger_lauf(self, stufen, t, ta):
        """Schrank mit traegem Verdampfer/Heizkoerper: Nachlauf waechst mit der Laufzeit"""
        k = self.sk.SchrankKalibrierung()
        k.starten(0, {'stufen': stufen, 'zyklen': 3, 'hysterese': 1.6, 'hoechstdauer': 720, 'heiztest': False,
                      'befeuchter': False}, t)
        z, g = 0, t
        while k.aktiv and z < 40 * 3600:
            an_k, an_h, _ = k.schritt(z, t, 60.0, ta, PT, 95)
            g += ((-20 if an_k else 40 if an_h else t) - g) * (1 - math.exp(-10 / 900))
            t += (g - t) * (1 - math.exp(-10 / 1500)) + (ta - t) * (1 - math.exp(-10 / 6000))
            z += 10
        self.assertFalse(k.aktiv)
        return k, ' | '.join(p['text'] for p in k.ergebnis['protokoll'])

    def test_nachlauf_vom_anfahren_zaehlt_nicht(self):
        k, texte = self.traeger_lauf('2', 18, 9)
        s = k.ergebnis['stufen'][0]
        self.assertEqual((s['geraet'], s['anfahren_mit']), ('kuehlen', 'kuehlen'))
        self.assertGreater(s['nach_anfahren'], max(s['nach_aus']))       # langer Lauf: groesserer Nachlauf
        self.assertGreaterEqual(len(s['nach_aus']), 3)                   # trotzdem drei normale Takte
        self.assertIn('Nachlauf vom Anfahren', texte)
        self.assertIn('nicht gewertet (langer Lauf)', texte)
        werte = [w['kuehlen_aus'] for w in k.startwerte(1.6, 5)[0].values()]
        self.assertAlmostEqual(werte[0], min(1.28, sum(s['nach_aus']) / len(s['nach_aus'])), places=2)

    def test_zeitlimit_wartet_auf_zwei_takte(self):
        k, _ = self.lauf('2', 5, 6.6, heiz_max=15.0, kuehl_min=-8, tau_h=4.0, hoechstdauer=120)
        s = k.ergebnis['stufen'][0]
        self.assertGreaterEqual(min(len(s['nach_aus']), len(s['nach_ein'])), 1)
        self.assertGreater(s['dauer_min'], 200)
        self.assertIn('Zeitlimit beim Halten verlängert', ' '.join(p['text'] for p in k.ergebnis['protokoll']))

    def test_erster_takt_nach_anfahren_mit_anderem_geraet(self):
        k, texte = self.traeger_lauf('14', 20, 7)                        # Kompressor kuehlt herunter, Heizung haelt
        s = k.ergebnis['stufen'][0]
        self.assertEqual((s['anfahren_mit'], s['geraet']), ('kuehlen', 'heizen'))
        self.assertIn('nicht gewertet (erster Takt nach Gerätewechsel)', texte)
        self.assertGreaterEqual(len(s['nach_ein']), 3)
        self.assertLess(max(s['nach_ein']) - min(s['nach_ein']), 0.2)    # kein Ausreisser vom Kompressor
        self.assertLess(max(s['nach_aus']) - min(s['nach_aus']), 0.2)

    def test_reihenfolge_nach_aussentemperatur(self):
        st = [22.0, 18.0, 14.0, 10.0, 6.0, 2.0]
        self.assertTrue(self.sk.aufwaerts(st, 7.5))              # Garage im Winter
        self.assertFalse(self.sk.aufwaerts(st, 20.0))            # Sommer, Zimmer
        self.assertFalse(self.sk.aufwaerts(st, None))            # kein Aussensensor
        self.assertFalse(self.sk.aufwaerts([10.0], 0.0))

    def test_von_kalt_nach_warm(self):
        """Winter: erst 2 °C, Unerreichbares am Ende, kein ueberfluessiger Heiztest"""
        k = self.sk.SchrankKalibrierung()
        t, ta, g, z = 6.0, 7.5, 6.0, 0
        k.starten(0, {'stufen': '22, 18, 14, 10, 6, 2', 'zyklen': 2, 'hysterese': 1.6, 'hoechstdauer': 480,
                      'heiztest': True, 'befeuchter': False}, t, ta=ta)
        self.assertEqual(k.stufen, [2, 6, 10, 14, 18, 22])
        while k.aktiv and z < 60 * 3600:
            an_k, an_h, _ = k.schritt(z, t, 60.0, ta, PT, 95)
            self.assertFalse(an_k and an_h)
            g += ((-15 if an_k else 20 if an_h else t) - g) * (1 - math.exp(-20 / 600))
            t += (g - t) * (1 - math.exp(-20 / 2500)) + (ta - t) * (1 - math.exp(-20 / 6000))
            z += 20
        self.assertFalse(k.aktiv)
        erg = {s['soll']: s for s in k.ergebnis['stufen']}
        self.assertEqual((erg[2]['geraet'], erg[2]['status']), ('kuehlen', 'fertig'))
        self.assertEqual((erg[10]['geraet'], erg[10]['status']), ('heizen', 'fertig'))
        self.assertEqual([erg[x]['status'] for x in (18, 22)], ['nicht erreichbar'] * 2)
        self.assertIsNone(k.ergebnis['heiztest'])
        self.assertIn('von kalt nach warm', ' '.join(p['text'] for p in k.ergebnis['protokoll']))
        werte = k.startwerte(1.6, 5)[0]
        self.assertTrue(any('kuehlen_aus' in w for w in werte.values()) and any('heizen_aus' in w for w in werte.values()))

    def test_startwerte_mit_kennlinie(self):
        """Werte vom echten Schrank (23.12.2026): Schaltpunkte muessen trotz Versatz der Kennlinie stimmen"""
        from piager.control import kennlinie as kl
        from piager.control.temperatur import TemperaturRegler
        k = self.sk.SchrankKalibrierung()
        k.ergebnis = {'status': 'fertig', 'heiztest': None, 'stufen': [
            {'soll': 2.0, 'geraet': 'kuehlen', 'ta_mittel': 5.7, 'status': 'fertig',
             'nach_aus': [1.66, 1.73, 1.77], 'nach_ein': [0.03, 0.01, 0.0]}]}
        kenn = [{'soll': 2.0, 'kuehlen': 0.8, 'heizen': -0.5}, {'soll': 6.0, 'kuehlen': 0.5, 'heizen': -0.5}]
        temp, _ = k.startwerte(1.6, 5, kenn)
        self.assertEqual(temp, {'5': {'kuehlen_aus': 0.92, 'kuehlen_ein': 0.813}})
        r = TemperaturRegler()
        r.gelernt, r.richtung = temp, 'kuehlen'
        p = {'hysterese_primaer': 1.6, 'hysterese_sekundaer': 7.0, 'lernen': True,
             'offset_kuehlen': kl.wert(kenn, 3.0, 'kuehlen'), 'offset_heizen': -0.5}
        self.assertAlmostEqual(r.schwellen(3.0, 5.8, p, 3)['kuehlen_ein'], 3.8, delta=0.1)      # Soll + halbe Hysterese
        self.assertGreater(r.schwellen(3.0, 5.8, p, 3)['kuehlen_ein'], 3.6)

    def test_neue_aussenstufe_nimmt_nachbarwerte(self):
        """Garage faellt von 5,6 auf 5,4 °C: Schaltpunkte duerfen nicht springen"""
        from piager.control.temperatur import TemperaturRegler
        r = TemperaturRegler()
        r.gelernt = {'5': {'kuehlen_aus': 0.92, 'kuehlen_ein': 0.813}, '-5': {'heizen_aus': 0.4}, 'ohne': {'kuehlen_aus': 1.7}}
        r.richtung = 'kuehlen'
        p = {'hysterese_primaer': 2.2, 'hysterese_sekundaer': 7.0, 'lernen': True, 'offset_kuehlen': 0.725,
             'offset_heizen': -0.5}
        self.assertNotEqual(r.stufe(5.6, 3.0), r.stufe(5.4, 3.0))
        self.assertEqual(r.schwellen(3.0, 5.6, p, 3), r.schwellen(3.0, 5.4, p, 3))
        self.assertEqual(r._lern('0', 'heizen_aus'), 0.4)
        self.assertEqual(TemperaturRegler()._lern('0', 'kuehlen_aus'), 0.0)
        r._fehler = {('0', 'kuehlen_aus'): [0.2]}                        # Lernen setzt beim Nachbarwert an
        r._anpassen(2.2)
        self.assertGreater(r.gelernt['0']['kuehlen_aus'], 0.92)
        self.assertEqual(r.gelernt['5']['kuehlen_aus'], 0.92)

    def test_befeuchtertest_wartet_auf_ruhige_feuchte(self):
        """nach dem Kompressor steigt die Feuchte von selbst: kein Nachlauf des Befeuchters"""
        k = self.sk.SchrankKalibrierung()
        k.starten(0, {'stufen': '2', 'zyklen': 1, 'hysterese': 1.6, 'hoechstdauer': 720, 'heiztest': False,
                      'befeuchter': True}, 5.0)
        t, rh, zus, z, an = 5.0, 85.0, 0.0, 0, []
        while k.aktiv and z < 12 * 3600:
            kk, _, b = k.schritt(z, t, rh + zus, 6.6, PT, 97)
            t += ((-8 if kk else 6.6) - t) * (1 - math.exp(-20 / (14400 if not kk else 1500)))
            rh += ((40 if kk else 85) - rh) * (1 - math.exp(-20 / 500))        # trocknet, steigt von selbst wieder
            zus = max(0.0, zus + (0.6 if b else -0.02))
            an += [z] if b else []
            z += 20
        s = k.ergebnis['stufen'][0]
        self.assertTrue(an)
        self.assertLess(s['bef_nachlauf'], 2.0)

    def test_schwankung_ohne_anfahren(self):
        k, _ = self.traeger_lauf('2', 18, 9)
        s = k.ergebnis['stufen'][0]
        self.assertLess(s['hysterese_ist'], 1.6 + max(s['nach_aus']) + 0.3)

    def test_neustart_danach(self):
        k = self.sk.SchrankKalibrierung()
        k.starten(0, {'stufen': '22, 18, 10', 'zyklen': 2, 'hysterese': 1.6, 'hoechstdauer': 240, 'heiztest': False,
                      'befeuchter': False}, 12.0)
        for z in range(0, 4000, 20):
            k.schritt(z, 12.0, 80.0, 6.5, PT, 95)
        self.assertEqual(k.idx, 2)
        neu = self.sk.SchrankKalibrierung()
        self.assertTrue(neu.aktiv and neu.pausiert)
        self.assertEqual((neu.idx, len(neu.stufen_erg)), (2, 2))
        neu.fortsetzen(4100, 12.0)
        self.assertEqual(neu.info(4100)['ziel'], 10)


if __name__ == '__main__':
    unittest.main()
