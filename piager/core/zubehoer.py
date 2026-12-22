# -*- coding: utf-8 -*-
"""
Zubehoer im Regeldienst: Fleischfuehler und Strom (MCP3204), Kuehlerueberwachung, Waagen (HX711), MQTT,
Meldung bei Schaltwechseln. Jeder Teil arbeitet nur, wenn er eingestellt ist; Fehler im Zubehoer
stoeren die Regelung nie (Meldung im Zustand, Relais bleiben unberuehrt).
"""
import logging

from . import fuehler, mqtt, waage

log = logging.getLogger('piager.zubehoer')


class SimAdc:
    """Simulation: Fuehler 1-3 folgen der Schranktemperatur (Kern traege), Fuehler 4 als Strom 2,4 A bei Kuehlung"""

    def __init__(self, hw, typen):
        self.hw, self.typen = hw, typen
        self._phase = 0.0

    def lesen(self, kanal):
        s = self.hw.schrank
        typ = int(self.typen()[kanal] or 0)
        if fuehler.ist_strom(typ):
            self._phase += 0.37
            i = 2.4 if self.hw.zustand.get('kuehlen') else 0.05
            return fuehler.roh_aus_strom(i, typ, self._phase)
        if not typ:
            return 0
        return fuehler.roh_aus_temperatur(s.t_masse + 0.3 * kanal, typ)     # Kern folgt der Warenmasse


class Zubehoer:
    def __init__(self, hw, uhr, sim=False):
        self.hw, self.uhr, self.sim = hw, uhr, sim
        self._typen = [0, 0, 0, 0]
        self.fuehler = fuehler.Fuehler(SimAdc(hw, lambda: self._typen) if sim else None)
        self.kuehler = fuehler.KuehlerUeberwachung()
        if sim:
            fabrik = lambda nr, gain: waage.SimQuelle(nr, uhr)
        else:
            fabrik = waage.hx711_fabrik
        self.waagen = {nr: waage.Waage(nr, fabrik, uhr=uhr, pause=0.5 if sim else 2.0) for nr in (1, 2)}
        self.mqtt = mqtt.Mqtt()
        self.werte = {f'fleisch{i}': None for i in range(1, 5)} | {'strom': None}
        self._relais_vorher = None
        self._letztes_strom_pruefen = 0.0

    def einstellen(self, e):
        fu = e.get('fuehler', {})
        self._typen[:] = [int(fu.get(f'fleisch{i}', 0) or 0) for i in range(1, 5)]
        wa = e.get('waagen', {})
        for nr, w in self.waagen.items():
            w.einstellen({'aktiv': wa.get(f'waage{nr}_aktiv'), 'startgewicht': wa.get(f'waage{nr}_startgewicht'),
                          'referenz': wa.get(f'waage{nr}_referenz') or 1.0, 'nullpunkt': wa.get(f'waage{nr}_nullpunkt') or 0,
                          'messungen': wa.get(f'waage{nr}_messungen', 20), 'gain': wa.get(f'waage{nr}_gain', 128),
                          'pause_messung': 0.0 if self.sim else 0.1})
        an = e.get('anbindung', {})
        self.mqtt.einstellen({'aktiv': an.get('mqtt_aktiv'), 'broker': (an.get('mqtt_broker') or '').strip(),
                              'port': an.get('mqtt_port', 1883), 'benutzer': an.get('mqtt_benutzer'),
                              'passwort': an.get('mqtt_passwort'), 'praefix': an.get('mqtt_praefix'),
                              'webcam': an.get('webcam_aktiv'), 'erkennung': an.get('mqtt_erkennung')}, self.uhr)

    def befehl(self, n, w):
        nr = int(w.get('waage', 0) or 0)
        if nr not in self.waagen:
            return
        if n == 'waage_tara':
            self.waagen[nr].tara()
        elif n == 'waage_kalibrieren':
            self.waagen[nr].kalibrieren(w.get('schritt'), w.get('gewicht'))

    def neue_waagenwerte(self):
        """von Tara/Kalibrierung ermittelte Werte fuer die Einstellungen: {'waage1_nullpunkt': ..}"""
        aus = {}
        for nr, w in self.waagen.items():
            for k, v in list(w.neue_werte.items()):
                aus[f'waage{nr}_{k}'] = v
            w.neue_werte.clear()
        return aus

    def zyklus(self, jetzt, e, relais, laeuft, melden, benachrichtigen):
        fu = e.get('fuehler', {})
        try:
            self.werte = self.fuehler.lesen(self._typen)
        except Exception as fehler:          # nie die Regelung stoeren
            self.fuehler.fehler = f'{type(fehler).__name__}: {fehler}'
        # Kuehlerueberwachung wie im Original nur bei laufendem Pi-Ager und mit Stromsensor
        strom_da = any(fuehler.ist_strom(t) for t in self._typen)
        if laeuft and strom_da and fu.get('strom_pruefen', True):
            for art, aktiv, text, erneut in self.kuehler.pruefen(jetzt, relais.get('kuehlen'), self.werte['strom'],
                                                                 fu.get('strom_schwelle', 1.0),
                                                                 fu.get('strom_wiederholen', 15)):
                melden(art, aktiv, text)
                if erneut:
                    benachrichtigen(art, text + ' (besteht weiter)')
        else:
            melden('kuehler_an', False)
            melden('kuehler_aus', False)
        # Original GPIO_status_changed
        if self._relais_vorher is not None and e.get('anbindung', {}).get('schaltzustand_melden'):
            wechsel = [f"{g} {'an' if an else 'aus'}" for g, an in relais.items() if self._relais_vorher.get(g) != an]
            if wechsel:
                benachrichtigen('schaltzustand', 'Schaltzustand geändert: ' + ', '.join(wechsel))
        self._relais_vorher = dict(relais)

    def verlaufswerte(self):
        aus = {k: self.werte.get(k) for k in ('fleisch1', 'fleisch2', 'fleisch3', 'fleisch4')}
        for nr, w in self.waagen.items():
            aus[f'waage{nr}'] = None if w.wert is None or not w.einst.get('aktiv') else round(w.wert, 1)
        return aus

    def info(self):
        return {'fleisch': {k: v for k, v in self.werte.items() if k != 'strom'}, 'strom': self.werte.get('strom'),
                'typen': list(self._typen), 'fuehler_fehler': self.fuehler.fehler if any(self._typen) else None,
                'waagen': {str(nr): w.info() for nr, w in self.waagen.items()}, 'mqtt': self.mqtt.status}

    def beenden(self):
        for w in self.waagen.values():
            w.beenden()
        self.mqtt.beenden()
