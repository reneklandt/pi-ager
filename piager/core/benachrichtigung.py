"""Benachrichtigungen wie im Original (messenger): E-Mail, Pushover, Telegram und Summer je Ereignis,
dazu neu Gotify (eigener Server) und Monitor64 (Push-Pruefung mit Zustand up/down und Herzschlag).

Original: Tabelle config_messenger_event mit je einer Zeile pro Ereignis und den Spalten e-mail, pushover,
telegram, alarm (Summermuster short/long). Die Neufassung haelt dieselbe Zuordnung in den Einstellungen
(benachrichtigung.ereignisse) und verschickt im Hintergrund, damit ein langsamer Mailserver die Regelung
nie aufhaelt. Zugangsdaten stehen nur in /etc/pi-ager/settings.json (Rechte 0660) und erscheinen nie im Log.
"""
import json
import logging
import os
import queue
import smtplib
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

log = logging.getLogger('piager.benachrichtigung')

TIMEOUT = 15          # s je Versand
SPERRE = 60           # s: dasselbe Ereignis mit demselben Zustand hoechstens einmal pro Minute


def kennung():
    """User-Agent fuer ausgehende Anfragen: Cloudflare & Co. sperren den Standard „Python-urllib“"""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'VERSION')) as f:
            return f'Pi-Ager/{f.read().strip()}'
    except OSError:
        return 'Pi-Ager'


KOPF = {'User-Agent': kennung()}

# (art, Name, Original-Ereignis) - Reihenfolge = Anzeige
EREIGNISSE = (
    ('start', 'Pi-Ager gestartet', 'Pi-Ager_started'),
    ('ende', 'Regeldienst beendet', 'Pi-Ager_offline'),
    ('temp_max', 'Temperatur zu hoch', 'Int_Temp_High_Limit'),
    ('temp_min', 'Temperatur zu tief', 'Int_Temp_Low_Limit'),
    ('sensor', 'Schranksensor ausgefallen', 'Messfehler (Exception)'),
    ('sensor_aussen', 'Außensensor ausgefallen', 'Mi_Sensor_failed / Mi_Sensor_ok'),
    ('mi_akku', 'Batterie Außensensor schwach', 'neu'),
    ('notbetrieb', 'Notbetrieb (Kühlung im Takt)', 'neu'),
    ('netz', 'Netzausfall', 'powerfail / powergood'),
    ('akku', 'USV-Akku leer', 'ups_bat_low / ups_bat_ok'),
    ('schalter', 'Schalter ein/aus', 'switch_on / switch_off'),
    ('tuer', 'Tür offen', 'neu'),
    ('abtauen', 'Abtauen', 'Defrost_started / Defrost_stopped'),
    ('befeuchter', 'Befeuchter wirkt nicht', 'humidifier_failure'),
    ('kuehler_an', 'Kühlung läuft nicht (Strom)', 'cooler_turned_on_failure'),
    ('kuehler_aus', 'Kompressor läuft, obwohl aus (Strom)', 'cooler_turned_off_failure'),
    ('schaltzustand', 'Schaltzustand geändert', 'GPIO_status_changed'),
    ('zu_feucht', 'Feuchte lange zu hoch', 'neu'),
    ('feuchte_pendelt', 'Be- und Entfeuchten wechseln oft', 'neu'),
    ('tabelle_abweichung', 'Abweichung von der Reifetabelle', 'Reifetabelle (failure_*_delta)'),
    ('reifetabelle_ende', 'Reifetabelle abgeschlossen', 'neu'),
    ('reifetabelle', 'Reifetabelle nicht startbar', 'neu'),
    ('wartung', 'Wartung UV-Lampe', 'neu'),
    ('kalibrierung', 'Kalibrierung beendet', 'neu'),
    ('speicher', 'Speicher nicht beschreibbar', 'OSError (Exception)'),
    ('fehler', 'Fehler im Regelzyklus', 'unknown (Exception)'),
)
NAMEN = {a: n for a, n, _ in EREIGNISSE}
# (kanal, Name, Kurzname fuers Handy)
KANAL_NAMEN = (('email', 'E-Mail', 'Mail'), ('pushover', 'Pushover', 'Push'), ('telegram', 'Telegram', 'Tel.'),
               ('gotify', 'Gotify', 'Got.'), ('monitor64', 'Monitor64', 'M64'))
