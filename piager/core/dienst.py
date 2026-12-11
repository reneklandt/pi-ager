# -*- coding: utf-8 -*-
"""
Regeldienst des Pi-Agers: python3 -m piager.core.dienst

Zyklus (alle system.messintervall Sekunden):
  Befehle der Weboberflaeche abarbeiten -> Einstellungen bei Aenderung neu laden -> Reifetabelle anwenden ->
  messen -> Sicherheit (Sensor, Tuer, Netz/Akku, Grenzen) -> Temperatur- und Feuchteregler -> Zeitschaltungen
  -> Relais setzen -> Zustand schreiben, Verlauf speichern, Gelerntes sichern.

Einstellungen werden nur gelesen (ausser Kalibrierung -> feuchte.saettigung). Alles Gelernte liegt in
/var/lib/pi-ager/gelernt.json und ueberlebt Neustarts und Updates.
"""
import json
import logging
import os
import signal
import subprocess
import time

from . import austausch, hardware, kalibrierung, pfade, reifetabelle, sensoren, verlauf, zeitsteuerung
from ..control.feuchte import FeuchteRegler, abs_feuchte
from ..control.temperatur import TemperaturRegler
from ..settings import store

log = logging.getLogger('piager')
GERAETE = tuple(hardware.RELAIS)


def _json_laden(pfad, standard):
    try:
        with open(pfad, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return standard


def _json_speichern(pfad, daten):
    tmp = pfad + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, pfad)


