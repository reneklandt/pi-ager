"""Benachrichtigungen wie im Original (messenger): E-Mail, Pushover, Telegram und Summer je Ereignis.

Original: Tabelle config_messenger_event mit je einer Zeile pro Ereignis und den Spalten e-mail, pushover,
telegram, alarm (Summermuster short/long). Die Neufassung haelt dieselbe Zuordnung in den Einstellungen
(benachrichtigung.ereignisse) und verschickt im Hintergrund, damit ein langsamer Mailserver die Regelung
nie aufhaelt. Zugangsdaten stehen nur in /etc/pi-ager/settings.json (Rechte 0660) und erscheinen nie im Log.
"""
import json
import logging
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

# (art, Name, Original-Ereignis) - Reihenfolge = Anzeige
EREIGNISSE = (
    ('start', 'Pi-Ager gestartet', 'Pi-Ager_started'),
    ('ende', 'Regeldienst beendet', 'Pi-Ager_offline'),
    ('temp_max', 'Temperatur zu hoch', 'Int_Temp_High_Limit'),
    ('temp_min', 'Temperatur zu tief', 'Int_Temp_Low_Limit'),
    ('sensor', 'Schranksensor ausgefallen', 'Messfehler (Exception)'),
    ('sensor_aussen', 'Außensensor ausgefallen', 'Mi_Sensor_failed / Mi_Sensor_ok'),
    ('notbetrieb', 'Notbetrieb (Kühlung im Takt)', 'neu'),
    ('netz', 'Netzausfall', 'powerfail / powergood'),
    ('akku', 'USV-Akku leer', 'ups_bat_low / ups_bat_ok'),
    ('schalter', 'Schalter ein/aus', 'switch_on / switch_off'),
    ('tuer', 'Tür offen', 'neu'),
    ('abtauen', 'Abtauen', 'Defrost_started / Defrost_stopped'),
    ('befeuchter', 'Befeuchter wirkt nicht', 'humidifier_failure'),
    ('zu_feucht', 'Feuchte lange zu hoch', 'neu'),
    ('tabelle_abweichung', 'Abweichung von der Reifetabelle', 'Reifetabelle (failure_*_delta)'),
    ('reifetabelle_ende', 'Reifetabelle abgeschlossen', 'neu'),
    ('reifetabelle', 'Reifetabelle nicht startbar', 'neu'),
    ('wartung', 'Wartung UV-Lampe', 'neu'),
    ('speicher', 'Speicher nicht beschreibbar', 'OSError (Exception)'),
    ('fehler', 'Fehler im Regelzyklus', 'unknown (Exception)'),
)
NAMEN = {a: n for a, n, _ in EREIGNISSE}
SUMMER = (('', 'aus'), ('kurz', 'kurz (3×)'), ('lang', 'lang (3×)'), ('dauernd', 'bis quittiert'))
# Original config_alarm: short = 3 x 0,5 s ein / 0,5 s aus, long = 3 x 3 s ein / 3 s aus
MUSTER = {'kurz': (3, 0.5, 0.5), 'lang': (3, 3.0, 3.0)}


def standard_ereignisse():
    """wie im Original alle Kanaele aus; Summer bis zur Quittung bei den bisherigen Alarmen"""
    dauernd = {'temp_max', 'temp_min', 'sensor', 'befeuchter', 'notbetrieb'}
    return {a: {'email': False, 'pushover': False, 'telegram': False, 'summer': 'dauernd' if a in dauernd else ''}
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
        for k in ('email', 'pushover', 'telegram'):
            if k in z:
                erg[art][k] = z[k] in (True, 1, '1', 'on', 'true')
        if 'summer' in z:
            if z['summer'] not in dict(SUMMER):
                raise ValueError(f'{art}: Summer ungültig')
            erg[art]['summer'] = z['summer']
    return erg


# ------------------------------------------------------------ Versand

def _betreff(art, behoben):
    name = NAMEN.get(art, art)
    return f"Pi-Ager {socket.gethostname()}: {name}{' – behoben' if behoben else ''}"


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
    with urllib.request.urlopen(urllib.request.Request(url, daten), timeout=TIMEOUT) as r:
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


KANAELE = {'email': email_senden, 'pushover': pushover_senden, 'telegram': telegram_senden}


def _fehlertext(fehler):
    """Fehlermeldung ohne Zugangsdaten (Telegram-Token steht in der URL)"""
    t = f'{type(fehler).__name__}: {fehler}'
    return t.split('/bot')[0] + ('/bot…' if '/bot' in t else '')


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

    def melden(self, einst, art, text, behoben=False):
        """einst: komplette Einstellungen. Gibt das Summermuster zurueck ('' / 'kurz' / 'lang' / 'dauernd')."""
        b = einst.get('benachrichtigung', {})
        z = (b.get('ereignisse') or {}).get(art) or standard_ereignisse().get(art, {})
        if behoben and not b.get('behoben_senden', True):
            return ''
        jetzt = self.uhr()
        schluessel = (art, behoben)
        if jetzt - self._zuletzt.get(schluessel, -1e9) < SPERRE:
            return ''
        self._zuletzt[schluessel] = jetzt
        kanaele = [k for k in KANAELE if z.get(k)]
        if kanaele:
            zeit = time.strftime('%d.%m.%Y %H:%M', time.localtime(jetzt))
            nachricht = f'{zeit}: {text or NAMEN.get(art, art)}'
            if behoben:
                nachricht = f'{zeit}: {NAMEN.get(art, art)} – behoben'
            auftrag = (dict(b), kanaele, _betreff(art, behoben), nachricht)
            if self.sofort:
                self._ausfuehren(*auftrag)
            else:
                self._starten()
                try:
                    self._q.put_nowait(auftrag)
                except queue.Full:
                    log.warning('Benachrichtigung verworfen (Warteschlange voll)')
        return '' if behoben else z.get('summer', '')

    def _starten(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._arbeiten, daemon=True, name='benachrichtigung')
            self._thread.start()

    def _arbeiten(self):
        while True:
            self._ausfuehren(*self._q.get())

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
