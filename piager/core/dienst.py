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
import collections
import json
import logging
import os
import signal
import socket
import subprocess
import time

from . import (anzeige, austausch, hardware, kalibrierung, kompressor_statistik, pfade, reifetabelle, schrankkalibrierung, sensoren, verlauf,
               zeitsteuerung, zubehoer)
from ..control import kennlinie
from ..control.abtauen import Abtauen
from ..control.feuchte import FeuchteRegler, abs_feuchte
from . import benachrichtigung, meldungslog
from ..control.temperatur import TemperaturRegler
from ..settings import store

log = logging.getLogger('piager')
PENDEL_GRENZE = 24        # Be-/Entfeuchten-Wechsel in 24 h, ab denen der Hinweis kommt (Modell Winter: ~35/24 h)
GERAETE = tuple(hardware.RELAIS)
GERAETE_NAMEN = {'heizung': 'Heizung', 'kuehlen': 'Kühlung', 'befeuchter': 'Befeuchter', 'abluft': 'Abluft',
                 'umluft': 'Umluft', 'uv': 'UV-Licht', 'licht': 'Licht', 'entfeuchter': 'Entfeuchter'}
NOTBETRIEB_FENSTER = 6 * 3600     # s: Kuehlanteil aus den letzten 6 h
MF_SPIELRAUM = 2.0                # °C: Messung max. Feuchte - Kompressor/Heizung erst ab dieser Abweichung vom Soll
BEFEHL_PRUEFEN = 0.15                 # s: so oft wird zwischen zwei Zyklen nach Befehlen gesehen


