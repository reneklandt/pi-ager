# -*- coding: utf-8 -*-
"""
Update und Datensicherung der Neufassung (laeuft als root).

Aufbau auf dem Pi:
  /opt/piager/releases/<version>/   je installierte Version (piager/, install.sh, ...)
  /opt/piager/aktuell -> releases/<version>        davon laufen die Dienste
  /opt/piager/vorherige                            Version vor dem letzten Update (fuer "zurueck")
  /opt/piager/venv                                 Python-Umgebung (bleibt bei Updates)
  /var/lib/pi-ager/sicherungen/*.tar.gz            Datensicherungen (vor jedem Update automatisch)
  /var/lib/pi-ager/update/                         Auftraege der Weboberflaeche und Status

Ablauf eines Updates:
  1. Paket pruefen (tar.gz mit piager/VERSION, keine Pfade ausserhalb)
  2. Daten sichern: /etc/pi-ager, /var/lib/pi-ager (ohne Sicherungen), alte Pi-Ager-Datenbank falls vorhanden
  3. auspacken nach releases/<version>, Python-Dateien uebersetzen, Probeimport
  4. aktuell umschalten, Dienste neu starten
  5. Gesundheitspruefung (Regeldienst schreibt Zustand, Weboberflaeche antwortet) - sonst automatisch zurueck

Aufruf:
  piager-update sichern [grund]          Datensicherung anlegen
  piager-update installieren PAKET       Update aus Datei
  piager-update zurueck                  vorherige Version wieder aktivieren
  piager-update liste                    installierte Versionen und Sicherungen
  piager-update auftrag                  Auftrag der Weboberflaeche ausfuehren (systemd piager-update.path):
                                         installieren, online, zurueck, sichern, nfs, neustart, herunterfahren
  piager-update nfs                      jetzt auf die NFS-Freigabe sichern (Einstellungen → Sicherung auf NAS)
  piager-update nfs-zeitplan             vom Timer piager-nfs.timer: zur eingestellten Uhrzeit sichern
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

BASIS = os.environ.get('PIAGER_BASIS', '/opt/piager')
ETC = os.environ.get('PIAGER_ETC', '/etc/pi-ager')
VAR = os.environ.get('PIAGER_VAR', '/var/lib/pi-ager')
RUN = os.environ.get('PIAGER_RUN', '/run/pi-ager')
ALTE_DB = os.environ.get('PIAGER_ALTE_DB', '/var/www/config/pi-ager.sqlite3')
DIENSTE = ('piager-regelung', 'piager-mi', 'piager-nextion', 'piager-web', 'piager-wlan')
VERSION_MUSTER = re.compile(r'^[0-9][0-9A-Za-z.+-]{0,40}$')
SICHERUNGEN_BEHALTEN = 5          # Wunsch René 18.12.2026 (vorher 10)
RELEASES_BEHALTEN = 3


class Fehler(Exception):
    pass


def _pfad(*teile):
    return os.path.join(*teile)


def _gruppe_www(pfad, modus):
    """Weboberflaeche (www-data) darf Auftraege ablegen bzw. Sicherungen lesen"""
    try:
        import grp
        os.chown(pfad, 0, grp.getgrnam('www-data').gr_gid)
        os.chmod(pfad, modus)
    except (KeyError, PermissionError, ImportError, OSError):
        pass


def updateverzeichnis():
    d = _pfad(VAR, 'update')
    os.makedirs(_pfad(d, 'eingang'), exist_ok=True)
    if os.geteuid() == 0:
        _gruppe_www(d, 0o2770)
        _gruppe_www(_pfad(d, 'eingang'), 0o2770)
    return d


def status(phase, text, ok=None, **mehr):
    d = updateverzeichnis()
    s = {'phase': phase, 'text': text, 'ok': ok, 'zeit': time.time(), **mehr}
    tmp = _pfad(d, 'status.json.tmp')
    with open(tmp, 'w') as f:
        json.dump(s, f, ensure_ascii=False)
    os.chmod(tmp, 0o664)
    os.replace(tmp, _pfad(d, 'status.json'))
    print(f'[{phase}] {text}', flush=True)


def version_von(verzeichnis):
    try:
        with open(_pfad(verzeichnis, 'piager', 'VERSION')) as f:
            return f.read().strip()
    except OSError:
        return None


def aktuelle_version():
    return version_von(_pfad(BASIS, 'aktuell'))


# ------------------------------------------------------------------ Datensicherung
def sichern(grund='manuell', extern=False):
    """tar.gz mit Einstellungen, Laufzeitdaten und (falls vorhanden) der alten Pi-Ager-Datenbank.
    Der Schluessel der Sicherungs-Verschluesselung kommt nie hinein; extern=True (NAS) laesst auch den
    Sitzungsschluessel der Weboberflaeche weg (nach dem Zurueckspielen einmal neu anmelden)."""
    ziel_dir = _pfad(VAR, 'sicherungen')
    os.makedirs(ziel_dir, exist_ok=True)
    if os.geteuid() == 0:
        _gruppe_www(ziel_dir, 0o2750)
    grund = re.sub(r'[^0-9A-Za-z._-]', '_', grund)[:60]
    name = time.strftime('%Y-%m-%d_%H%M%S') + f'_{grund}.tar.gz'
    ziel = _pfad(ziel_dir, name)

    def filter_(info):
        teile = info.name.split('/')
        if len(teile) > 1 and teile[0] == 'var' and teile[1] in ('sicherungen', 'update'):
            return None
        if info.name == 'etc/sicherung.key' or (extern and info.name == 'etc/web.json'):
            return None
        return info
    with tarfile.open(ziel + '.tmp', 'w:gz') as tar:
        if os.path.isdir(ETC):
            tar.add(ETC, arcname='etc', filter=filter_)
            web = os.path.join(ETC, 'web.json')
            if extern and os.path.isfile(web):
                try:
                    with open(web, encoding='utf-8') as f:
                        w = json.load(f)
                except (OSError, ValueError):
                    w = None
                if isinstance(w, dict):
                    w.pop('schluessel', None)
                    daten = (json.dumps(w, indent=2, sort_keys=True) + '\n').encode()
                    wi = tarfile.TarInfo('etc/web.json')
                    wi.size, wi.mtime, wi.mode = len(daten), int(time.time()), 0o660
                    tar.addfile(wi, io.BytesIO(daten))
        if os.path.isdir(VAR):
            tar.add(VAR, arcname='var', filter=filter_)
        if os.path.isfile(ALTE_DB):
            tar.add(ALTE_DB, arcname='alt/pi-ager.sqlite3')
        info = tarfile.TarInfo('SICHERUNG.txt')
        text = (f'Pi-Ager Datensicherung {time.strftime("%d.%m.%Y %H:%M")}, Grund: {grund}\n'
                f'Version: {aktuelle_version() or "unbekannt"}\n'
                'etc/ -> /etc/pi-ager   var/ -> /var/lib/pi-ager   alt/ -> alte Datenbank des Originals\n'
                'Zurueckspielen: Dienste stoppen, Ordner zurueckkopieren, Dienste starten.\n').encode()
        info.size = len(text)
        tar.addfile(info, io.BytesIO(text))
    os.replace(ziel + '.tmp', ziel)
    if os.geteuid() == 0:
        _gruppe_www(ziel, 0o640)
    alte = sorted(f for f in os.listdir(ziel_dir) if f.endswith('.tar.gz'))
    for f in alte[:-SICHERUNGEN_BEHALTEN]:
        os.remove(_pfad(ziel_dir, f))
    return ziel


# ------------------------------------------------------------------ Paket
def pruefen(paket):
    """liefert (oberster Ordner im Archiv, Version)"""
    try:
        tar = tarfile.open(paket, 'r:gz')
    except (tarfile.TarError, OSError) as e:
        raise Fehler(f'Kein gültiges Paket (tar.gz): {e}')
    with tar:
        namen = tar.getnames()
        for m in tar.getmembers():
            n = m.name
            if n.startswith('/') or '..' in n.split('/') or m.issym() or m.islnk() or m.isdev():
                raise Fehler(f'Unzulässiger Eintrag im Paket: {n}')
        kopf = {n.split('/')[0] for n in namen if n}
        if len(kopf) != 1:
            raise Fehler('Das Paket muss genau einen obersten Ordner enthalten.')
        oben = kopf.pop()
        try:
            v = tar.extractfile(f'{oben}/piager/VERSION').read().decode().strip()
        except (KeyError, AttributeError):
            raise Fehler('piager/VERSION fehlt – das ist kein Pi-Ager-Paket der Neufassung.')
    if not VERSION_MUSTER.match(v):
        raise Fehler(f'Ungültige Version „{v}“.')
    return oben, v


def _python():
    p = _pfad(BASIS, 'venv', 'bin', 'python')
    return p if os.path.exists(p) else sys.executable


def _probe(verzeichnis):
    """uebersetzen und die Hauptmodule importieren - ohne Hardware"""
    r = subprocess.run([_python(), '-m', 'compileall', '-q', 'piager'], cwd=verzeichnis, capture_output=True, text=True)
    if r.returncode:
        raise Fehler('Übersetzen fehlgeschlagen: ' + (r.stdout + r.stderr)[-400:])
    r = subprocess.run([_python(), '-c', 'import piager.core.dienst, piager.web.app, piager.core.mithermometer, '
                        'piager.werkzeuge.update'], cwd=verzeichnis, capture_output=True, text=True,
                       env={**os.environ, 'PIAGER_HARDWARE': 'sim'})
    if r.returncode:
        raise Fehler('Probeimport fehlgeschlagen: ' + r.stderr[-400:])


def _umschalten(ziel):
    """aktuell -> ziel (atomar), vorherige merken"""
    link = _pfad(BASIS, 'aktuell')
    alt = os.path.realpath(link) if os.path.islink(link) else None
    tmp = link + '.neu'
    if os.path.lexists(tmp):
        os.remove(tmp)
    os.symlink(os.path.relpath(ziel, BASIS), tmp)
    os.replace(tmp, link)
    if alt and alt != os.path.realpath(ziel):
        with open(_pfad(BASIS, 'vorherige'), 'w') as f:
            f.write(alt)
    return alt


def _systemctl(*args):
    if os.environ.get('PIAGER_OHNE_SYSTEMD'):
        return 0
    return subprocess.run(['systemctl', *args], capture_output=True).returncode


def _port():
    """PIAGER_PORT aus /opt/piager/umgebung (vom Installer geschrieben)"""
    try:
        with open(_pfad(BASIS, 'umgebung')) as f:
            for z in f:
                if z.startswith('PIAGER_PORT='):
                    return int(z.split('=', 1)[1].strip())
    except (OSError, ValueError):
        pass
    return 80


UNIT_ZIEL = '/etc/systemd/system'


def _units_aktualisieren(release):
    """systemd-Units aus der neuen Version uebernehmen, falls geaendert"""
    if os.environ.get('PIAGER_OHNE_SYSTEMD'):
        return False
    quelle = _pfad(release, 'piager', 'system')
    geaendert = False
    neue = []
    if not os.path.isdir(quelle):
        return False
    for n in sorted(os.listdir(quelle)):
        if not (n.startswith('piager-') and n.endswith(('.service', '.path', '.timer'))):
            continue
        neu = open(_pfad(quelle, n), 'rb').read()
        ziel = _pfad(UNIT_ZIEL, n)
        try:
            alt = open(ziel, 'rb').read()
        except OSError:
            alt = None
        if alt != neu:
            with open(ziel + '.tmp', 'wb') as f:
                f.write(neu)
            os.replace(ziel + '.tmp', ziel)
            geaendert = True
            if alt is None and b'[Install]' in neu:
                neue.append(n)
    if geaendert:
        _systemctl('daemon-reload')
    for n in neue:                       # mit einem Update neu hinzugekommene Dienste/Timer einschalten
        _systemctl('enable', n)
        if n.endswith('.timer'):
            _systemctl('start', n)
    return geaendert


def _gesund(seit, wartezeit=60):
    """Regeldienst schreibt Zustand nach 'seit', Weboberflaeche antwortet"""
    if os.environ.get('PIAGER_OHNE_SYSTEMD'):
        return True, ''
    ende = time.time() + wartezeit
    regel = web = False
    while time.time() < ende and not (regel and web):
        try:
            regel = regel or os.path.getmtime(_pfad(RUN, 'zustand.json')) > seit
        except OSError:
            pass
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{_port()}/anmelden', timeout=3) as r:
                web = web or r.status in (200, 302)
        except Exception:
            pass
        time.sleep(2)
    if regel and web:
        return True, ''
    return False, ('Regeldienst schreibt keinen Zustand' if not regel else 'Weboberfläche antwortet nicht')


def _neu_starten():
    for d in DIENSTE:
        _systemctl('restart', d)


def installieren(paket):
    status('pruefen', 'Paket wird geprüft …', None)
    oben, version = pruefen(paket)
    vorher = aktuelle_version()
    status('sichern', f'Daten werden gesichert (vor Update {vorher or "?"} → {version}) …', None, version=version)
    sicherung = sichern(f'vor-update-{version}')
    releases = _pfad(BASIS, 'releases')
    os.makedirs(releases, exist_ok=True)
    status('auspacken', f'Version {version} wird ausgepackt …', None, version=version, sicherung=os.path.basename(sicherung))
    tmp = tempfile.mkdtemp(prefix='.neu-', dir=releases)
    try:
        with tarfile.open(paket, 'r:gz') as tar:
            try:
                tar.extractall(tmp, filter='data')
            except TypeError:                            # Python < 3.12 ohne filter
                tar.extractall(tmp)
        quelle = _pfad(tmp, oben)
        _probe(quelle)
        ziel = _pfad(releases, version)
        if os.path.exists(ziel):
            if os.path.realpath(_pfad(BASIS, 'aktuell')) == os.path.realpath(ziel):
                ziel = _pfad(releases, f'{version}-{time.strftime("%Y%m%d%H%M%S")}')
            else:
                shutil.rmtree(ziel)
        os.replace(quelle, ziel)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    status('umschalten', f'Umschalten auf {version}, Dienste starten neu …', None, version=version)
    start = time.time()
    alt = _umschalten(ziel)
    _units_aktualisieren(ziel)
    _neu_starten()
    ok, grund = _gesund(start)
    if not ok:
        if alt:
            _umschalten(alt)
            _units_aktualisieren(alt)
            _neu_starten()
        status('fehler', f'Version {version} startet nicht ({grund}). Zurück auf {vorher}. Daten gesichert in '
               f'{os.path.basename(sicherung)}.', False, version=vorher)
        raise Fehler(grund)
    _aufraeumen()
    status('fertig', f'Update auf {version} abgeschlossen. Sicherung: {os.path.basename(sicherung)}.', True,
           version=version, sicherung=os.path.basename(sicherung))
    return version


def zurueck():
    try:
        with open(_pfad(BASIS, 'vorherige')) as f:
            ziel = f.read().strip()
    except OSError:
        raise Fehler('Keine vorherige Version bekannt.')
    if not os.path.isdir(ziel):
        raise Fehler(f'Vorherige Version fehlt: {ziel}')
    status('sichern', 'Daten werden gesichert …', None)
    sichern('vor-zurueck')
    _umschalten(ziel)
    _units_aktualisieren(ziel)
    _neu_starten()
    v = aktuelle_version()
    status('fertig', f'Zurück auf Version {v}.', True, version=v)
    return v


def _aufraeumen():
    releases = _pfad(BASIS, 'releases')
    behalten = {os.path.realpath(_pfad(BASIS, 'aktuell'))}
    try:
        with open(_pfad(BASIS, 'vorherige')) as f:
            behalten.add(os.path.realpath(f.read().strip()))
    except OSError:
        pass
    alle = sorted((_pfad(releases, d) for d in os.listdir(releases) if not d.startswith('.')),
                  key=os.path.getmtime)
    for d in alle[:-RELEASES_BEHALTEN]:
        if os.path.realpath(d) not in behalten:
            shutil.rmtree(d, ignore_errors=True)


def liste():
    releases = _pfad(BASIS, 'releases')
    aktuell = os.path.realpath(_pfad(BASIS, 'aktuell'))
    versionen = []
    if os.path.isdir(releases):
        for d in sorted(os.listdir(releases)):
            if not d.startswith('.'):
                p = _pfad(releases, d)
                versionen.append({'ordner': d, 'version': version_von(p), 'aktiv': os.path.realpath(p) == aktuell})
    sd = _pfad(VAR, 'sicherungen')
    sicherungen = sorted((f for f in os.listdir(sd) if f.endswith('.tar.gz')), reverse=True) if os.path.isdir(sd) else []
    return {'versionen': versionen, 'sicherungen': sicherungen, 'aktuell': aktuelle_version()}


def auftrag():
    """von der Weboberflaeche: update/auftrag.json {"aktion": "installieren"|"zurueck"|"sichern"}"""
    d = updateverzeichnis()
    pfad = _pfad(d, 'auftrag.json')
    try:
        with open(pfad) as f:
            a = json.load(f)
    except (OSError, ValueError):
        return
    finally:
        if os.path.exists(pfad):
            os.remove(pfad)
    try:
        if a.get('aktion') == 'installieren':
            paket = _pfad(d, 'eingang', 'paket.tar.gz')
            try:
                installieren(paket)
            finally:
                if os.path.exists(paket):
                    os.remove(paket)
        elif a.get('aktion') == 'online':
            from . import online
            from ..settings import store
            sy = store.laden()['system']
            status('pruefen', 'Lade das Update von GitHub …')
            fortschritt = lambda n, g: status('pruefen', f'Lade das Update von GitHub … {n * 100 // g} %')
            try:
                paket, v = online.laden(sy.get('update_quelle') or 'reneklandt/pi-ager', sy.get('update_token') or None,
                                        _pfad(d, 'eingang'), fortschritt)
            except online.Fehler as e:
                raise Fehler(str(e))
            if v == aktuelle_version():
                os.remove(paket)
                status('fertig', f'Version {online.anzeige(v)} ist bereits installiert.', True)
                return
            try:
                installieren(paket)
            finally:
                if os.path.exists(paket):
                    os.remove(paket)
        elif a.get('aktion') == 'nfs':
            # eigener Dienst: ein Abbild der SD-Karte dauert laenger als ein Auftrag darf
            from . import online
            online.nfs_status(None, 'Sicherung auf NFS startet …')
            if subprocess.run(['systemctl', 'start', '--no-block', 'piager-nfs.service']).returncode != 0:
                nfs_ausfuehren()
        elif a.get('aktion') == 'display':
            if a.get('quelle') == 'eingebaut':
                display_firmware(eingebaute_firmware(a.get('typ')), behalten=True, typ=a.get('typ'))
            else:
                display_firmware(_pfad(d, 'eingang', 'display.tft'))
        elif a.get('aktion') == 'wlan':                 # eigenes Ergebnis in wlan.json, Update-Status bleibt
            from . import wlan
            wlan.auftrag(a, d)
        elif a.get('aktion') == 'zurueck':
            zurueck()
        elif a.get('aktion') == 'sicherung_loeschen':
            name = os.path.basename(str(a.get('name') or ''))
            pfad = _pfad(VAR, 'sicherungen', name)
            if not re.match(r'^[0-9A-Za-z._-]+\.tar\.gz$', name) or not os.path.isfile(pfad):
                raise Fehler('Sicherung nicht gefunden.')
            os.remove(pfad)
            status('fertig', f'Sicherung gelöscht: {name}', True)
        elif a.get('aktion') == 'sichern':
            z = sichern('manuell')
            status('fertig', f'Datensicherung erstellt: {os.path.basename(z)}', True, sicherung=os.path.basename(z))
        elif a.get('aktion') in ('neustart', 'herunterfahren'):
            # wie im Original (Admin: Neustart / Herunterfahren) - vorher Daten sichern
            sichern('vor-' + a['aktion'])
            status('fertig', 'Pi startet neu …' if a['aktion'] == 'neustart' else 'Pi fährt herunter …', True)
            _systemctl('reboot' if a['aktion'] == 'neustart' else 'poweroff')
    except Fehler as e:
        if not str(e).startswith('Regeldienst') and not str(e).startswith('Weboberfläche'):
            status('fehler', str(e), False)
    except Exception as e:                               # unerwartet: sichtbar machen
        status('fehler', f'Unerwarteter Fehler: {e}', False)
        raise


DISPLAY_TYPEN = {1: 'NX3224K028', 2: 'NX3224F028', 3: 'NX3224T028', 4: 'NX3224K024', 5: 'NX3224F024',
                 6: 'NX3224T024'}


def eingebaute_firmware(typ):
    """Pfad der mitgelieferten Display-Firmware (wie im Original /var/www/nextion/<Typ>/pi-ager.tft) oder None"""
    name = DISPLAY_TYPEN.get(int(typ or 0)) if str(typ or '').isdigit() else None
    if not name:
        return None
    paket = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))        # .../piager
    for pfad in (os.path.join(paket, 'display', name + '.tft'),                  # Installationspaket
                 os.path.join(os.path.dirname(paket), 'var', 'www', 'nextion', name, 'pi-ager.tft')):  # Quellen
        if os.path.isfile(pfad):
            return pfad
    return None


def display_firmware(datei, behalten=False, typ=None, port='/dev/serial0'):
    """Nextion-Firmware (.tft) uebertragen wie das Original (Fortschritt in Prozent im Update-Status)"""
    from . import nextion_flash
    if not datei or not os.path.isfile(datei):
        raise Fehler('Firmware-Datei für diesen Display-Typ nicht gefunden.')
    name = DISPLAY_TYPEN.get(int(typ)) if str(typ or '').isdigit() else None
    status('display', 'Verbindung zum Display wird aufgebaut …', fortschritt=0)
    _systemctl('stop', 'piager-nextion')
    im_upload = False
    try:
        def melden(p):
            status('display', f'Firmware wird übertragen: {p} %', fortschritt=p)
        try:
            r = nextion_flash.flashen(datei, port=port, typ=name, fortschritt=melden)
        except nextion_flash.Fehler as e:
            im_upload = e.im_upload
            raise Fehler(str(e))
        except OSError as e:
            im_upload = True                         # unbekannt, wie weit: Schnittstelle frei lassen
            raise Fehler(f'Übertragung fehlgeschlagen: {e}. Pi-Ager kurz stromlos machen, dann erneut starten.')
        status('fertig', f"Firmware übertragen ({r['modell'] or 'Display'}). Das Display startet neu.", True,
               fortschritt=100)
    finally:
        if not behalten and os.path.exists(datei):
            os.remove(datei)
        # Steckt das Display nach einem Abbruch im Update-Modus, wuerden die Befehle des Display-Dienstes als
        # Firmware geschrieben (am echten Pi-Ager 18.12.2026). Dann bleibt der Dienst aus bis zum Neustart.
        if not im_upload:
            _systemctl('start', 'piager-nextion')


def nfs_ausfuehren():
    from . import online
    from ..settings import store
    from ..core import reifetabelle
    e = store.laden()['sicherung']
    online.nfs_status(None, 'Sicherung auf NFS läuft …')
    try:
        from . import verschluesselung
        dateien = online.nfs_sichern(e, lambda: sichern('nfs', extern=True), reifetabelle_laeuft=bool(reifetabelle.laden()),
                                     schluessel=verschluesselung.laden())
        online.nfs_status(True, 'Gesichert: ' + ', '.join(dateien), dateien=dateien)
    except (online.Fehler, OSError, subprocess.SubprocessError) as fehler:
        online.nfs_status(False, f'Sicherung auf NFS fehlgeschlagen: {fehler}')
        raise Fehler(str(fehler))


def nfs_zeitplan():
    """vom Timer piager-nfs.timer: zur eingestellten Uhrzeit einmal am Tag"""
    from . import online
    from ..settings import store
    e = store.laden()['sicherung']
    letzte = (online.nfs_status_lesen() or {}).get('zeit')
    if online.nfs_faellig(e, letzte=letzte):
        try:
            nfs_ausfuehren()
        except Fehler:
            pass


def main(argv):
    if not argv or argv[0] in ('-h', '--help', 'hilfe'):
        print(__doc__)
        return 0
    befehl, rest = argv[0], argv[1:]
    try:
        if befehl == 'sichern':
            print(sichern(rest[0] if rest else 'manuell'))
        elif befehl == 'installieren' and rest:
            installieren(os.path.abspath(rest[0]))
        elif befehl == 'zurueck':
            zurueck()
        elif befehl == 'liste':
            print(json.dumps(liste(), ensure_ascii=False, indent=2))
        elif befehl == 'auftrag':
            auftrag()
        elif befehl == 'nfs':
            nfs_ausfuehren()
        elif befehl == 'nfs-zeitplan':
            nfs_zeitplan()
        else:
            print(__doc__)
            return 2
    except Fehler as e:
        print(f'Fehler: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