class Dienst:
    def __init__(self, hw=None):
        self.hw = hw or hardware.erzeugen()
        self.sim = isinstance(self.hw, hardware.SimHardware)
        self.uhr = self.hw.jetzt if self.sim else time.time
        self.p_gelernt = pfade.datei(pfade.var(), 'gelernt.json')
        self.p_betrieb = pfade.datei(pfade.var(), 'betrieb.json')
        g = _json_laden(self.p_gelernt, {})
        self.temp = TemperaturRegler(gelernt=g.get('temperatur', {}))
        self.feuchte = FeuchteRegler(gelernt=g.get('feuchte', {}))
        self.kalib = kalibrierung.Kalibrierung()
        self.verlauf = verlauf.Verlauf()
        betrieb = _json_laden(self.p_betrieb, {'laeuft': False})
        self.laeuft = bool(betrieb.get('laeuft'))
        self.start = self.uhr()
        self.stand = None
        self.einst = None
        self.innen = self.aussen = None
        self.sensortypen = None
        self.relais = {g: False for g in GERAETE}
        self.handbetrieb = {}            # {'licht': (an, bis)}
        self.relaistest = None           # (geraet, bis)
        self.meldungen = []              # [{'zeit', 'art', 'text', 'aktiv'}]
        self._aktiv = {}                 # art -> seit
        self._summer_quittiert = set()
        self.abtauen_bis = 0.0
        self.kuehlen_seit = None
        self.bef_seit = None
        self.bef_rh_start = None
        self.letzte_speicherung = 0.0
        self.letztes_aufraeumen = 0.0
        self.letztes_lernsichern = self.uhr()
        self.ende = False

    # ------------------------------------------------------------ Hilfen
    def _betrieb_speichern(self):
        _json_speichern(self.p_betrieb, {'laeuft': self.laeuft, 'zeit': self.uhr()})

    def gelerntes_sichern(self):
        _json_speichern(self.p_gelernt, {'temperatur': self.temp.gelernt, 'feuchte': self.feuchte.gelernt,
                                         'gespeichert': self.uhr()})

    def melden(self, art, aktiv, text=''):
        """Ereignis mit Flanke: nur beim Eintreten und Ende einen Eintrag"""
        jetzt = self.uhr()
        if aktiv and art not in self._aktiv:
            self._aktiv[art] = jetzt
            self.meldungen.append({'zeit': jetzt, 'art': art, 'text': text, 'aktiv': True})
            log.warning('%s: %s', art, text)
        elif not aktiv and art in self._aktiv:
            del self._aktiv[art]
            self.meldungen.append({'zeit': jetzt, 'art': art, 'text': 'behoben', 'aktiv': False})
            log.info('%s behoben', art)
        self.meldungen = self.meldungen[-50:]

    def _einstellungen(self):
        st = store.stand()
        if st != self.stand or self.einst is None:
            self.einst = store.laden()
            self.stand = st
            typen = (self.einst['sensoren']['innen'], self.einst['sensoren']['aussen'])
            if typen != self.sensortypen:
                self.sensortypen = typen
                self.innen = sensoren.Messer(sensoren.erzeugen(typen[0], self.hw))
                self.aussen = sensoren.Messer(sensoren.erzeugen(typen[1], self.hw, aussen=True))
            log.info('Einstellungen geladen')
        return self.einst

    # ------------------------------------------------------------ Befehle
    def befehle(self):
        jetzt = self.uhr()
        for b in austausch.befehle_holen():
            n, w = b['befehl'], b.get('werte', {})
            log.info('Befehl %s %s', n, w)
            if n == 'start':
                self.laeuft = True
                self._betrieb_speichern()
            elif n == 'stop':
                self.laeuft = False
                self.kalib.abbrechen(jetzt, 'Regelung gestoppt')
                self._betrieb_speichern()
            elif n == 'reifetabelle_start':
                try:
                    reifetabelle.starten(w['name'], jetzt, int(w.get('ab_schritt', 1)), float(w.get('ab_stunde', 0)))
                    self.laeuft = True
                    self._betrieb_speichern()
                except (KeyError, ValueError, OSError, store.Fehler) as e:
                    self.melden('reifetabelle', True, f'Start nicht möglich: {e}')
            elif n == 'reifetabelle_stop':
                reifetabelle.stoppen()
            elif n == 'kalibrierung_start':
                if self.laeuft:
                    self.kalib.starten(jetzt)
            elif n == 'kalibrierung_abbruch':
                self.kalib.abbrechen(jetzt)
            elif n == 'relaistest' and w.get('geraet') in GERAETE and not self.laeuft:
                self.relaistest = (w['geraet'], jetzt + min(60, max(1, int(w.get('sekunden', 10)))))
            elif n == 'relaistest_abbruch':
                self.relaistest = None
            elif n in ('licht', 'uv'):
                if w.get('an') is None:
                    self.handbetrieb.pop(n, None)
                else:
                    self.handbetrieb[n] = (bool(w['an']), jetzt + min(1440, max(1, int(w.get('minuten', 30)))) * 60)
            elif n == 'gelerntes_vergessen':
                self.temp.gelernt.clear()
                self.feuchte.gelernt.clear()
                self.gelerntes_sichern()
            elif n == 'summer_aus':
                self.hw.summer(False)
                self._summer_quittiert = set(self._aktiv)

    # ------------------------------------------------------------ Zyklus
    def zyklus(self):
        jetzt = self.uhr()
        self.befehle()
        e = self._einstellungen()
        wirksam, tabelle = reifetabelle.auswerten(e, jetzt)
        if tabelle and tabelle.get('ende'):
            reifetabelle.stoppen()
            self.melden('reifetabelle_ende', True, f"Reifetabelle {tabelle['name']} abgeschlossen")
        b, pt, pf = wirksam['betrieb'], wirksam['temperatur'], wirksam['feuchte']
        modus, soll_t, soll_rh = int(b['modus']), b['soll_temperatur'], b['soll_feuchte']

        t, rh = self.innen.lesen()
        ta, rha = self.aussen.lesen() if self.aussen else (None, None)
        ein = self.hw.eingaenge()
        r = {g: False for g in GERAETE}

        sensor_ok = t is not None
        self.melden('sensor', self.laeuft and not sensor_ok,
                    f'Schranksensor liefert keine Werte ({self.innen.letzter_fehler})')
        self.melden('netz', not ein['netz_ok'], 'Netzausfall - Pi-Ager läuft auf USV')
        self.melden('akku', not ein['akku_ok'], 'USV-Akku leer')
        self.melden('tuer', not ein['tuer_zu'], 'Tür offen')
        if sensor_ok:
            g = e['grenzen']
            self.melden('temp_max', t > g['temp_max'], f'Temperatur {t:.1f} °C über {g["temp_max"]} °C')
            self.melden('temp_min', t < g['temp_min'], f'Temperatur {t:.1f} °C unter {g["temp_min"]} °C')

        info_t, info_f = {}, {}
        if self.relaistest:
            geraet, bis = self.relaistest
            if jetzt < bis and not self.laeuft:
                r[geraet] = True
            else:
                self.relaistest = None
        elif self.laeuft and sensor_ok:
            # Temperatur
            kuehlen, heizen = self.temp.schritt(jetzt, t, ta, soll_t, pt, modus)
            if kuehlen:
                self.kuehlen_seit = self.kuehlen_seit or jetzt
            else:
                self.kuehlen_seit = None
            if pt['abtauen_nach'] and self.kuehlen_seit and jetzt - self.kuehlen_seit >= pt['abtauen_nach'] * 60:
                self.abtauen_bis = jetzt + pt['abtauen_dauer'] * 60
                self.kuehlen_seit = None
            abtauen = jetzt < self.abtauen_bis and t < soll_t + pt['hysterese_sekundaer'] / 2.0
            if abtauen:
                kuehlen = False
                self.temp.kuehlen = False
            elif self.abtauen_bis and jetzt < self.abtauen_bis:
                self.abtauen_bis = 0.0       # zu warm geworden: Abtauen vorzeitig beenden
            r['kuehlen'], r['heizung'] = kuehlen, heizen
            info_t = dict(self.temp.info, abtauen=abtauen)

            # Feuchte
            aussen_abs = abs_feuchte(ta, rha) if ta is not None and rha is not None else None
            kal = self.kalib.schritt(jetzt, rh, t)
            bef, abl, ent = self.feuchte.schritt(jetzt, rh, t, soll_rh, pf, modus, kuehlen, aussen_abs,
                                                 pt['lern_intervall'], kalibrierung=kal, soll_t=soll_t, aussen_t=ta)
            r['befeuchter'], r['abluft'], r['entfeuchter'] = bef, abl, ent
            info_f = self.feuchte.info
            self.melden('zu_feucht', info_f.get('zu_feucht_min', 0) >= 60,
                        'Feuchte seit über 1 h über dem Sollband - keine Abluft/kein Entfeuchter vorhanden')

            # Befeuchterueberwachung
            g = e['grenzen']
            if bef:
                if self.bef_seit is None:
                    self.bef_seit, self.bef_rh_start = jetzt, rh
                zu_lange = jetzt - self.bef_seit >= g['befeuchter_wartezeit'] * 60
                self.melden('befeuchter', g['befeuchter_ueberwachung'] and zu_lange
                            and rh < soll_rh - g['befeuchter_toleranz'] and rh <= self.bef_rh_start + 1,
                            'Feuchte steigt trotz Befeuchter nicht (Wassertank prüfen)')
            else:
                self.bef_seit = None
                self.melden('befeuchter', False)

            # Zeitschaltungen
            lu = wirksam['luft']
            r['umluft'] = (zeitsteuerung.zyklus(jetzt, self.start, lu['umluft_ein'], lu['umluft_aus'])
                           or kuehlen or heizen or bef or ent)
            r['abluft'] = r['abluft'] or zeitsteuerung.zyklus(jetzt, self.start, lu['abluft_ein'], lu['abluft_aus'])
        else:
            self.temp.kuehlen = self.temp.heizen = False
            self.feuchte.befeuchten = self.feuchte.entfeuchten = False
            if self.kalib.aktiv:
                self.kalib.abbrechen(jetzt, 'Sensor ausgefallen' if self.laeuft else 'Regelung aus')

        # Licht und UV laufen unabhaengig von der Regelung
        li = e['licht']
        if not self.relaistest:
            r['licht'] = zeitsteuerung.licht(jetzt, self.start, li['licht_modus'], li['licht_ein'], li['licht_aus'],
                                             li['licht_start'])
            r['uv'] = zeitsteuerung.licht(jetzt, self.start, li['uv_modus'], li['uv_ein'], li['uv_aus'], li['uv_start'])
            for n in ('licht', 'uv'):
                if n in self.handbetrieb:
                    an, bis = self.handbetrieb[n]
                    if jetzt < bis:
                        r[n] = an
                    else:
                        del self.handbetrieb[n]
        if not ein['tuer_zu']:
            r['uv'] = False                  # UV nie bei offener Tuer

        for g_, an in r.items():
            self.hw.setze(g_, an)
        self.relais = r
        alarm = any(a in self._aktiv for a in ('temp_max', 'temp_min', 'sensor', 'befeuchter'))
        self.hw.summer(alarm and not set(self._aktiv) <= self._summer_quittiert)

        # USV-Akku leer: geordnet herunterfahren (nur echte Hardware)
        if not ein['akku_ok'] and e['grenzen']['akku_abschalten'] and not self.sim:
            log.error('USV-Akku leer - fahre herunter')
            self.gelerntes_sichern()
            self.hw.alles_aus()
            subprocess.run(['systemctl', 'poweroff'], check=False)
            self.ende = True

        werte = {'t': t, 'rh': rh, 't_aussen': ta, 'rh_aussen': rha, 'soll_t': soll_t, 'soll_rh': soll_rh}
        if jetzt - self.letzte_speicherung >= e['system']['speichern_alle'] and t is not None:
            self.verlauf.speichern(jetzt, werte, r)
            self.letzte_speicherung = jetzt
        if jetzt - self.letztes_aufraeumen >= 86400:
            self.verlauf.aufraeumen(jetzt - e['grenzen']['verlauf_tage'] * 86400)
            self.letztes_aufraeumen = jetzt
        if jetzt - self.letztes_lernsichern >= 600:
            self.gelerntes_sichern()
            self.letztes_lernsichern = jetzt

        austausch.zustand_schreiben({
            'zeit': jetzt, 'laeuft': self.laeuft, 'modus': modus, 'messwerte': werte,
            'abs_innen': round(abs_feuchte(t, rh), 2) if sensor_ok and rh is not None else None,
            'relais': r, 'eingaenge': ein, 'temperatur': info_t, 'feuchte': info_f,
            'reifetabelle': tabelle, 'kalibrierung': self.kalib.info(jetzt), 'meldungen': self.meldungen[-20:],
            'aktive_meldungen': sorted(self._aktiv), 'relaistest': self.relaistest[0] if self.relaistest else None,
            'handbetrieb': {k: v[0] for k, v in self.handbetrieb.items()}, 'gelernt':
                {'temperatur': self.temp.gelernt, 'feuchte': self.feuchte.gelernt},
            'stand_einstellungen': self.stand, 'simulation': self.sim})

    def laufen(self):
        def stop(*_):
            self.ende = True
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        log.info('Regeldienst gestartet (%s)', 'Simulation' if self.sim else 'GPIO')
        try:
            while not self.ende:
                beginn = time.monotonic()
                try:
                    self.zyklus()
                except Exception:          # ein Fehler darf die Regelung nicht beenden - aber sicher abschalten
                    log.exception('Fehler im Regelzyklus')
                    self.hw.alles_aus()
                intervall = (self.einst or store.laden())['system']['messintervall']
                if self.sim:
                    intervall /= max(1.0, self.hw.tempo)
                time.sleep(max(0.05, intervall - (time.monotonic() - beginn)))
        finally:
            self.gelerntes_sichern()
            self.hw.schliessen()
            log.info('Regeldienst beendet')


def main():
    logging.basicConfig(level=os.environ.get('PIAGER_LOG', 'INFO'), format='%(asctime)s %(levelname)s %(message)s')
    Dienst().laufen()


if __name__ == '__main__':
    main()
