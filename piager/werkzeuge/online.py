# -*- coding: utf-8 -*-
"""
Online-Update aus GitHub-Releases und Sicherung auf eine NFS-Freigabe.

Online-Update:
  suchen(quelle, token)  -> neueste Version im Release des Projekts (Datei pi-ager-*.tar.gz + SHA256SUMS)
  laden(quelle, token)   -> Paket herunterladen, Pruefsumme gegen SHA256SUMS pruefen, Pfad zurueck
  Die Weboberflaeche sucht (als www-data), installiert wird vom Update-Dienst (root) ueber einen Auftrag.
  Bei privaten Projekten braucht es einen Lese-Token; er wird nie in Adressen geschrieben, und bei der
  Weiterleitung zum Download-Server faellt er weg.

NFS-Sicherung (Original pi-ager_backup.sh):
  nfs_sichern(e)         Datensicherung (+ optional Abbild der SD-Karte) auf die Freigabe, alte rotieren
  nfs_zeitplan()         vom Timer alle 15 min: zur eingestellten Uhrzeit einmal am Tag
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.github.com'
PAKET_MUSTER = re.compile(r'^pi-ager-(?:neu-)?([0-9][0-9A-Za-z.+-]{0,40})\.tar\.gz$')
QUELLE_MUSTER = re.compile(r'^[A-Za-z0-9_.-]{1,60}/[A-Za-z0-9_.-]{1,100}$')
MOUNT = '/mnt/piager-nfs'


class Fehler(Exception):
    pass


def anzeige(version):
    """4.1.3-mod-1.0 -> 4.1.3-mod 1.0 (so heisst die Version; technisch ohne Leerzeichen)"""
    return re.sub(r'-mod-', '-mod ', version or '', flags=re.I)


def schluessel(version):
    """Vergleich: 4.1.3-mod-1.2 > 4.1.3-mod-1.0 > fruehere Entwicklungsstaende (2026.12.x-MOD)"""
    zahlen = tuple(int(x) for x in re.findall(r'\d+', version or ''))
    if zahlen and zahlen[0] >= 2000:            # Datumsversionen der Entwicklung vor 4.1.3-mod 1.0
        return (0,) + zahlen
    return (1,) + zahlen


def neuer(a, b):
    return schluessel(a) > schluessel(b)


class _OhneAuthWeiter(urllib.request.HTTPRedirectHandler):
    """Token nur an api.github.com, nie an den Download-Server (signierte Adresse)"""

    def redirect_request(self, req, fp, code, msg, headers, neu):
        r = super().redirect_request(req, fp, code, msg, headers, neu)
        if r is not None and urllib.parse.urlsplit(neu).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            for k in list(r.headers):
                if k.lower() == 'authorization':
                    del r.headers[k]
            r.unredirected_hdrs.pop('Authorization', None)
        return r


def _anfrage(url, token=None, accept='application/vnd.github+json', zeit=30):
    if urllib.parse.urlsplit(url).hostname != 'api.github.com':
        raise Fehler('unerwartete Adresse')
    r = urllib.request.Request(url, headers={'Accept': accept, 'User-Agent': 'pi-ager-update',
                                             'X-GitHub-Api-Version': '2022-11-28'})
    if token:
        r.add_unredirected_header('Authorization', f'Bearer {token}')
    oeffner = urllib.request.build_opener(_OhneAuthWeiter)
    try:
        return oeffner.open(r, timeout=zeit)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Fehler('GitHub verweigert den Zugriff – Token fehlt, abgelaufen oder ohne Leserecht.')
        if e.code == 404:
            raise Fehler('Kein Release gefunden (Projektname falsch oder privat ohne Token).')
        raise Fehler(f'GitHub antwortet mit Fehler {e.code}.')
    except (urllib.error.URLError, OSError) as e:
        raise Fehler(f'GitHub nicht erreichbar ({getattr(e, "reason", e)}). Hat der Pi Internet?')


def suchen(quelle, token=None):
    """-> {'version', 'anzeige', 'name', 'datum', 'notiz', 'paket': asset, 'summen': asset}"""
    if not QUELLE_MUSTER.match(quelle or ''):
        raise Fehler('GitHub-Projekt bitte als besitzer/projekt angeben.')
    with _anfrage(f'{API}/repos/{quelle}/releases?per_page=10', token) as a:
        releases = json.load(a)
    kandidaten = []
    for rel in releases:
        if rel.get('draft'):
            continue
        dateien = {x.get('name'): x for x in rel.get('assets') or []}
        for name, asset in dateien.items():
            m = PAKET_MUSTER.match(name or '')
            if m:
                kandidaten.append({'version': m.group(1), 'anzeige': anzeige(m.group(1)), 'name': name,
                                   'datum': rel.get('published_at'), 'titel': rel.get('name') or rel.get('tag_name'),
                                   'notiz': (rel.get('body') or '')[:3000], 'vorab': bool(rel.get('prerelease')),
                                   'paket': {'id': asset['id'], 'groesse': asset.get('size')},
                                   'summen': ({'id': dateien['SHA256SUMS']['id']} if 'SHA256SUMS' in dateien else None)})
    if not kandidaten:
        raise Fehler('Im Projekt gibt es kein Release mit einem Paket pi-ager-….tar.gz.')
    stabil = [k for k in kandidaten if not k['vorab']] or kandidaten
    return max(stabil, key=lambda k: schluessel(k['version']))


def _asset(quelle, asset_id, token):
    return _anfrage(f'{API}/repos/{quelle}/releases/assets/{int(asset_id)}', token, accept='application/octet-stream',
                    zeit=120)


def laden(quelle, token, ziel_dir, fortschritt=None):
    """neueste Version laden und pruefen -> (pfad, version)"""
    info = suchen(quelle, token)
    if not info.get('summen'):
        raise Fehler('Im Release fehlt SHA256SUMS – ohne Prüfsumme wird nichts installiert.')
    with _asset(quelle, info['summen']['id'], token) as a:
        summen = a.read(100000).decode('utf-8', 'replace')
    soll = None
    for zeile in summen.splitlines():
        teile = zeile.split()
        if len(teile) == 2 and teile[1].lstrip('*') == info['name']:
            soll = teile[0].lower()
    if not soll or not re.fullmatch(r'[0-9a-f]{64}', soll):
        raise Fehler(f'Keine Prüfsumme für {info["name"]} in SHA256SUMS.')
    os.makedirs(ziel_dir, exist_ok=True)
    ziel = os.path.join(ziel_dir, 'paket.tar.gz')
    h = hashlib.sha256()
    gelesen, gesamt = 0, info['paket'].get('groesse') or 0
    with _asset(quelle, info['paket']['id'], token) as a, open(ziel + '.tmp', 'wb') as f:
        while True:
            block = a.read(65536)
            if not block:
                break
            gelesen += len(block)
            if gelesen > 200 * 1024 * 1024:
                raise Fehler('Paket zu groß.')
            h.update(block)
            f.write(block)
            if fortschritt and gesamt:
                fortschritt(gelesen, gesamt)
    if h.hexdigest() != soll:
        os.remove(ziel + '.tmp')
        raise Fehler('Prüfsumme stimmt nicht – Download beschädigt oder verändert. Nichts installiert.')
    os.replace(ziel + '.tmp', ziel)
    return ziel, info['version']


# ------------------------------------------------------------------ NFS-Sicherung
def _var():
    return os.environ.get('PIAGER_VAR', '/var/lib/pi-ager')


def nfs_status_datei():
    return os.path.join(_var(), 'update', 'nfs_status.json')


def nfs_status(ok, text, **mehr):
    s = {'ok': ok, 'text': text, 'zeit': time.time(), **mehr}
    p = nfs_status_datei()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'w') as f:
        json.dump(s, f, ensure_ascii=False)
    os.chmod(p + '.tmp', 0o664)
    os.replace(p + '.tmp', p)
    print(f'[nfs] {text}', flush=True)


def nfs_status_lesen():
    try:
        with open(nfs_status_datei()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _rotieren(ordner, name, endung, anzahl):
    """behaelt die neuesten Staende; verschluesselte (.enc) und aeltere unverschluesselte zaehlen gemeinsam"""
    alle = sorted(f for f in os.listdir(ordner)
                  if f.startswith(name + '_') and (f.endswith(endung) or f.endswith(endung + '.enc')))
    for f in alle[:-anzahl]:
        os.remove(os.path.join(ordner, f))


def _verschluesselung_bereit(schluessel):
    if not schluessel:
        return False
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return False
    return True


def _ablegen(ziel, quelle, schluessel=None):
    """Datenstrom nach ziel (ueber .tmp), mit schluessel verschluesselt, Rechte 600: Die Sicherung enthaelt
    Zugangsdaten (Mail, Telegram, MQTT, Hotspot), eine NFS-Freigabe ist oft fuer das ganze Heimnetz lesbar."""
    tmp = ziel + '.tmp'
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as aus:
            if schluessel:
                from . import verschluesselung
                verschluesselung.verschluesseln(quelle, aus, schluessel)
            else:
                shutil.copyfileobj(quelle, aus, 1024 * 1024)
        os.chmod(tmp, 0o600)
        os.replace(tmp, ziel)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _sd_karte():
    """Geraet, auf dem / liegt (z. B. /dev/mmcblk0)"""
    quelle = subprocess.run(['findmnt', '-no', 'SOURCE', '/'], capture_output=True, text=True).stdout.strip()
    eltern = subprocess.run(['lsblk', '-no', 'PKNAME', quelle], capture_output=True, text=True).stdout.strip()
    return f'/dev/{eltern}' if eltern else None


def nfs_sichern(e, datensicherung, reifetabelle_laeuft=False, mount=MOUNT, schluessel=None):
    """e = Einstellungsgruppe 'sicherung'; datensicherung = Funktion, die ein tar.gz anlegt und den Pfad liefert;
    schluessel = verschluesselung.laden() (None: unverschluesselt, nur fuer den Eigentuemer lesbar)"""
    freigabe = (e.get('nfs_freigabe') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_.\[\]:-]+:/[^\s;&|`$]*', freigabe):
        raise Fehler('NFS-Freigabe bitte als server:/pfad angeben.')
    optionen = (e.get('nfs_optionen') or 'soft,nosuid,nodev').strip()
    if not re.fullmatch(r'[A-Za-z0-9_=,.-]+', optionen):
        raise Fehler('Ungültige Mount-Optionen.')
    name = re.sub(r'[^0-9A-Za-z._-]', '_', e.get('nfs_name') or 'PiAgerBackup')[:40]
    anzahl = max(1, int(e.get('nfs_anzahl') or 3))
    os.makedirs(mount, exist_ok=True)
    if os.path.ismount(mount):
        subprocess.run(['umount', mount], check=False)
    ergebnis = []
    # Zuerst NFS 4 (nur Port 2049, geht leichter durch eine Firewall), dann NFS 3 (braucht auch 111 und mountd).
    # Jeder Versuch hat eine eigene Zeitgrenze; eine Zeitueberschreitung beim ersten Versuch verhindert den
    # zweiten nicht mehr (am echten Pi 18.12.2026: Abbruch nach 60 s ohne zweiten Versuch).
    meldungen = []
    for version in ('nfsvers=4', 'nfsvers=3'):
        try:
            r = subprocess.run(['mount', '-t', 'nfs', '-o', f'{version},{optionen}', freigabe, mount],
                               capture_output=True, text=True, timeout=45)
        except subprocess.TimeoutExpired:
            meldungen.append(f'{version}: keine Antwort in 45 s (Firewall?)')
            continue
        if r.returncode == 0:
            break
        meldungen.append(f'{version}: {(r.stderr or r.stdout).strip()[:140]}')
    else:
        raise Fehler('NFS-Freigabe nicht einhängbar – ' + '; '.join(meldungen))
    try:
        ziel = os.path.join(mount, name)
        os.makedirs(ziel, exist_ok=True)
        stempel = time.strftime('%Y-%m-%d_%H%M%S')
        quelle = datensicherung()
        verschluesselt = _verschluesselung_bereit(schluessel)
        datei = f'{name}_{stempel}.tar.gz' + ('.enc' if verschluesselt else '')
        with open(quelle, 'rb') as q:
            _ablegen(os.path.join(ziel, datei), q, schluessel if verschluesselt else None)
        ergebnis.append(datei)
        if not verschluesselt:
            ergebnis.append('unverschlüsselt (nur für den Eigentümer lesbar) – zum Verschlüsseln einmal in der '
                            'Weboberfläche anmelden')
        _rotieren(ziel, name, '.tar.gz', anzahl)
        if e.get('nfs_abbild'):
            if reifetabelle_laeuft:
                ergebnis.append('kein Abbild: Reifetabelle läuft (wie im Original)')
            else:
                karte = _sd_karte()
                if not karte:
                    raise Fehler('SD-Karte nicht gefunden.')
                bild = os.path.join(ziel, f'{name}_{stempel}.img.gz' + ('.enc' if verschluesselt else ''))
                dd = subprocess.Popen(['dd', f'if={karte}', 'bs=4M', 'status=none'], stdout=subprocess.PIPE)
                gz = subprocess.Popen(['gzip', '-1'], stdin=dd.stdout, stdout=subprocess.PIPE)
                dd.stdout.close()
                try:
                    _ablegen(bild, gz.stdout, schluessel if verschluesselt else None)
                finally:
                    gz.stdout.close()
                if dd.wait() != 0 or gz.wait() != 0:
                    if os.path.exists(bild):
                        os.remove(bild)
                    raise Fehler('Abbild der SD-Karte fehlgeschlagen.')
                ergebnis.append(os.path.basename(bild))
                _rotieren(ziel, name, '.img.gz', anzahl)
    finally:
        subprocess.run(['sync'], check=False)
        subprocess.run(['umount', mount], check=False)
    return ergebnis


def nfs_faellig(e, jetzt=None, letzte=None):
    """zur eingestellten Uhrzeit (15-min-Raster des Timers), hoechstens einmal je Tag"""
    jetzt = jetzt or time.time()
    if not e.get('nfs_aktiv'):
        return False
    h, m = (int(x) for x in (e.get('nfs_uhrzeit') or '03:15').split(':'))
    lt = time.localtime(jetzt)
    heute_soll = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
    return jetzt >= heute_soll and (letzte is None or letzte < heute_soll)