KANAL_LISTE = tuple(k for k, _, _ in KANAL_NAMEN)
KANAL_NAME = {k: n for k, n, _ in KANAL_NAMEN}
# Monitor64 kennt nur einen Zustand: Ereignisse ohne „behoben“ (Info) setzen ihn nicht auf down
OHNE_ZUSTAND = {'start', 'schalter', 'abtauen', 'reifetabelle_ende', 'reifetabelle', 'kalibrierung', 'schaltzustand'}
STOERUNGEN = tuple(a for a, _, _ in EREIGNISSE if a not in OHNE_ZUSTAND)
SUMMER = (('', 'aus'), ('kurz', 'kurz (3×)'), ('lang', 'lang (3×)'), ('dauernd', 'bis quittiert'))
# Original config_alarm: short = 3 x 0,5 s ein / 0,5 s aus, long = 3 x 3 s ein / 3 s aus
MUSTER = {'kurz': (3, 0.5, 0.5), 'lang': (3, 3.0, 3.0)}


def standard_ereignisse():
    """wie im Original alle Kanaele des Originals aus; Summer bis zur Quittung bei den bisherigen Alarmen.
    Gotify und Monitor64 (neu) sind fuer die wichtigen Stoerungen vorbelegt - sie wirken erst mit Server/Adresse."""
    dauernd = {'temp_max', 'temp_min', 'sensor', 'befeuchter', 'notbetrieb', 'kuehler_an'}
    wichtig = dauernd | {'netz', 'akku', 'speicher', 'fehler', 'ende', 'kuehler_aus'}
    return {a: {'email': False, 'pushover': False, 'telegram': False, 'gotify': a in wichtig,
                'monitor64': a in wichtig and a in STOERUNGEN, 'summer': 'dauernd' if a in dauernd else ''}
            for a, _, _ in EREIGNISSE}


def pruefen_ereignisse(wert):
    """Einstellungswert pruefen und vervollstaendigen (fehlende Ereignisse mit Standard)"""
    if not isinstance(wert, dict):
        raise ValueError('ungültige Ereignistabelle')
    erg = standard_ereignisse()
    for art, z in wert.items():
        if art not in erg:
            continue
        if not isinstance(z, dict):
            raise ValueError(f'{art}: ungültig')
        for k in KANAL_LISTE:
            if k in z:
                erg[art][k] = z[k] in (True, 1, '1', 'on', 'true')
        if art in OHNE_ZUSTAND:
            erg[art]['monitor64'] = False
        if 'summer' in z:
            if z['summer'] not in dict(SUMMER):
                raise ValueError(f'{art}: Summer ungültig')
            erg[art]['summer'] = z['summer']
    return erg


# ------------------------------------------------------------ Versand

def _sprache(einst):
    """Sprache der Nachrichten: nur bei fest eingestelltem Englisch englisch ('auto' kennt keinen Browser)"""
    try:
        return 'en' if (einst or {}).get('system', {}).get('sprache') == 'en' else 'de'
    except AttributeError:
        return 'de'


def _t(text, sp):
    if sp == 'de' or not text:
        return text
    try:
        from ..web import sprache
        return sprache.zahl(sprache.text(text, sp), sp)
    except Exception:                       # Nachricht nie an der Uebersetzung scheitern lassen
        return text


def _betreff(art, behoben, sp='de'):
    name = _t(NAMEN.get(art, art), sp)
    zusatz = (' – resolved' if sp == 'en' else ' – behoben') if behoben else ''
    return f"Pi-Ager {socket.gethostname()}: {name}{zusatz}"


def email_senden(b, betreff, text):
    server, port = b.get('email_server', '').strip(), int(b.get('email_port') or 587)
    empfaenger = [x.strip() for x in b.get('email_empfaenger', '').replace(';', ',').split(',') if x.strip()]
    if not server or not empfaenger:
        raise ValueError('E-Mail: Server oder Empfänger fehlt')
    m = EmailMessage()
    m['Subject'], m['Date'], m['Message-ID'] = betreff, formatdate(localtime=True), make_msgid('pi-ager')
    m['From'] = b.get('email_absender') or b.get('email_benutzer') or empfaenger[0]
    m['To'] = ', '.join(empfaenger)
    m.set_content(text)
    kontext = ssl.create_default_context()
    # wie im Original: 465 = SSL, 587 = STARTTLS, sonst unverschluesselt
    if port == 465:
        s = smtplib.SMTP_SSL(server, port, timeout=TIMEOUT, context=kontext)
    else:
        s = smtplib.SMTP(server, port, timeout=TIMEOUT)
    try:
        if port == 587:
            s.starttls(context=kontext)
        if b.get('email_benutzer'):
            s.login(b['email_benutzer'], b.get('email_passwort', ''))
        s.send_message(m)
    finally:
        try:
            s.quit()
        except (smtplib.SMTPException, OSError):
            pass


