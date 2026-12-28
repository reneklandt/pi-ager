"""Erster Start des fertigen SD-Karten-Images (piager/image/bauen.sh) - neu 28.12.2026.

  python -m piager.werkzeuge.erststart einrichten   pi-ager.txt von der Boot-Partition übernehmen (vor allen Diensten)
  python -m piager.werkzeuge.erststart display      Nextion-Display erkennen und die passende Firmware übertragen

Das Original hatte dafür setup.txt und setup_pi-ager.sh; der Display-Typ musste dort von Hand eingetragen werden.
Jetzt meldet das Display seinen Typ selbst („connect“ → „comok …,NX3224T028_011R,…“).

Beide Dienste laufen nur, solange ihr Merker unter /var/lib/pi-ager liegt. Den legt nur der Image-Bau an, eine
Installation mit install.sh bleibt unverändert. Ohne Display bleibt der Merker liegen: Es darf auch später
angesteckt werden, beim nächsten Einschalten wird es erkannt.
"""
import logging
import os
import re
import subprocess
import sys
import time

log = logging.getLogger('piager.erststart')

MERKER = '/var/lib/pi-ager/erststart-offen'
MERKER_DISPLAY = '/var/lib/pi-ager/display-offen'
PRESET = '/etc/systemd/system-preset/00-pi-ager-erststart.preset'     # siehe paket/image/bauen.sh
DATEIEN = ('/boot/firmware/pi-ager.txt', '/boot/pi-ager.txt')
GEHEIM = ('wlan_kennwort', 'web_kennwort', 'ssh_kennwort', 'hotspot_kennwort')
BENUTZER = 'pi'
GRUPPEN = ('adm', 'dialout', 'sudo', 'audio', 'video', 'plugdev', 'users', 'input', 'netdev', 'gpio', 'spi', 'i2c')
VERSUCHE = 6                  # je Einschalten
PAUSE = 10                    # s zwischen zwei Versuchen


def lesen(text):
    """schluessel = wert je Zeile, # leitet Kommentarzeilen ein; Anführungszeichen um den Wert fallen weg.
    Ein # im Wert bleibt erhalten (Kennwörter)."""
    werte = {}
    for z in text.lstrip('﻿').splitlines():
        z = z.strip()
        if not z or z.startswith('#') or '=' not in z:
            continue
        k, w = (x.strip() for x in z.split('=', 1))
        if len(w) >= 2 and w[0] == w[-1] and w[0] in '\'"':
            w = w[1:-1]
        werte[k.lower()] = w
    return werte


def ohne_kennwoerter(text):
    """Kennwörter nach der Übernahme aus der Datei entfernen (die Boot-Partition liest jeder PC)"""
    def ersetzen(m):
        return f'{m.group(1)}{m.group(2)}'
    return re.sub(r'(?im)^([ \t]*(?:' + '|'.join(GEHEIM) + r')[ \t]*=)[^\r\n]*?(\r?)$', ersetzen, text)


def _run(*args, eingabe=None):
    r = subprocess.run(list(args), input=eingabe, capture_output=True, text=True, timeout=90)
    if r.returncode != 0:
        raise ValueError((r.stderr or r.stdout).strip()[:200] or f'{args[0]}: Fehler {r.returncode}')
    return r.stdout


def _hostname(name):
    if not re.fullmatch(r'[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?', name):
        raise ValueError('nur Buchstaben, Ziffern und Bindestrich, höchstens 63 Zeichen')
    with open('/etc/hosts') as f:
        hosts = [z for z in f.read().splitlines() if not z.startswith('127.0.1.1')]
    with open('/etc/hosts', 'w') as f:
        f.write('\n'.join(hosts + [f'127.0.1.1\t{name}']) + '\n')
    with open('/etc/hostname', 'w') as f:
        f.write(name + '\n')
    _run('hostname', name)


def _zeitzone(zone):
    if not re.fullmatch(r'[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*', zone) or not os.path.isfile('/usr/share/zoneinfo/' + zone):
        raise ValueError('unbekannte Zeitzone')
    if os.path.lexists('/etc/localtime'):
        os.remove('/etc/localtime')
    os.symlink('/usr/share/zoneinfo/' + zone, '/etc/localtime')
    with open('/etc/timezone', 'w') as f:
        f.write(zone + '\n')