def systemd_melden(text):
    """sd_notify ohne Zusatzpaket: WATCHDOG=1 je Regelzyklus. Haengt der Dienst (I2C/SPI blockiert), bleibt die
    Meldung aus und systemd startet ihn nach WatchdogSec neu - beim Start gehen alle Relais aus (neu 1.7.3)."""
    ziel = os.environ.get('NOTIFY_SOCKET')
    if not ziel:
        return False
    if ziel.startswith('@'):
        ziel = '\0' + ziel[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(ziel)
            s.sendall(text.encode())
        return True
    except OSError:
        return False
BEFEHL_MIN_ABSTAND = 0.5              # s: mindestens so lange liegt zwischen zwei Zyklen
NETZ_MAX = 6 * 3600              # laengster Netzausfall, danach gilt das Signal als unplausibel
NOTBETRIEB_TAKT = 20 * 60         # s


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



def verriegeln(r):
    """Harte Verriegelung direkt vor den Relais - gilt unabhaengig von allen Einstellungen.
    Kuehlen senkt die Feuchte; Befeuchten dabei wuerde am kalten Verdampfer sofort kondensieren
    (Vereisung, Nebel). Kuehlen und Heizen gegeneinander, Be- und Entfeuchten gegeneinander sind sinnlos."""
    r = dict(r)
    for a, b in (('kuehlen', 'heizung'), ('kuehlen', 'befeuchter'), ('befeuchter', 'entfeuchter')):
        if r.get(a) and r.get(b):
            log.warning('Verriegelung: %s und %s gleichzeitig angefordert - %s bleibt aus', a, b, b)
            r[b] = False
    return r

def _wert_text(f, wert):
    if f is not None and f.typ == 'bool':
        return 'an' if wert else 'aus'
    if f is not None and f.typ == 'choice':
        return next((str(t) for v, t in f.auswahl if v == wert), str(wert))
    text = str(wert)
    return text if len(text) <= 40 else text[:37] + '…'


def einstellungs_aenderungen(alt, neu, hoechstens=6):
    """Kurzer Text, was sich zwischen zwei Einstellungsstaenden geaendert hat; Kennwoerter und Adressen mit
    Zugangsdaten ohne Wert. Leer, wenn nichts Sichtbares geaendert wurde."""
    from ..settings import schema
    teile = []
    for gruppe in sorted(set(alt) | set(neu)):
        a, n = alt.get(gruppe), neu.get(gruppe)
        if not isinstance(a, dict) or not isinstance(n, dict):
            if a != n and gruppe not in ('stand', 'version', 'schema_version'):
                teile.append(gruppe)
            continue
        for name in sorted(set(a) | set(n)):
            if a.get(name) == n.get(name):
                continue
            try:
                f = schema.feld(gruppe, name)
            except KeyError:
                f = None
            label = f.label if f is not None else f'{gruppe}.{name}'
            geheim = (f is not None and f.typ == 'secret') or any(
                isinstance(x, str) and '://' in x and '@' in x for x in (a.get(name), n.get(name)))
            if geheim or (f is not None and f.typ == 'ereignisse') or isinstance(n.get(name), (dict, list)):
                teile.append(f'{label} geändert')
            else:
                teile.append(f'{label} {_wert_text(f, a.get(name))} → {_wert_text(f, n.get(name))}')
    if len(teile) > hoechstens:
        teile = teile[:hoechstens] + [f'und {len(teile) - hoechstens} weitere']
    return '; '.join(teile)


class Dienst:
    def __init__(self, hw=None):
        self.hw = hw or hardware.erzeugen()
        self.sim = isinstance(self.hw, hardware.SimHardware)
        self.uhr = self.hw.jetzt if self.sim else time.time
        self.p_gelernt = pfade.datei(pfade.var(), 'gelernt.json')
        self.p_betrieb = pfade.datei(pfade.var(), 'betrieb.json')
        self.p_aktiv = pfade.datei(pfade.var(), 'meldungen_aktiv.json')
        g = _json_laden(self.p_gelernt, {})
        self.temp = TemperaturRegler(gelernt=g.get('temperatur', {}))
        self.temp.fortsetzen(g.get('temperatur_laufend'), self.uhr(), g.get('gespeichert'))
        self.feuchte = FeuchteRegler(gelernt=g.get('feuchte', {}))
        self.abtau = Abtauen()
        self.abtau.laden(g.get('abtauen'))
        self.p_stunden = pfade.datei(pfade.var(), 'betriebsstunden.json')
        self.stunden = _json_laden(self.p_stunden, {})       # Sekunden je Geraet + 'pi_ager' (wie time_meter)
        self._letzter_zyklus = None
        self._letzter_stand = None
        self.mittel_t = collections.deque(maxlen=40)
        self.mittel_rh = collections.deque(maxlen=40)
        self.schalter_zu = None
        self.kalib = kalibrierung.Kalibrierung()
        self.skal = schrankkalibrierung.SchrankKalibrierung()
        self._skal_auto_geprueft = False
        self.verlauf = verlauf.Verlauf()
        self.zub = zubehoer.Zubehoer(self.hw, self.uhr, self.sim)
        if self.sim and not self.hw.manuell:
            # Emulator im Zeitraffer: die Modellzeit laeuft der Uhr voraus. Nach einem Neustart dort weitermachen,
            # sonst landen neue Messwerte zwischen den alten.
            letzte = self.verlauf.letzte_zeit()
            if letzte and letzte > self.hw.jetzt():
                self.hw.zeit_setzen(letzte + 60)
        betrieb = _json_laden(self.p_betrieb, {'laeuft': False})
        self.laeuft = bool(betrieb.get('laeuft'))
        self.start = self.uhr()
        self.stand = None
        self.einst = None
        self.innen = self.aussen = None
        self.sensortypen = None
        self.relais = {g: False for g in GERAETE}
        self.handbetrieb = {}            # {'licht': (an, bis)}
        self.webcam_licht_bis = 0.0      # Kurzlicht fuer Webcam-Bilder, getrennt vom Licht-Knopf
        self.relaistest = None           # (geraet, bis)
        self._kal_gemeldet = None        # zuletzt gemeldetes Ergebnis der Feuchtemessung
        self.meldungen = meldungslog.letzte(50)   # [{'zeit', 'art', 'text', 'aktiv'}], dauerhaft in meldungen.jsonl
        # art -> seit; dauerhaft, damit ein Neustart (Update, Stromausfall) bestehende Stoerungen nicht erneut
        # meldet und verschickt (am echten Pi-Ager 18.12.2026: „Batterie schwach“ nach jedem Update)
        self._aktiv = {k: float(v) for k, v in _json_laden(self.p_aktiv, {}).items()
                       if isinstance(k, str) and isinstance(v, (int, float))}
        self._summer_quittiert = set()
        self.bote = benachrichtigung.Bote(uhr=self.uhr)
        self.summer = benachrichtigung.Summer(self.hw)
        self.bef_seit = None
        self._entprell = {'akku_ok': 0, 'netz_ok': 0}   # Original: bat_low_count_max = 3
        self._ein_stabil = {'akku_ok': True, 'netz_ok': True}
        self._netz_gesehen = False      # Netzsignal seit dem Start schon einmal ok (sonst kein Abschalten)
        self._netz_weg_seit = None
        self.stunde = collections.deque()          # (zeit, t, rh, t_aussen, rh_aussen) fuer den Anzeige-Durchschnitt
        self._stunde_gefuellt = False
        self.kompressor = None                     # Statistik der letzten 24 h (alle 5 min neu)
        self._kompressor_zeit = 0.0
        self._kuehlen_seit = None
        self.kuehl_verlauf = collections.deque()  # (zeit, kuehlen) der letzten 6 h fuer den Notbetrieb
        self._sensor_weg_seit = None
        self._notbetrieb_anteil = 0.0
        self.bef_rh_start = None
        self.feuchte_wechsel = collections.deque()   # Zeitpunkte Be-<->Entfeuchten der letzten 24 h
        self._feuchte_richtung = None
        self.letzte_speicherung = 0.0
        self._letzte_maske = None          # Schaltwechsel sofort speichern (genaue Schaltzeiten im Diagramm)
        self.letztes_aufraeumen = 0.0
        self.letztes_lernsichern = self.uhr()
        self.ende = False

    # ------------------------------------------------------------ Hilfen
    def _betrieb_speichern(self):
        _json_speichern(self.p_betrieb, {'laeuft': self.laeuft, 'zeit': self.uhr()})

    def _stunde_vorfuellen(self, jetzt, fenster):
        try:
            for z in self.verlauf.lesen(jetzt - fenster, jetzt - 1, punkte=int(fenster / 60)):
                if z['t'] is not None:
                    self.stunde.append((z['zeit'], z['t'], z['rh'], z['t_aussen'], z['rh_aussen']))
        except Exception as fehler:                       # Verlauf fehlt oder defekt: Mittel baut sich neu auf
            log.warning('Verlauf für den Durchschnitt nicht lesbar: %s', fehler)

    def gelerntes_sichern(self):
        _json_speichern(self.p_gelernt, {'temperatur': self.temp.gelernt, 'feuchte': self.feuchte.gelernt,
                                         'abtauen': self.abtau.speichern(), 'gespeichert': self.uhr(),
                                         'temperatur_laufend': self.temp.laufend()})
        _json_speichern(self.p_stunden, self.stunden)

    def _feuchte_pendeln(self, jetzt, pf, ta, soll_t):
        """Hinweis, wenn sich Be- und Entfeuchten beim Heizen oft abwechseln (Modell Winter: 3 °C außen, 16 °C Soll).
        Ursache: Nach jedem Heizen kuehlt der Schrank von selbst ab, die relative Feuchte steigt ohne Wasserzufuhr.
        Abhilfe ist die Einstellung „Feuchte auf Solltemperatur beziehen: beim Heizen“."""
        richtung = 'bef' if self.feuchte.befeuchten else 'ent' if self.feuchte.entfeuchten else None
        if richtung and richtung != self._feuchte_richtung:
            if self._feuchte_richtung is not None:
                self.feuchte_wechsel.append(jetzt)
            self._feuchte_richtung = richtung
        while self.feuchte_wechsel and jetzt - self.feuchte_wechsel[0] > 86400:
            self.feuchte_wechsel.popleft()
        n = len(self.feuchte_wechsel)
        bezug = pf.get('auf_solltemperatur', 'aus')
        heizt = self.temp.richtung == 'heizen' and ta is not None and ta <= soll_t - 3
        aktiv = 'feuchte_pendelt' in self._aktiv
        an = bezug in ('aus', False) and pf.get('entfeuchten_mit') != 'keins' and (
            n >= PENDEL_GRENZE and heizt if not aktiv else n >= PENDEL_GRENZE // 2)
        self.melden('feuchte_pendelt', an,
                    f'Befeuchter und Entfeuchtung haben sich in 24 h {n}-mal abgewechselt. Beim Heizen hilft die '
                    'Einstellung „Feuchte auf Solltemperatur beziehen: beim Heizen“ (Einstellungen → Feuchte).')

    def melden(self, art, aktiv, text=''):
        """Ereignis mit Flanke: nur beim Eintreten und Ende einen Eintrag"""
        jetzt = self.uhr()
        if aktiv and art not in self._aktiv:
            self._aktiv[art] = jetzt
            self._aktiv_speichern()
            self._meldung({'zeit': jetzt, 'art': art, 'text': text, 'aktiv': True})
            log.warning('%s: %s', art, text)
            self.benachrichtigen(art, text)
        elif not aktiv and art in self._aktiv:
            del self._aktiv[art]
            self._aktiv_speichern()
            self._meldung({'zeit': jetzt, 'art': art, 'text': 'behoben', 'aktiv': False})
            log.info('%s behoben', art)
            self.benachrichtigen(art, '', behoben=True)

    def _aktiv_speichern(self):
        try:
            _json_speichern(self.p_aktiv, self._aktiv)
        except OSError as e:
            log.warning('Aktive Meldungen nicht speicherbar: %s', e)

    def _meldung(self, eintrag):
        """Meldung fuer die Uebersicht (letzte 50) und dauerhaft fuer System -> Protokoll"""
        self.meldungen.append(eintrag)
        self.meldungen = self.meldungen[-50:]
        try:
            meldungslog.anhaengen(eintrag)
        except OSError as e:
            log.warning('Meldungsprotokoll nicht schreibbar: %s', e)

    def benachrichtigen(self, art, text, behoben=False):
        """E-Mail/Pushover/Telegram und Summermuster je Ereignis (Original: handle_event)"""
        try:
            muster = self.bote.melden(self.einst or store.laden(), art, text, behoben)
            if muster in benachrichtigung.MUSTER:
                self.summer.muster(muster)
        except Exception:                  # Benachrichtigung darf die Regelung nie stoeren
            log.exception('Benachrichtigung %s', art)

    def _herzschlag(self):
        """Monitor64: Zustand und kurzer Stand (Herzschlag)"""
        try:
            e = self.einst or store.laden()
            if not e.get('benachrichtigung', {}).get('monitor64_url'):
                return
            z = self._letzter_stand or {}
            text = 'Regelung läuft' if self.laeuft else 'Regelung gestoppt'
            if z.get('t') is not None:
                text += f" · {z['t']:.1f} °C".replace('.', ',')
            if z.get('rh') is not None:
                text += f" · {z['rh']:.0f} %"
            self.bote.herzschlag(e, text)
        except Exception:                  # Benachrichtigung darf die Regelung nie stoeren
            log.exception('Monitor64')

    def _skal_starten(self, jetzt, t, ausloeser):
        e = self._einstellungen()
        if self.skal.aktiv:
            self._skal_meldung(jetzt, 'Kalibrierung läuft bereits oder ist unterbrochen – fortsetzen oder abbrechen')
            return
        try:
            p = dict(e['kalibrierung'], hysterese=e['temperatur']['hysterese_primaer'])
            if p.get('temperaturen', 'kennlinie') == 'kennlinie':
                p['stufen'] = schrankkalibrierung.stufen_aus_kennlinie(e['temperatur']['kennlinie'])
            self.skal.starten(jetzt, p, t, ausloeser=ausloeser, ta=(self._letzter_stand or {}).get('t_aussen'))
        except ValueError as fehler:
            self._meldung({'zeit': jetzt, 'art': 'kalibrierung', 'aktiv': False,
                                   'text': f'Kalibrierung nicht gestartet: {fehler}'})
            return
        self.kalib.abbrechen(jetzt, 'Schrank-Kalibrierung gestartet')
        self.laeuft = True
        self._betrieb_speichern()
        text = f"Kalibrierung gestartet ({ausloeser}): {', '.join(f'{z:g}' for z in self.skal.stufen)} °C"
        self._meldung({'zeit': jetzt, 'art': 'kalibrierung', 'aktiv': False, 'text': text})
        log.info(text)

    def _ereignis(self, jetzt, art, text):
        """Bedienschritt oder Ablauf (Start, Stopp, Messung, Handbetrieb ...) als Eintrag unter Meldungen"""
        self._meldung({'zeit': jetzt, 'art': art, 'aktiv': False, 'text': text})
        log.info('%s: %s', art, text)

    def _kal_pruefen(self, jetzt):
        """Ende der Messung der maximalen Feuchte (fertig, Zeitgrenze oder abgebrochen) einmal melden"""
        erg = self.kalib.ergebnis
        if erg is None or erg is self._kal_gemeldet:
            return
        self._kal_gemeldet = erg
        if erg.get('status') == 'abgebrochen':
            text = f"Messung der maximalen Feuchte abgebrochen: {erg.get('grund', '')}"
        else:
            dauer = (erg['ende'] - erg['start']) / 60
            text = (f"Messung der maximalen Feuchte {'beendet (Zeitgrenze)' if erg['status'] == 'zeitlimit' else 'fertig'}"
                    f" nach {dauer:.0f} min: höchster Wert {erg['hoechst']:g} %, Mittel zum Schluss "
                    f"{erg['feuchte']:g} % bei {erg['temperatur']:g} °C"
                    f" – Sättigung {erg['alt']} → {erg['neu']} %")
        self._ereignis(jetzt, 'kalibrierung', text)
        self.benachrichtigen('kalibrierung', text)

    def _skal_meldung(self, jetzt, text):
        self._meldung({'zeit': jetzt, 'art': 'kalibrierung', 'aktiv': False, 'text': text})
        log.info(text)

    def _skal_pause(self, jetzt, grund):
        if self.skal.pausieren(jetzt, grund):
            self._skal_meldung(jetzt, f'Kalibrierung unterbrochen: {grund}')

    def _skal_weiter(self, jetzt, t):
        tr = self.temp
        if self.skal.fortsetzen(jetzt, t, tr.kuehlen, tr._seit.get('kuehlen', -1e9), tr._aus_seit.get('kuehlen', -1e9)):
            self._skal_meldung(jetzt, 'Kalibrierung fortgesetzt')

    def _skal_ende(self, jetzt, e, pt, pf):
        erg = self.skal.ergebnis or {}
        if erg.get('status') == 'fertig':
            if e['kalibrierung']['uebernehmen']:
                self.skal.uebernehmen(self.temp, self.feuchte, pt['hysterese_primaer'],
                                      pf['hysterese_befeuchten'], pt.get('kennlinie'))
                self.gelerntes_sichern()
            dauer = (erg['ende'] - erg['start']) / 3600
            text = (f"Kalibrierung abgeschlossen nach {dauer:.1f} h"
                    + (' – Startwerte übernommen' if erg.get('uebernommen') else ' – Ergebnis unter System übernehmen'))
        else:
            text = f"Kalibrierung abgebrochen: {erg.get('grund', '')}"
        self._meldung({'zeit': jetzt, 'art': 'kalibrierung', 'aktiv': False, 'text': text})
        self.benachrichtigen('kalibrierung', text)

    def _einstellungen(self):
        st = store.stand()
        if st != self.stand or self.einst is None:
            alt = self.einst
            self.einst = store.laden()
            self.stand = st
            if alt is not None:
                aenderungen = einstellungs_aenderungen(alt, self.einst)
                if aenderungen:
                    self._ereignis(self.uhr(), 'einstellungen', 'Einstellungen geändert: ' + aenderungen)
            typen = (self.einst['sensoren']['innen'], self.einst['sensoren']['aussen'])
            if typen != self.sensortypen:
                self.sensortypen = typen
                self.innen = sensoren.Messer(sensoren.sicher_erzeugen(typen[0], self.hw))
                self.aussen = sensoren.Messer(sensoren.sicher_erzeugen(typen[1], self.hw, aussen=True))
            log.info('Einstellungen geladen')
        return self.einst

    # ------------------------------------------------------------ Befehle
    def befehle(self):
        jetzt = self.uhr()
        for b in austausch.befehle_holen():
            n, w = b['befehl'], b.get('werte', {})
            log.info('Befehl %s %s', n, w)
            if n == 'start':
                if not self.laeuft:
                    self._ereignis(jetzt, 'betrieb', 'Regelung gestartet')
                self.laeuft = True
                self._betrieb_speichern()
            elif n == 'stop':
                if self.laeuft:
                    self._ereignis(jetzt, 'betrieb', 'Regelung gestoppt')
                self.laeuft = False
                self.kalib.abbrechen(jetzt, 'Regelung gestoppt')
                self._skal_pause(jetzt, 'Regelung gestoppt')
                self._betrieb_speichern()
            elif n == 'reifetabelle_start':
                try:
                    reifetabelle.starten(w['name'], jetzt, int(w.get('ab_schritt', 1)), float(w.get('ab_stunde', 0)))
                    self._ereignis(jetzt, 'betrieb', f"Reifetabelle {w['name']} gestartet"
                                   + (f" ab Schritt {int(w['ab_schritt'])}" if int(w.get('ab_schritt', 1)) > 1 else ''))
                    self.laeuft = True
                    self._betrieb_speichern()
                except (KeyError, ValueError, OSError, store.Fehler) as e:
                    self.melden('reifetabelle', True, f'Start nicht möglich: {e}')
            elif n == 'reifetabelle_stop':
                if reifetabelle.laden():
                    self._ereignis(jetzt, 'betrieb', 'Reifetabelle beendet')
                reifetabelle.stoppen()
            elif n == 'kalibrierung_start':
                if self.skal.aktiv:
                    self._ereignis(jetzt, 'kalibrierung', 'Messung der maximalen Feuchte nicht gestartet: '
                                   'Schrank-Kalibrierung läuft oder ist unterbrochen')
                elif self.laeuft and not self.kalib.aktiv:
                    self.kalib.starten(jetzt)
                    self._ereignis(jetzt, 'kalibrierung', 'Messung der maximalen Feuchte gestartet: Befeuchter läuft, '
                                   'bis die Feuchte nicht mehr steigt (30 bis 180 min); Kompressor und Heizung '
                                   'ruhen, solange die Temperatur höchstens 2 °C vom Soll abweicht')
                elif not self.laeuft:
                    self._ereignis(jetzt, 'kalibrierung', 'Messung der maximalen Feuchte nicht gestartet: Regelung ist aus')
            elif n == 'kalibrierung_abbruch':
                self.kalib.abbrechen(jetzt)
            elif n == 'schrankkalibrierung_start':
                t = (self._letzter_stand or {}).get('t')
                if t is None:
                    self._meldung({'zeit': jetzt, 'art': 'kalibrierung', 'aktiv': False,
                                           'text': 'Kalibrierung nicht gestartet: keine Temperatur vom Schranksensor'})
                elif self.kalib.aktiv:
                    self._skal_meldung(jetzt, 'Kalibrierung nicht gestartet: Messung der maximalen Feuchte läuft noch')
                else:
                    self._skal_starten(jetzt, t, 'Knopf')
            elif n == 'schrankkalibrierung_abbruch':
                if self.skal.aktiv:
                    self.skal.abbrechen(jetzt)
                    self._skal_meldung(jetzt, 'Kalibrierung abgebrochen')
            elif n == 'schrankkalibrierung_pause':
                self._skal_pause(jetzt, 'von Hand unterbrochen')
            elif n == 'schrankkalibrierung_weiter':
                t = (self._letzter_stand or {}).get('t')
                if t is None:
                    self._skal_meldung(jetzt, 'Kalibrierung nicht fortgesetzt: keine Temperatur vom Schranksensor')
                else:
                    if not self.laeuft:
                        self.laeuft = True
                        self._betrieb_speichern()
                    self._skal_weiter(jetzt, t)
            elif n == 'schrankkalibrierung_uebernehmen':
                e = self.einst or store.laden()
                pt, pf = kennlinie.anwenden(e['temperatur'], e['feuchte'], e['betrieb']['soll_temperatur'])
                if self.skal.uebernehmen(self.temp, self.feuchte, pt['hysterese_primaer'],
                                      pf['hysterese_befeuchten'], pt.get('kennlinie')):
                    self.gelerntes_sichern()
                    self._ereignis(jetzt, 'kalibrierung', 'Kalibrierergebnis als Startwerte übernommen')
            elif n == 'schrankkalibrierung_rueckgaengig':
                if self.skal.rueckgaengig(self.temp, self.feuchte):
                    self.gelerntes_sichern()
                    self._ereignis(jetzt, 'kalibrierung', 'Startwerte von vor der Kalibrierung wiederhergestellt')
            elif n == 'relaistest' and w.get('geraet') in GERAETE and not self.laeuft:
                sek = min(60, max(1, int(w.get('sekunden', 10))))
                if not self.relaistest or self.relaistest[0] != w['geraet']:     # Verlaengern ohne neuen Eintrag
                    self._ereignis(jetzt, 'relaistest', f"Relaistest {GERAETE_NAMEN.get(w['geraet'], w['geraet'])} ({sek} s)")
                self.relaistest = (w['geraet'], jetzt + sek)
            elif n == 'relaistest':
                if self.laeuft and w.get('geraet') in GERAETE:
                    self._ereignis(jetzt, 'relaistest', 'Relaistest nicht möglich: Regelung läuft')
            elif n == 'relaistest_abbruch':
                if self.relaistest:
                    self._ereignis(jetzt, 'relaistest', 'Relaistest beendet')
                self.relaistest = None
            elif n == 'licht' and w.get('webcam'):
                # Webcam-Bild: Licht kurz an, ohne den Handbetrieb (Licht-Knopf) zu beruehren
                self.webcam_licht_bis = max(self.webcam_licht_bis, jetzt + min(120, max(1, int(w.get('sekunden', 15)))))
            elif n in ('licht', 'uv'):
                name = 'Licht' if n == 'licht' else 'UV-Licht'
                if w.get('an') is None:
                    if n in self.handbetrieb:
                        self._ereignis(jetzt, 'handbetrieb', f'{name} wieder nach Einstellung')
                    self.handbetrieb.pop(n, None)
                    if n == 'licht':
                        self.webcam_licht_bis = 0.0
                else:
                    if w.get('sekunden') is not None:      # Webcam-Bild: Licht kurz an
                        dauer = min(120, max(1, int(w['sekunden'])))
                    else:
                        dauer = min(1440, max(1, int(w.get('minuten', 30)))) * 60
                    if w.get('sekunden') is None:
                        self._ereignis(jetzt, 'handbetrieb', f"{name} von Hand {'an' if w['an'] else 'aus'} für {dauer // 60} min")
                    self.handbetrieb[n] = (bool(w['an']), jetzt + dauer)
            elif n == 'gelerntes_vergessen':
                self.temp.gelernt.clear()
                self.feuchte.gelernt.clear()
                self.abtau.laden({'vorgaenge': [], 'bezug': None, 'letztes_ende': None, 'anzahl': self.abtau.anzahl})
                self.gelerntes_sichern()
                self._ereignis(jetzt, 'betrieb', 'Gelernte Werte zurückgesetzt')
            elif n == 'stunden_zuruecksetzen' and w.get('geraet') in GERAETE:
                self.stunden[w['geraet']] = 0
                _json_speichern(self.p_stunden, self.stunden)
                self._ereignis(jetzt, 'wartung', f"Betriebsstunden {GERAETE_NAMEN.get(w['geraet'], w['geraet'])} zurückgesetzt")
                self.melden('wartung', False)
            elif n == 'sollwerte':
                # Display (Original Nextion Seite 17/19): nicht, solange eine Reifetabelle die Sollwerte setzt
                if not reifetabelle.laden():
                    neu = {k: w[k] for k in ('soll_temperatur', 'soll_feuchte', 'modus') if k in w}
                    try:
                        store.aendern({'betrieb': neu})
                    except store.Fehler as fehler:
                        log.warning('Sollwerte vom Display abgelehnt: %s', fehler)
            elif n in ('waage_tara', 'waage_kalibrieren'):
                if n == 'waage_tara':
                    self._ereignis(jetzt, 'waage', f"Waage {w.get('waage', '')} tariert")
                self.zub.befehl(n, w)
            elif n == 'summer_aus':
                self.summer.dauernd(False)
                self._summer_quittiert = set(self._aktiv)

    # ------------------------------------------------------------ Zyklus
    def zyklus(self):
        jetzt = self.uhr()
        dt = 0.0 if self._letzter_zyklus is None else min(300.0, max(0.0, jetzt - self._letzter_zyklus))
        self._letzter_zyklus = jetzt
        self.befehle()
        self._kal_pruefen(jetzt)
        e = self._einstellungen()
        try:
            self.zub.einstellen(e)
        except Exception:
            log.exception('Zubehör einstellen')
        wirksam, tabelle = reifetabelle.auswerten(e, jetzt)
        if tabelle and tabelle.get('ende'):
            reifetabelle.stoppen()
            self.melden('reifetabelle_ende', True, f"Reifetabelle {tabelle['name']} abgeschlossen")
        b = wirksam['betrieb']
        modus, soll_t, soll_rh = int(b['modus']), b['soll_temperatur'], b['soll_feuchte']
        pt, pf = kennlinie.anwenden(wirksam['temperatur'], wirksam['feuchte'], soll_t)
        g, se, sy = e['grenzen'], e['sensoren'], e['system']

        t, rh = self.innen.lesen()
        ta, rha = self.aussen.lesen() if self.aussen else (None, None)
        if rh is not None:
            rh = round(min(100.0, max(0.0, rh + se['feuchte_versatz_innen'])), 1)
        if rha is not None:
            rha = round(min(100.0, max(0.0, rha + se['feuchte_versatz_aussen'])), 1)
        ein = self.hw.eingaenge()
        if ein['netz_ok']:
            self._netz_gesehen = True    # roh gemessen; der entprellte Wert startet mit "ok"
        # USV-Signale wie im Original erst nach 3 gleichen Messungen uebernehmen (Stoerimpulse)
        for k in ('akku_ok', 'netz_ok'):
            if ein[k] != self._ein_stabil[k]:
                self._entprell[k] += 1
                if self._entprell[k] >= 3:
                    self._ein_stabil[k], self._entprell[k] = ein[k], 0
            else:
                self._entprell[k] = 0
            ein[k] = self._ein_stabil[k]
        r = {x: False for x in GERAETE}

        # Eingaenge: Netz, Akku, Schalter (Original: Meldung) bzw. Tuerkontakt
        sensor_ok = t is not None
        self.melden('sensor', self.laeuft and not sensor_ok,
                    f'Schranksensor liefert keine Werte ({self.innen.letzter_fehler})')
        # Netzausfall (neu 19.12.2026): alle Relais aus - schont den USV-Akku, kein gleichzeitiger Anlauf und
        # Kompressorpause ab Netzwiederkehr. Nur wenn das Signal schon einmal ok war, hoechstens NETZ_MAX am Stueck.
        if ein['netz_ok']:
            self._netz_weg_seit = None
        elif self._netz_weg_seit is None:
            self._netz_weg_seit = jetzt
        netzausfall = (bool(g.get('netzausfall_aus', True)) and self._netz_gesehen and not ein['netz_ok']
                       and jetzt - self._netz_weg_seit < NETZ_MAX)
        self.melden('netz', not ein['netz_ok'], 'Netzausfall – Pi-Ager läuft auf USV'
                    + (', alle Geräte aus bis zur Netzwiederkehr' if netzausfall else ''))
        self.melden('akku', not ein['akku_ok'], 'USV-Akku leer')
        akku_a = getattr(self.aussen.sensor, 'akku', None) if self.aussen else None
        schwach = sensoren.mi_akku_schwach(akku_a, bisher='mi_akku' in self._aktiv)
        if schwach is not None:
            text = 'Batterie des MiThermometers schwach'
            if akku_a.get('v'):
                text += f" ({akku_a['v']:.2f} V)".replace('.', ',')
            self.melden('mi_akku', schwach, text + ' – Knopfzelle CR2032 tauschen')
        self.melden('sensor_aussen', self.laeuft and self.aussen is not None and self.aussen.sensor is not None
                    and ta is None, f'Außensensor liefert keine Werte ({self.aussen.letzter_fehler if self.aussen else ""})')
        li = e['licht']
        offen = not ein['schalter_zu']
        tuer_offen = ((li['schalter_uv'] == 1 and offen) or (li['schalter_uv'] == 2 and not offen)
                      or (li['schalter_licht'] == 1 and offen) or (li['schalter_licht'] == 2 and not offen))
        self.melden('tuer', tuer_offen and (li['schalter_uv'] or li['schalter_licht']), 'Tür offen')
        if self.schalter_zu is not None and ein['schalter_zu'] != self.schalter_zu:
            text = 'Schalter ein' if ein['schalter_zu'] else 'Schalter aus'
            self._meldung({'zeit': jetzt, 'art': 'schalter', 'aktiv': False, 'text': text})  # switch_on/off
            self.benachrichtigen('schalter', text)
        self.schalter_zu = ein['schalter_zu']

        # Mittelwerte (Original temp_avg) fuer Grenzwerte und Reifetabellen-Abweichung
        if self.mittel_t.maxlen != se['mittelung']:
            self.mittel_t = collections.deque(self.mittel_t, maxlen=se['mittelung'])
            self.mittel_rh = collections.deque(self.mittel_rh, maxlen=se['mittelung'])
        if sensor_ok:
            # Durchschnitt fuer die Anzeige (Standard 3 h = mindestens ein ganzer Kuehlzyklus, Wunsch 18.12.2026);
            # alle 10 s ein Wert, nach einem Neustart aus dem Verlauf vorgefuellt
            fenster = se.get('anzeige_mittel', 3) * 3600
            if not self._stunde_gefuellt:
                self._stunde_gefuellt = True
                self._stunde_vorfuellen(jetzt, fenster)
            if not self.stunde or jetzt - self.stunde[-1][0] >= 10:
                self.stunde.append((jetzt, t, rh, ta, rha))
            while self.stunde and self.stunde[0][0] < jetzt - fenster:
                self.stunde.popleft()
            self.mittel_t.append(t)
            if rh is not None:
                self.mittel_rh.append(rh)
            t_mit = sum(self.mittel_t) / len(self.mittel_t)
            hy = g['grenzen_hysterese']
            self.melden('temp_max', t_mit >= g['temp_max'] if 'temp_max' not in self._aktiv else
                        t_mit > g['temp_max'] - hy, f'Temperatur {t_mit:.1f} °C über {g["temp_max"]} °C')
            self.melden('temp_min', t_mit <= g['temp_min'] if 'temp_min' not in self._aktiv else
                        t_mit < g['temp_min'] + hy, f'Temperatur {t_mit:.1f} °C unter {g["temp_min"]} °C')
            if tabelle and self.mittel_rh and self.laeuft:
                rh_mit = sum(self.mittel_rh) / len(self.mittel_rh)
                self.melden('tabelle_abweichung', abs(t_mit - soll_t) > g['tabelle_abweichung_t']
                            or abs(rh_mit - soll_rh) > g['tabelle_abweichung_rh'],
                            (f'Abweichung von der Reifetabelle: {t_mit:.1f} °C / {rh_mit:.0f} % '
                             f'statt {soll_t:g} °C / {soll_rh:g} %').replace('.', ','))

        # einmal von selbst kalibrieren (nur echte Hardware/Emulator, nicht in Tests und Simulationen)
        if not self._skal_auto_geprueft and self.laeuft and sensor_ok and not getattr(self.hw, 'manuell', False):
            self._skal_auto_geprueft = True
            if e['kalibrierung']['beim_ersten_start'] and self.skal.ergebnis is None and not tabelle \
                    and not self.skal.aktiv:
                self._skal_starten(jetzt, t, 'erster Start')

        info_t, info_f = {}, {}
        abt_aktiv = False
        notbetrieb = False
        if sensor_ok:
            self._sensor_weg_seit = None
        elif self._sensor_weg_seit is None:
            self._sensor_weg_seit = jetzt
        if (self.laeuft and sensor_ok and not self.relaistest and not netzausfall and self.skal.pausiert
                and self.skal.pause_grund in schrankkalibrierung.AUTO_WEITER):
            self._skal_weiter(jetzt, t)          # nach Sensorausfall oder Neustart von selbst weiter
        if self.relaistest:
            geraet, bis = self.relaistest
            if jetzt < bis and not self.laeuft:
                r[geraet] = True
            else:
                self.relaistest = None
        elif self.laeuft and netzausfall:
            # Geraete haben ohnehin keinen Strom: alles aus, nichts lernen, Pausen ab Netzwiederkehr
            self.temp.schritt(jetzt, t if t is not None else soll_t, ta, soll_t, pt, modus, gesperrt=True)
            self.temp._aus_seit['kuehlen'] = jetzt
            self.feuchte.befeuchten = self.feuchte.entfeuchten = False
            self.abtau.schritt(jetzt, t, soll_t, e['abtauen'], False)
            if self.kalib.aktiv:
                self.kalib.abbrechen(jetzt, 'Netzausfall')
            if self.skal.laeuft:
                self._skal_pause(jetzt, 'Netzausfall')
            info_t = dict(self.temp.info, netzausfall=True)
        elif self.laeuft and sensor_ok and self.skal.laeuft:
            # Schrank-Kalibrierung: eigene Zweipunktregelung je Stufe, Abtauen und Lernen ruhen
            k, h, bef = self.skal.schritt(jetzt, t, rh, ta, pt, pf['saettigung'], tuer_offen)
            while self.skal.hinweise:
                self._skal_meldung(jetzt, self.skal.hinweise.pop(0))
            for geraet, an in (('kuehlen', k), ('heizen', h)):
                if an != getattr(self.temp, geraet):
                    self.temp._seit[geraet] = jetzt
                    if not an:
                        self.temp._aus_seit[geraet] = jetzt
            self.temp.kuehlen, self.temp.heizen = k, h
            self.temp._beob, self.temp._fehler = [], {}
            self.feuchte.befeuchten, self.feuchte.entfeuchten = bef, False
            self.abtau.schritt(jetzt, t, soll_t, e['abtauen'], False)
            r['kuehlen'], r['heizung'], r['befeuchter'], r['umluft'] = k, h, bef, True
            info_t = {'kalibrierung': True, 'richtung': self.temp.richtung}
            if not self.skal.aktiv:
                self._skal_ende(jetzt, e, pt, pf)
        elif self.laeuft and sensor_ok:
            # Abtauen (Original nach Zeit, neu nach Kuehlleistung) hat Vorrang vor der Temperaturregelung
            abt_aktiv, abt_sperre, abt_heizen, abt_umluft = self.abtau.schritt(jetzt, t, soll_t, e['abtauen'], True)
            # Messung der maximalen Feuchte (Hinweis 22.12.2026): Kuehlen entfeuchtet und sperrt den Befeuchter,
            # Heizen senkt die relative Feuchte - beide ruhen, bis die Temperatur mehr als MF_SPIELRAUM vom Soll abweicht
            mf_sperre = self.kalib.aktiv and abs(t - soll_t) <= MF_SPIELRAUM
            kuehlen, heizen = self.temp.schritt(jetzt, t, ta, soll_t, dict(pt, lernen=False) if tuer_offen else pt, modus,
                                                gesperrt=abt_sperre or mf_sperre)
            if abt_aktiv:
                heizen = abt_heizen
            r['kuehlen'], r['heizung'] = kuehlen, heizen
            info_t = dict(self.temp.info, feuchtemessung=True) if mf_sperre else self.temp.info

            # Feuchte (beim Abtauen pausiert)
            aussen_abs = abs_feuchte(ta, rha) if ta is not None and rha is not None else None
            kal = self.kalib.schritt(jetzt, rh, t)
            self._kal_pruefen(jetzt)
            bef, abl, ent = self.feuchte.schritt(jetzt, rh, t, soll_rh, pf, modus, kuehlen or abt_aktiv, aussen_abs,
                                                 pt['lern_intervall'], kalibrierung=kal, soll_t=soll_t, aussen_t=ta,
                                                 heizbetrieb=self.temp.richtung == 'heizen' and (ta is None or ta <= soll_t - 3))
            if abt_aktiv:
                bef = abl = ent = False
            r['befeuchter'], r['abluft'], r['entfeuchter'] = bef, abl, ent
            info_f = self.feuchte.info
            self.melden('zu_feucht', info_f.get('zu_feucht_min', 0) >= 60,
                        'Feuchte seit über 1 h über dem Sollband – keine Abluft/kein Entfeuchter vorhanden')
            self._feuchte_pendeln(jetzt, pf, ta, soll_t)

            # Befeuchterueberwachung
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

            # Zeitschaltungen; Umluft laeuft mit Kuehlen, Heizen, Befeuchten (wie im Original) und Entfeuchten
            lu = wirksam['luft']
            # Forum-Wunsch: bei Kuehlschraenken mit Luefter am Verdampfer verteilt die Umluft zu Beginn des
            # Kuehlens das Kondensat (Feuchtespitze) - optional erst nach x Minuten Kuehlen mitlaufen
            if kuehlen:
                self._kuehlen_seit = self._kuehlen_seit or jetzt
            else:
                self._kuehlen_seit = None
            kuehl_umluft = kuehlen and jetzt - self._kuehlen_seit >= lu.get('umluft_verzoegerung_kuehlen', 0) * 60
            zeit_umluft = zeitsteuerung.zyklus(jetzt, self.start, lu['umluft_ein'], lu['umluft_aus'])
            if zeit_umluft and kuehlen and not kuehl_umluft and lu.get('umluft_verzoegerung_kuehlen', 0):
                zeit_umluft = False
            r['umluft'] = zeit_umluft or kuehl_umluft or heizen or bef or ent
            if abt_aktiv:
                r['umluft'] = abt_umluft
            if lu.get('umluft_modus') == 'dauernd':
                r['umluft'] = True               # dauerhaft an, auch beim Abtauen
            if not abt_aktiv:
                zeit_abluft = zeitsteuerung.zyklus(jetzt, self.start, lu['abluft_ein'], lu['abluft_aus'])
                if zeit_abluft and lu.get('abluft_zeit_pruefen', True):
                    # Original: Abluft nach Zeit laeuft immer. Neu: nicht gegen den Befeuchter und nicht, wenn die
                    # Aussenluft absolut feuchter ist (Taupunktpruefung wie bei der Entfeuchtung)
                    innen_abs = abs_feuchte(t, rh) if rh is not None else None
                    feuchter = (pf['abs_feuchte_pruefen'] and aussen_abs is not None and innen_abs is not None
                                and aussen_abs > innen_abs)
                    if bef or feuchter:
                        zeit_abluft = False
                r['abluft'] = r['abluft'] or zeit_abluft
        elif self.laeuft and self._notbetrieb_moeglich(jetzt, g, modus):
            # Notbetrieb: Schranksensor ausgefallen, Kuehlen im Takt des zuletzt beobachteten Kuehlanteils,
            # damit das Fleisch nicht warm wird. Heizen und Feuchte bleiben aus.
            an = self._notbetrieb_takt(jetzt)
            if self.temp.kuehlen and not an:
                self.temp._aus_seit['kuehlen'] = jetzt
            self.temp.kuehlen, self.temp.heizen = an, False
            self.feuchte.befeuchten = self.feuchte.entfeuchten = False
            lu = wirksam['luft']
            r['kuehlen'] = an
            r['umluft'] = (an or lu.get('umluft_modus') == 'dauernd'
                           or zeitsteuerung.zyklus(jetzt, self.start, lu['umluft_ein'], lu['umluft_aus']))
            self.abtau.schritt(jetzt, t, soll_t, e['abtauen'], False)
            if self.kalib.aktiv:
                self.kalib.abbrechen(jetzt, 'Sensor ausgefallen')
            if self.skal.laeuft:
                self._skal_pause(jetzt, 'Sensor ausgefallen')
            notbetrieb = True
        else:
            if self.temp.kuehlen:
                self.temp._aus_seit['kuehlen'] = jetzt
            self.temp.kuehlen = self.temp.heizen = False
            self.feuchte.befeuchten = self.feuchte.entfeuchten = False
            self.abtau.schritt(jetzt, t, soll_t, e['abtauen'], False)
            if self.kalib.aktiv:
                self.kalib.abbrechen(jetzt, 'Sensor ausgefallen' if self.laeuft else 'Regelung aus')
            if self.skal.laeuft:
                self._skal_pause(jetzt, 'Sensor ausgefallen' if self.laeuft else 'Regelung aus')
        self.melden('abtauen', abt_aktiv, f'Abtauen ({self.abtau.grund})')
        self.melden('notbetrieb', notbetrieb, f'Notbetrieb: Schranksensor ausgefallen, Kühlung im Takt '
                    f'({self._notbetrieb_anteil:.0%} Laufzeit wie zuletzt beobachtet). Sensor prüfen!')
        if self.laeuft and sensor_ok and not self.relaistest and not netzausfall:
            self.kuehl_verlauf.append((jetzt, bool(r['kuehlen'])))
            while self.kuehl_verlauf and self.kuehl_verlauf[0][0] < jetzt - NOTBETRIEB_FENSTER:
                self.kuehl_verlauf.popleft()

        # Licht und UV laufen unabhaengig von der Regelung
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
            if jetzt < self.webcam_licht_bis and not ('licht' in self.handbetrieb and not self.handbetrieb['licht'][0]):
                r['licht'] = True                # Webcam-Bild (nicht gegen ein ausdruecklich ausgeschaltetes Licht)
            if li['schalter_uv'] and tuer_offen and ((li['schalter_uv'] == 1) == offen):
                r['uv'] = False                  # Original switch_control_uv_light
            # Licht-Automatik (neu): ohne eigene Schaltereinstellung folgt das Licht dem Schalter (an = Schalter ein)
            sl = li['schalter_licht'] or (1 if li['licht_modus'] == 'automatik' else 0)
            if sl and ((sl == 1) == offen):
                r['licht'] = True                # Original switch_control_light
            if r['uv'] and wirksam['luft']['uv_umluft'] and not abt_aktiv:
                r['umluft'] = True               # Original uv_check

        if netzausfall and not self.relaistest:
            r = {x: False for x in r}            # auch Licht, UV und Handbetrieb: ohne Netz ohnehin stromlos

        # Abtauerkennung: jeden Kuehlvorgang auswerten (Stoerungen: Tuer, Abluft, Heizung)
        if self.laeuft and sensor_ok and not netzausfall:
            self.abtau.beobachten(jetzt, t, r['kuehlen'], tuer_offen or r['abluft'] or r['heizung'] or self.skal.laeuft)

        r = verriegeln(r)
        for x, an in r.items():
            self.hw.setze(x, an)
            if an:
                self.stunden[x] = self.stunden.get(x, 0) + dt
        if self.laeuft:
            self.stunden['pi_ager'] = self.stunden.get('pi_ager', 0) + dt
        self.relais = r
        try:
            self.zub.zyklus(jetzt, e, r, self.laeuft, self.melden, self.benachrichtigen)
            neue = self.zub.neue_waagenwerte()
            if neue:
                store.aendern({'waagen': neue})
        except Exception:
            log.exception('Zubehör')
        uv_grenze = g.get('uv_wartung_stunden', 0)
        self.melden('wartung', bool(uv_grenze) and self.stunden.get('uv', 0) / 3600 >= uv_grenze,
                    f'UV-Lampe über {uv_grenze} Betriebsstunden – Lampe und Lüfter prüfen bzw. tauschen, '
                    'danach unter System die UV-Stunden zurücksetzen')
        ereignisse = e.get('benachrichtigung', {}).get('ereignisse') or benachrichtigung.standard_ereignisse()
        alarm = any(a in self._aktiv and z.get('summer') == 'dauernd' for a, z in ereignisse.items())
        self.summer.dauernd(alarm and not set(self._aktiv) <= self._summer_quittiert)

        # USV-Akku leer: geordnet herunterfahren (nur echte Hardware)
        if not ein['akku_ok'] and g['akku_abschalten'] and not self.sim:
            log.error('USV-Akku leer – fahre herunter')
            self.gelerntes_sichern()
            self.hw.alles_aus()
            subprocess.run(['systemctl', 'poweroff'], check=False)
            self.ende = True

        werte = {'t': t, 'rh': rh, 't_aussen': ta, 'rh_aussen': rha, 'soll_t': soll_t, 'soll_rh': soll_rh,
                 'akku_aussen': akku_a, 'akku_aussen_schwach': bool(schwach)}
        werte.update(self.zub.verlaufswerte())
        self._letzter_stand = werte
        m = verlauf.maske(r)
        # Schreibfehler (z. B. SD-Karte voll) duerfen die Regelung nicht unterbrechen - die Relais sind schon gesetzt
        try:
            if t is not None and (jetzt - self.letzte_speicherung >= sy['speichern_alle'] or m != self._letzte_maske):
                self.verlauf.speichern(jetzt, werte, r)
                self.letzte_speicherung, self._letzte_maske = jetzt, m
            if jetzt - self.letztes_aufraeumen >= 86400:
                self.verlauf.aufraeumen(jetzt - g['verlauf_tage'] * 86400)
                self.letztes_aufraeumen = jetzt
            if jetzt - self.letztes_lernsichern >= 600:
                self.gelerntes_sichern()
                self.letztes_lernsichern = jetzt
            self.melden('speicher', False)
        except (OSError, Exception) as fehler:            # sqlite3.OperationalError, OSError ...
            self.melden('speicher', True, f'Messwerte können nicht gespeichert werden: {fehler}')
        if jetzt - self._kompressor_zeit >= 300:
            self._kompressor_zeit = jetzt
            try:
                self.kompressor = kompressor_statistik.statistik(self.verlauf.schaltungen(jetzt - 86400, jetzt), jetzt)
            except Exception as fehler:                   # Verlauf defekt: Statistik fehlt nur
                log.warning('Kompressor-Statistik: %s', fehler)
                self.kompressor = None
        mittel_1h = None
        if self.stunde:
            def mittel(werte, stellen):
                werte = [w for w in werte if w is not None]
                return round(sum(werte) / len(werte), stellen) if werte else None
            st = list(self.stunde)
            mittel_1h = {'t': mittel([x[1] for x in st], 2), 'rh': mittel([x[2] for x in st], 1),
                         'abs': mittel([abs_feuchte(x[1], x[2]) if x[2] is not None else None for x in st], 2),
                         'ta': mittel([x[3] for x in st], 2), 'rha': mittel([x[4] for x in st], 1),
                         'abs_a': mittel([abs_feuchte(x[3], x[4]) if None not in (x[3], x[4]) else None
                                          for x in st], 2),
                         'minuten': round((jetzt - st[0][0]) / 60),
                         'stunden': se.get('anzeige_mittel', 3)}

        try:
            zustand = {
                'zeit': jetzt, 'laeuft': self.laeuft, 'modus': modus, 'messwerte': werte, 'mittel_1h': mittel_1h,
                'abs_innen': round(abs_feuchte(t, rh), 2) if sensor_ok and rh is not None else None,
                'abs_aussen': round(abs_feuchte(ta, rha), 2) if ta is not None and rha is not None else None,
                'relais': r, 'eingaenge': ein, 'tuer_offen': tuer_offen, 'temperatur': info_t, 'feuchte': info_f,
                'abtauen': self.abtau.info, 'reifetabelle': tabelle, 'kalibrierung': self.kalib.info(jetzt),
                'schrankkalibrierung': self.skal.info(jetzt),
                'meldungen': self.meldungen[-20:], 'benachrichtigung': self.bote.status, 'aktive_meldungen': sorted(self._aktiv),
                'relaistest': self.relaistest[0] if self.relaistest else None,
                'handbetrieb': {k: v[0] for k, v in self.handbetrieb.items()},
                'gelernt': {'temperatur': self.temp.gelernt, 'feuchte': self.feuchte.gelernt},
                'kompressor': self.kompressor,
                'betriebsstunden': {k: round(v / 3600, 1) for k, v in self.stunden.items()},
                'kennlinie': {k: round(pt[k], 2) for k in ('offset_kuehlen', 'offset_heizen')} |
                             {k: round(pf[k], 2) for k in ('befeuchter_verzoegerung', 'versatz_befeuchten',
                                                          'entfeuchten_verzoegerung', 'versatz_entfeuchten')},
                'stand_einstellungen': self.stand, 'simulation': self.sim, 'zubehoer': self.zub.info()}
            zustand['abweichung'] = anzeige.abweichung(zustand)
            zustand['stoerung'] = anzeige.stoerung(zustand)
            self.zub.mqtt.zustand_setzen(zustand)
            austausch.zustand_schreiben(zustand)
        except OSError as fehler:
            log.error('Zustand nicht schreibbar: %s', fehler)

    def _notbetrieb_moeglich(self, jetzt, g, modus):
        """nur wenn eingeschaltet, Betriebsart mit Kuehlung, Sensor seit 2 min weg und genug Kuehldaten"""
        if not g.get('notbetrieb', True) or modus == 2 or self._sensor_weg_seit is None:
            return False
        if jetzt - self._sensor_weg_seit < 120 or len(self.kuehl_verlauf) < 2:
            return False
        if self.kuehl_verlauf[-1][0] - self.kuehl_verlauf[0][0] < NOTBETRIEB_FENSTER / 2:
            return False          # zu wenig beobachtet (z. B. kurz nach dem Start)
        anteil = sum(1 for _, k in self.kuehl_verlauf if k) / len(self.kuehl_verlauf)
        if anteil < 0.02:
            return False          # es wurde zuletzt nicht gekuehlt (Winter): nichts tun ist sicherer
        self._notbetrieb_anteil = min(0.6, max(0.1, anteil))
        return True

    def _notbetrieb_takt(self, jetzt):
        """20-min-Takt: Kuehlen fuer Anteil x 20 min (mind. 2 min, Pause mind. 8 min = Kompressorschutz)"""
        lage = (jetzt - self._sensor_weg_seit) % NOTBETRIEB_TAKT
        return lage < self._notbetrieb_anteil * NOTBETRIEB_TAKT

    def notaus(self):
        """alles aus und die Regler wissen es - sonst schaltet der naechste Zyklus den Kompressor ohne Pause wieder ein"""
        self.hw.alles_aus()
        jetzt = self.uhr()
        for geraet, an in (('kuehlen', self.temp.kuehlen), ('heizen', self.temp.heizen)):
            if an:
                self.temp._aus_seit[geraet] = jetzt
        self.temp.kuehlen = self.temp.heizen = False
        self.feuchte.befeuchten = self.feuchte.entfeuchten = False

    def _warten(self, beginn, intervall):
        """Bis zum naechsten Regelzyklus warten - kommt vorher ein Befehl (Licht am Display oder in der
        Weboberflaeche), sofort einen Zyklus ausfuehren statt bis zu ein Intervall spaeter (neu 19.12.2026)."""
        ende = beginn + intervall
        frueh = beginn + BEFEHL_MIN_ABSTAND
        while not self.ende:
            jetzt = time.monotonic()
            if jetzt >= ende or (jetzt >= frueh and austausch.befehle_offen()):
                return
            time.sleep(min(BEFEHL_PRUEFEN, max(0.01, ende - jetzt)))

    def laufen(self):
        def stop(*_):
            self.ende = True
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        log.info('Regeldienst gestartet (%s)', 'Simulation' if self.sim else 'GPIO')
        try:
            self._einstellungen()
        except Exception:
            log.exception('Einstellungen beim Start')
        self.benachrichtigen('start', 'Regeldienst gestartet' + (' (Regelung läuft)' if self.laeuft else ''))
        systemd_melden('READY=1')
        try:
            while not self.ende:
                beginn = time.monotonic()
                try:
                    self.zyklus()
                    self.melden('fehler', False)
                    self._herzschlag()
                except Exception as fehler:   # ein Fehler darf die Regelung nicht beenden - aber sicher abschalten
                    log.exception('Fehler im Regelzyklus')
                    self.notaus()
                    self.melden('fehler', True, f'Fehler im Regelzyklus, alle Relais aus: {type(fehler).__name__}: '
                                                f'{str(fehler)[:200]}')
                systemd_melden('WATCHDOG=1')     # auch nach einem Fehler: die Schleife laeuft, Relais sind aus
                intervall = (self.einst or store.laden())['system']['messintervall']
                if self.sim:
                    intervall /= max(1.0, self.hw.tempo)
                self._warten(beginn, intervall)
        finally:
            self.gelerntes_sichern()
            self.zub.beenden()
            self.benachrichtigen('ende', 'Regeldienst beendet')
            self.bote.warten(8)
            self.verlauf.schliessen()
            self.hw.schliessen()
            log.info('Regeldienst beendet')


def _logdatei_ohne_journal(name):
    """Ohne systemd-Journal (Emulator, Container) zusaetzlich nach <var>/<name>.log schreiben,
    damit System -> Protokoll auch dort etwas zeigt (rotiert, 3 x 1 MB)"""
    import shutil
    from logging.handlers import RotatingFileHandler
    if shutil.which('journalctl'):
        return
    try:
        h = RotatingFileHandler(pfade.datei(pfade.var(), name + '.log'), maxBytes=1024 * 1024, backupCount=2,
                                encoding='utf-8')
    except OSError:
        return
    h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s', '%Y-%m-%d %H:%M:%S'))
    logging.getLogger().addHandler(h)


def main():
    logging.basicConfig(level=os.environ.get('PIAGER_LOG', 'INFO'), format='%(asctime)s %(levelname)s %(message)s')
    _logdatei_ohne_journal('piager-regelung')
    Dienst().laufen()


if __name__ == '__main__':
    main()