def _post(url, felder):
    daten = urllib.parse.urlencode(felder).encode()
    with urllib.request.urlopen(urllib.request.Request(url, daten, KOPF), timeout=TIMEOUT) as r:
        antwort = json.loads(r.read().decode() or '{}')
    return antwort


def pushover_senden(b, betreff, text):
    if not b.get('pushover_benutzer') or not b.get('pushover_token'):
        raise ValueError('Pushover: Benutzerschlüssel oder API-Token fehlt')
    a = _post('https://api.pushover.net/1/messages.json',
              {'token': b['pushover_token'], 'user': b['pushover_benutzer'], 'title': betreff, 'message': text})
    if a.get('status') != 1:
        raise ValueError(f"Pushover: {', '.join(a.get('errors', [])) or 'abgelehnt'}")


def telegram_senden(b, betreff, text):
    if not b.get('telegram_token') or not b.get('telegram_chat'):
        raise ValueError('Telegram: Bot-Token oder Chat-ID fehlt')
    a = _post(f"https://api.telegram.org/bot{b['telegram_token']}/sendMessage",
              {'chat_id': b['telegram_chat'], 'text': f'{betreff}\n{text}'})
    if not a.get('ok'):
        raise ValueError(f"Telegram: {a.get('description', 'abgelehnt')}")


def _json_post(url, daten, kopf):
    anfrage = urllib.request.Request(url, json.dumps(daten).encode(), {'Content-Type': 'application/json', **KOPF, **kopf})
    with urllib.request.urlopen(anfrage, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode() or '{}')


def gotify_senden(b, betreff, text, prioritaet=None):
    url, token = b.get('gotify_url', '').strip().rstrip('/'), b.get('gotify_token', '')
    if not url or not token:
        raise ValueError('Gotify: Server-Adresse oder App-Token fehlt')
    if not url.startswith(('http://', 'https://')):
        raise ValueError('Gotify: Adresse muss mit http:// oder https:// beginnen')
    if prioritaet is None:
        prioritaet = int(b.get('_prioritaet') or b.get('gotify_prioritaet') or 8)
    # Token im Kopf, nicht in der URL: so steht er in keinem Proxy-Log
    a = _json_post(url + '/message', {'title': betreff, 'message': text, 'priority': prioritaet},
                   {'X-Gotify-Key': token})
    if not a.get('id'):
        raise ValueError(f"Gotify: {a.get('errorDescription') or 'abgelehnt'}")


def monitor64_senden(b, status, text):
    """Push an eine Monitor64-Pruefung (Typ Push): status up/down, Text hoechstens 200 Zeichen"""
    url = b.get('monitor64_url', '').strip()
    if not url:
        raise ValueError('Monitor64: Push-Adresse fehlt')
    if not url.startswith(('http://', 'https://')) or '/push/' not in url:
        raise ValueError('Monitor64: Push-Adresse muss …/api/push/<Token> lauten')
    url += ('&' if '?' in url else '?') + urllib.parse.urlencode({'status': status, 'msg': text[:200]})
    with urllib.request.urlopen(urllib.request.Request(url, headers=KOPF), timeout=TIMEOUT) as r:
        a = json.loads(r.read().decode() or '{}')
    if a.get('status') != 'ok':
        raise ValueError(f"Monitor64: {a.get('error') or 'abgelehnt'}")


def _monitor64_nachricht(b, betreff, text):
    """als normaler Kanal: Testnachricht (up) und „Regeldienst beendet“ (down)"""
    monitor64_senden(b, b.get('_m64_status', 'up'), f'{betreff}: {text}')


KANAELE = {'email': email_senden, 'pushover': pushover_senden, 'telegram': telegram_senden,
           'gotify': gotify_senden, 'monitor64': _monitor64_nachricht}


def eingerichtet(b, kanal):
    """Kanal hat Zugangsdaten - nur dann wird versucht zu senden (vorbelegte Kanaele ohne Daten bleiben still)"""
    pflicht = {'email': ('email_server', 'email_empfaenger'), 'pushover': ('pushover_benutzer', 'pushover_token'),
               'telegram': ('telegram_token', 'telegram_chat'), 'gotify': ('gotify_url', 'gotify_token'),
               'monitor64': ('monitor64_url',)}[kanal]
    return all(str(b.get(k) or '').strip() for k in pflicht)