def _land(code):
    from . import wlan
    from ..settings import store
    try:
        wlan.land_setzen(code.upper())
    except wlan.Fehler as e:
        raise ValueError(str(e))
    store.aendern({'wlan': {'land': code.upper()}})


def _wlan(ssid, kennwort):
    """Profil nur ablegen - NetworkManager verbindet von selbst; der Hotspot folgt dem Kanal"""
    from . import wlan
    try:
        text = wlan.profil_text(ssid, kennwort)
    except wlan.Fehler as e:
        raise ValueError(str(e))
    pfad = wlan._dateiname(ssid)
    fd = os.open(pfad + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
    os.replace(pfad + '.tmp', pfad)
    subprocess.run(['nmcli', 'connection', 'reload'], capture_output=True, timeout=30)


def _hotspot(werte):
    from ..settings import store
    from . import hotspot, wlan
    neu = {}
    if werte.get('hotspot'):
        if werte['hotspot'].lower() not in hotspot.MODI:
            raise ValueError('hotspot muss dauerhaft, ersatz oder aus sein')
        neu['hotspot'] = werte['hotspot'].lower()
    if werte.get('hotspot_name'):
        neu['hotspot_name'] = werte['hotspot_name']
    if werte.get('hotspot_kennwort'):
        neu['hotspot_kennwort'] = werte['hotspot_kennwort']
    if not neu:
        return
    try:        # Name und Kennwort prüfen, bevor sie gelten - sonst gäbe es gar keinen Hotspot
        hotspot.profil_text(neu.get('hotspot_name', 'pi-ager'), neu.get('hotspot_kennwort', '1234567890'), 'wlan0', 6)
    except wlan.Fehler as e:
        raise ValueError(str(e))
    store.aendern({'wlan': neu})


def _web(kennwort):
    from ..web import auth
    auth.passwort_setzen(kennwort)
    import shutil
    from ..settings import store
    for name in ('web.json', 'sicherung.key'):       # als root angelegt, die Weboberfläche läuft als www-data
        pfad = os.path.join(store.basis(), name)
        if os.path.exists(pfad):
            shutil.chown(pfad, 'www-data', 'www-data')
            os.chmod(pfad, 0o660)


def _ssh(kennwort):
    if len(kennwort) < 8:
        raise ValueError('mindestens 8 Zeichen')
    if any(c in kennwort for c in '\r\n\0'):
        raise ValueError('ungültige Zeichen')
    import grp
    vorhanden = {g.gr_name for g in grp.getgrall()}
    _run('usermod', '-s', '/bin/bash', '-aG', ','.join(g for g in GRUPPEN if g in vorhanden), BENUTZER)
    _run('chpasswd', eingabe=f'{BENUTZER}:{kennwort}\n')
    subprocess.run(['systemctl', 'enable', '--now', '--no-block', 'ssh.service'], capture_output=True, timeout=300)


def einrichten():
    """jede Angabe für sich: eine falsche verhindert die anderen nicht"""
    pfad = next((p for p in DATEIEN if os.path.isfile(p)), None)
    text = ''
    if pfad:
        with open(pfad, 'rb') as f:
            text = f.read().decode('utf-8', 'replace')
    werte = lesen(text)
    meldungen = []

    def schritt(name, funktion, *args):
        try:
            funktion(*args)
            meldungen.append(f'{name}: übernommen')
        except Exception as e:                    # Ergebnis steht in pi-ager-ergebnis.txt, der Start geht weiter
            meldungen.append(f'{name}: NICHT übernommen ({e})')

    if werte.get('rechnername'):
        schritt('rechnername', _hostname, werte['rechnername'])
    if werte.get('zeitzone'):
        schritt('zeitzone', _zeitzone, werte['zeitzone'])
    schritt('land', _land, werte.get('land') or 'DE')
    if any(werte.get(k) for k in ('hotspot', 'hotspot_name', 'hotspot_kennwort')):
        schritt('hotspot', _hotspot, werte)
    if werte.get('wlan_name'):
        schritt('wlan', _wlan, werte['wlan_name'], werte.get('wlan_kennwort', ''))
    if werte.get('web_kennwort'):
        schritt('web_kennwort', _web, werte['web_kennwort'])
    if werte.get('ssh_kennwort'):
        schritt('ssh', _ssh, werte['ssh_kennwort'])
    if werte.get('display', '').lower() == 'aus':
        if os.path.exists(MERKER_DISPLAY):
            os.remove(MERKER_DISPLAY)
        meldungen.append('display: Erkennung aus')

    for m in meldungen:
        log.info('%s', m)
    if pfad:
        try:
            neu = ohne_kennwoerter(text)
            if neu != text:
                with open(pfad, 'w', encoding='utf-8', newline='') as f:
                    f.write(neu)
            with open(os.path.join(os.path.dirname(pfad), 'pi-ager-ergebnis.txt'), 'w', encoding='utf-8',
                      newline='\r\n') as f:
                f.write('Pi-Ager, erster Start\n' + '\n'.join(meldungen) + '\n')
        except OSError as e:
            log.warning('%s: %s', pfad, e)
    for datei in (PRESET, MERKER):
        if os.path.exists(datei):
            os.remove(datei)
    os.sync()
    return meldungen


# ------------------------------------------------------------------ Display
def typ_von_modell(modell):
    """'NX3224T028_011R' -> 3 (Nummer aus DISPLAY_TYPEN) oder None"""
    from .update import DISPLAY_TYPEN
    m = (modell or '').upper()
    return next((nr for nr, name in DISPLAY_TYPEN.items() if m.startswith(name)), None)


def display(port='/dev/serial0', versuche=VERSUCHE, pause=PAUSE, verbinden=None, uebertragen=None, warten=time.sleep):
    """-> 'fertig' | 'kein Display' | 'unbekannt' | 'Fehler' | 'schon eingerichtet'"""
    from ..settings import store
    from . import nextion_flash, update
    verbinden = verbinden or nextion_flash.verbinden
    uebertragen = uebertragen or update.display_firmware
    if store.laden()['anbindung'].get('display_aktiv'):      # inzwischen von Hand eingerichtet
        _display_erledigt()
        return 'schon eingerichtet'
    modell = None
    for i in range(versuche):
        if i:
            warten(pause)
        try:
            s, baud, modell = verbinden(port)
            s.close()
            break
        except nextion_flash.Fehler as e:
            log.info('Versuch %d: %s', i + 1, e)
    if modell is None:
        log.info('Kein Display gefunden, nächster Versuch beim nächsten Einschalten')
        return 'kein Display'
    typ = typ_von_modell(modell)
    if typ is None:
        update.status('fehler', f'Display {modell} erkannt, dafür gibt es keine Pi-Ager-Firmware. '
                      f'Passend sind {", ".join(sorted(update.DISPLAY_TYPEN.values()))}.', False)
        return 'unbekannt'
    log.info('Display %s erkannt (%d Baud), Firmware wird übertragen', modell, baud)
    try:
        uebertragen(update.eingebaute_firmware(typ), behalten=True, typ=typ, port=port)
    except update.Fehler as e:
        # Merker bleibt: Nach Aus- und Einschalten nimmt das Display den Upload wieder an
        update.status('fehler', f'Display {modell}: {e}', False)
        return 'Fehler'
    store.aendern({'anbindung': {'display_aktiv': True, 'display_typ': typ}})
    _display_erledigt()
    subprocess.run(['systemctl', 'restart', '--no-block', 'piager-nextion.service'], capture_output=True, timeout=60)
    return 'fertig'


def _display_erledigt():
    if os.path.exists(MERKER_DISPLAY):
        os.remove(MERKER_DISPLAY)


def main(argv):
    logging.basicConfig(level=os.environ.get('PIAGER_LOG', 'INFO'), format='%(levelname)s %(message)s')
    if argv == ['einrichten']:
        einrichten()
        return 0
    if argv == ['display']:
        log.info('Display: %s', display())
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