def _fehlertext(fehler):
    """Fehlermeldung ohne Zugangsdaten (Telegram-Token steht in der URL)"""
    t = f'{type(fehler).__name__}: {fehler}'
    t = t.split('/bot')[0] + ('/bot…' if '/bot' in t else '')
    # Monitor64-Push-Token steht ebenfalls in der Adresse
    return t.split('/push/')[0] + ('/push/…' if '/push/' in t else '')


def test_senden(b, kanal):
    """fuer die Weboberflaeche: sofort senden, Fehlertext zurueck (None = ok)"""
    try:
        KANAELE[kanal](b, f'Pi-Ager {socket.gethostname()}: Testnachricht',
                       'Wenn diese Nachricht ankommt, sind die Benachrichtigungen richtig eingestellt.')
        return None
    except Exception as e:          # Netz, SMTP, Antwort - alles als Text an die Oberflaeche
        return _fehlertext(e)


class Summer:
    """Summer wie im Original: Muster kurz/lang einmalig, dazu Dauerton bis zur Quittung"""

    def __init__(self, hw):
        self.hw = hw
        self._dauernd = False
        self._muster_an = False
        self._sperre = threading.Lock()
        self._laeuft = False

    def _setzen(self):
        self.hw.summer(self._dauernd or self._muster_an)

    def dauernd(self, an):
        with self._sperre:
            self._dauernd = bool(an)
            self._setzen()

    def muster(self, name, warten=time.sleep):
        if name not in MUSTER or self._laeuft:
            return
        self._laeuft = True

        def spielen():
            try:
                n, ein, aus = MUSTER[name]
                for _ in range(n):
                    with self._sperre:
                        self._muster_an = True
                        self._setzen()
                    warten(ein)
                    with self._sperre:
                        self._muster_an = False
                        self._setzen()
                    warten(aus)
            finally:
                self._laeuft = False
        threading.Thread(target=spielen, daemon=True, name='summer').start()


class Bote:
    """nimmt Ereignisse an und verschickt sie in einem eigenen Thread"""

    def __init__(self, uhr=time.time, sofort=False):
        self.uhr = uhr
        self.sofort = sofort               # Tests/Simulation: ohne Thread
        self._q = queue.Queue(maxsize=100)
        self._zuletzt = {}
        self.status = {}                   # kanal -> {'zeit', 'ok', 'fehler'}
        self.gesendet = []                 # fuer Tests: (kanal, betreff, text)
        self._thread = None
        self.stoerungen = {}               # art -> Text, alle gerade aktiven Stoerungen (fuer Monitor64)
        self._m64 = None                   # (status, Ereignisse) zuletzt an Monitor64
        self._m64_zeit = -1e9
        self._m64_pause = 2
        self._m64_fehler = None            # letzter Fehlertext: gleicher Fehler wird nur einmal protokolliert

    def melden(self, einst, art, text, behoben=False):
        """einst: komplette Einstellungen. Gibt das Summermuster zurueck ('' / 'kurz' / 'lang' / 'dauernd')."""
        b = einst.get('benachrichtigung', {})
        z = (b.get('ereignisse') or {}).get(art) or standard_ereignisse().get(art, {})
        if art in STOERUNGEN and art != 'ende':
            if behoben:
                self.stoerungen.pop(art, None)
            else:
                self.stoerungen[art] = text or NAMEN.get(art, art)
        if behoben and not b.get('behoben_senden', True):
            return ''
        jetzt = self.uhr()
        schluessel = (art, behoben)
        if jetzt - self._zuletzt.get(schluessel, -1e9) < SPERRE:
            return ''
        self._zuletzt[schluessel] = jetzt
        # Monitor64 laeuft ueber herzschlag() (Zustand), hier nur das Ende des Dienstes
        kanaele = [k for k in KANAELE if z.get(k) and (k != 'monitor64' or art == 'ende')
                   and (eingerichtet(b, k) or b.get('_test_sammeln'))]
        if kanaele:
            sp = _sprache(einst)
            zeit = time.strftime('%d.%m.%Y %H:%M', time.localtime(jetzt))
            name = _t(NAMEN.get(art, art), sp)
            nachricht = f'{zeit}: {_t(text, sp) if text else name}'
            if behoben:
                nachricht = f'{zeit}: {name} – ' + ('resolved' if sp == 'en' else 'behoben')
            # Gotify: Stoerung hoch, behoben mittel, Info niedrig
            prio = 5 if behoben else (4 if art in OHNE_ZUSTAND else None)
            auftrag = (dict(b, _prioritaet=prio, _m64_status='down'), kanaele, _betreff(art, behoben, sp), nachricht)
            if self.sofort:
                self._ausfuehren(*auftrag)
            else:
                self._starten()
                try:
                    self._q.put_nowait(auftrag)
                except queue.Full:
                    log.warning('Benachrichtigung verworfen (Warteschlange voll)')
        return '' if behoben else z.get('summer', '')

    def herzschlag(self, einst, zusatz=''):
        """Monitor64 einmal je Regelzyklus aufrufen: sendet sofort bei Zustandswechsel, sonst im Herzschlag-Abstand"""
        b = einst.get('benachrichtigung', {})
        if not b.get('monitor64_url'):
            return
        ereig = b.get('ereignisse') or standard_ereignisse()
        aktiv = sorted(a for a in self.stoerungen if (ereig.get(a) or {}).get('monitor64'))
        stand = ('down' if aktiv else 'up', tuple(aktiv))
        jetzt = self.uhr()
        abstand = float(b.get('monitor64_herzschlag', 5) or 0) * 60
        if stand == self._m64 and (not abstand or jetzt - self._m64_zeit < abstand):
            return
        if jetzt - self._m64_zeit < self._m64_pause:   # Monitor64: hoechstens ein Push je Sekunde, nach Fehler 1 min
            return
        self._m64_pause = 2
        self._m64, self._m64_zeit = stand, jetzt
        if aktiv:
            text = '; '.join(f'{NAMEN.get(a, a)}: {self.stoerungen[a]}' for a in aktiv)
        else:
            text = zusatz or 'Pi-Ager in Ordnung'
        auftrag = (dict(b), stand[0], text)
        if self.sofort:
            self._m64_ausfuehren(*auftrag)
        else:
            self._starten()
            try:
                self._q.put_nowait(('m64',) + auftrag)
            except queue.Full:
                log.warning('Monitor64 verworfen (Warteschlange voll)')

    def _m64_ausfuehren(self, b, status, text):
        try:
            if self.sofort and b.get('_test_sammeln'):
                self.gesendet.append(('monitor64', status, text))
            else:
                monitor64_senden(b, status, text)
            self.status['monitor64'] = {'zeit': self.uhr(), 'ok': True, 'fehler': ''}
            if self._m64_fehler:
                log.info('Monitor64 wieder erreichbar')
            self._m64_fehler = None
        except Exception as e:
            fehler = _fehlertext(e)
            self.status['monitor64'] = {'zeit': self.uhr(), 'ok': False, 'fehler': fehler}
            if fehler != self._m64_fehler:      # nicht jede Minute dieselbe Zeile ins Journal (SD-Karte)
                log.warning('Monitor64 fehlgeschlagen: %s (weitere gleiche Fehler werden nicht protokolliert)', fehler)
            self._m64_fehler = fehler
            self._m64 = None                    # nach einer Minute erneut versuchen
            self._m64_pause = 60

    def _starten(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._arbeiten, daemon=True, name='benachrichtigung')
            self._thread.start()

    def _arbeiten(self):
        while True:
            auftrag = self._q.get()
            if auftrag[0] == 'm64':
                self._m64_ausfuehren(*auftrag[1:])
            else:
                self._ausfuehren(*auftrag)

    def _ausfuehren(self, b, kanaele, betreff, text):
        for k in kanaele:
            try:
                if self.sofort and b.get('_test_sammeln'):
                    self.gesendet.append((k, betreff, text))
                else:
                    KANAELE[k](b, betreff, text)
                self.status[k] = {'zeit': self.uhr(), 'ok': True, 'fehler': ''}
                log.info('Benachrichtigung %s gesendet: %s', k, betreff)
            except Exception as e:      # Versand darf die Regelung nie stoeren
                self.status[k] = {'zeit': self.uhr(), 'ok': False, 'fehler': _fehlertext(e)}
                log.warning('Benachrichtigung %s fehlgeschlagen: %s', k, _fehlertext(e))

    def warten(self, sekunden=5):
        """Ende des Dienstes: noch offene Nachrichten (z. B. „Regeldienst beendet“) kurz abwarten"""
        ende = time.monotonic() + sekunden
        while not self._q.empty() and time.monotonic() < ende:
            time.sleep(0.1)
