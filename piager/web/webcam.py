# -*- coding: utf-8 -*-
"""
Webcam (Original webcam.php mit fswebcam): Bild nur beim Aufruf, hoechstens alle 5 s neu.
Seit 1.4 (Wunsch 18.12.2026) bleibt das letzte Bild dauerhaft stehen: /webcam.jpg zeigt das gespeicherte Bild,
neu aufgenommen wird nur mit ?neu=1 (Knopf „Neues Bild“) oder wenn es noch keines gibt. Schlaegt eine neue
Aufnahme fehl, bleibt das alte Bild; der Grund steht im Kopf X-Webcam-Fehler.

Neu gegenueber dem Original:
  usb    USB-Kamera mit fswebcam (wie im Original)
  picam  Kamera am Kamera-Anschluss des Pi (rpicam-still bzw. libcamera-still)
  url    Netzwerkkamera mit Standbild-Adresse (HTTP/HTTPS, z. B. ESP32-CAM /capture)
  rtsp   Netzwerkkamera mit Videostrom (ein Einzelbild per ffmpeg)
Mit „Webcam: Licht beim Bild“ geht das Licht vor jedem Bild kurz an, egal in welchem Lichtmodus.
"""
import glob
import html
import logging
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from flask import Response, send_file

from piager.core.benachrichtigung import kennung

log = logging.getLogger('piager.webcam')
_lock = threading.Lock()
PLATZHALTER = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><rect width="640" height="360" fill="#333"/>'
               '<text x="320" y="170" fill="#ddd" font-family="sans-serif" font-size="26" text-anchor="middle">{}</text>'
               '<text x="320" y="210" fill="#aaa" font-family="sans-serif" font-size="18" text-anchor="middle">{}</text></svg>')
LICHT_SEKUNDEN = 15          # so lange bleibt das Licht fuer ein Bild an
MAX_BILD = 8 * 1024 * 1024   # Standbild aus dem Netz hoechstens 8 MB


def _platzhalter(z1, z2=''):
    try:                                    # Sprache der Oberflaeche (Englisch: Texte uebersetzen)
        from flask import g
        from . import sprache
        sp = g.get('sprache', 'de')
        z1, z2 = sprache.text(z1, sp), sprache.text(z2, sp)
    except Exception:
        pass
    return Response(PLATZHALTER.format(html.escape(z1), html.escape(z2)), mimetype='image/svg+xml',
                    headers={'Cache-Control': 'no-store', 'X-Webcam-Fehler': urllib.parse.quote(f'{z1}: {z2}' if z2 else z1)})


def ohne_zugangsdaten(adresse):
    """rtsp://benutzer:pw@host/… -> rtsp://host/… (fuer Meldungen und Protokoll)"""
    try:
        t = urllib.parse.urlsplit(adresse)
        if t.username or t.password:
            return urllib.parse.urlunsplit((t.scheme, t.hostname + (f':{t.port}' if t.port else ''), t.path, '', ''))
    except ValueError:
        return '…'
    return adresse.split('?')[0]


def licht_fuer_bild(licht_einst, anbindung, zustand_lesen, befehl_senden, warten=time.sleep, uhr=time.monotonic):
    """Licht-Automatik: vor dem Bild Licht kurz einschalten und warten, bis das Relais angezogen hat"""
    # Der Haken „Webcam: Licht beim Bild“ wirkt in jedem Lichtmodus (bis 1.4 nur in „Automatik“ - am echten
    # Schrank 18.12.2026: Lichtmodus „aus“ aus dem Original, Bild im dunklen Schrank schwarz).
    if not anbindung.get('webcam_licht', True):
        return False
    if ((zustand_lesen() or {}).get('relais') or {}).get('licht'):
        befehl_senden('licht', an=True, sekunden=LICHT_SEKUNDEN, webcam=True)          # verlaengern
        return True
    befehl_senden('licht', an=True, sekunden=LICHT_SEKUNDEN, webcam=True)
    ende = uhr() + 12                        # Regeldienst arbeitet Befehle im Messtakt ab
    while uhr() < ende:
        warten(0.5)
        if ((zustand_lesen() or {}).get('relais') or {}).get('licht'):
            warten(1.5)                      # Leuchte und Belichtung der Kamera einschwingen lassen
            return True
    return False


def _usb(einst, ziel):
    if not shutil.which('fswebcam'):
        return 'fswebcam fehlt', 'sudo apt install fswebcam'
    geraet = einst.get('webcam_geraet') or '/dev/video0'
    if not geraet.startswith('/dev/video') or not geraet[10:].isdigit():
        return 'Gerät ungültig', geraet[:40]
    r = subprocess.run(['fswebcam', '-q', '-d', geraet, '-r', einst.get('webcam_aufloesung') or '1280x720',
                        '--jpeg', '85', '-S', '5', '--no-banner', ziel],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not os.path.exists(ziel):
        return 'Keine Kamera', (r.stderr or '').strip()[:60]
    return None


def _picam(einst, ziel):
    prog = shutil.which('rpicam-still') or shutil.which('libcamera-still')
    if not prog:
        return 'rpicam-still fehlt', 'sudo apt install rpicam-apps'
    nr = str(einst.get('webcam_geraet') or '0')
    nr = nr if nr.isdigit() else '0'
    b, h = (einst.get('webcam_aufloesung') or '1280x720').split('x')
    r = subprocess.run([prog, '-n', '--camera', nr, '--width', b, '--height', h, '-t', '1500', '-q', '85',
                        '-o', ziel], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not os.path.exists(ziel):
        return 'Keine Kamera', (r.stderr or '').strip().splitlines()[-1][:60] if r.stderr.strip() else ''
    return None


def _url(einst, ziel):
    adresse = (einst.get('webcam_adresse') or '').strip()
    if not adresse.startswith(('http://', 'https://')):
        return 'Adresse fehlt', 'http://… oder https://…'
    t = urllib.parse.urlsplit(adresse)
    anfrage = urllib.request.Request(urllib.parse.urlunsplit((t.scheme, t.hostname + (f':{t.port}' if t.port else ''),
                                                               t.path, t.query, '')),
                                     headers={'User-Agent': kennung()})
    if t.username:
        import base64
        anfrage.add_header('Authorization', 'Basic ' + base64.b64encode(
            f'{urllib.parse.unquote(t.username)}:{urllib.parse.unquote(t.password or "")}'.encode()).decode())
    try:
        with urllib.request.urlopen(anfrage, timeout=15) as a:
            daten = a.read(MAX_BILD + 1)
    except Exception as e:
        return 'Kamera antwortet nicht', f'{ohne_zugangsdaten(adresse)[:40]}: {type(e).__name__}'
    if len(daten) > MAX_BILD or not daten.startswith(b'\xff\xd8'):
        return 'Kein JPEG-Bild', ohne_zugangsdaten(adresse)[:60]
    with open(ziel, 'wb') as f:
        f.write(daten)
    return None


def _rtsp(einst, ziel):
    adresse = (einst.get('webcam_adresse') or '').strip()
    if not adresse.startswith(('rtsp://', 'rtsps://')):
        return 'Adresse fehlt', 'rtsp://…'
    if not shutil.which('ffmpeg'):
        return 'ffmpeg fehlt', 'sudo apt install ffmpeg'
    r = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-rtsp_transport', 'tcp', '-i', adresse,
                        '-frames:v', '1', '-q:v', '3', '-y', ziel], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not os.path.exists(ziel):
        return 'Kein Bild vom Videostrom', ohne_zugangsdaten(adresse)[:60]
    return None


ARTEN = {'usb': _usb, 'picam': _picam, 'url': _url, 'rtsp': _rtsp}


def _senden(ziel, fehler=None):
    antwort = send_file(ziel, mimetype='image/jpeg', max_age=0)
    antwort.headers['Cache-Control'] = 'no-store'
    if fehler:
        antwort.headers['X-Webcam-Fehler'] = urllib.parse.quote(': '.join(x for x in fehler if x))
    return antwort


def bild_zeit(ziel):
    """Aufnahmezeit des gespeicherten Bildes (Unix-Zeit) oder None"""
    try:
        return os.path.getmtime(ziel)
    except OSError:
        return None


def neues_bild(einst, ziel, licht=None):
    """nimmt ein Bild auf und legt es nach ziel (hoechstens alle 5 s); Rueckgabe: None oder (Fehler, Einzelheit)"""
    art = einst.get('webcam_art') or 'usb'
    if art not in ARTEN:
        return 'Art unbekannt', art[:40]
    with _lock:
        alt = bild_zeit(ziel)
        if alt and time.time() - alt < 5:
            return None
        if licht:
            try:
                licht()
            except Exception:
                pass                     # ohne Licht trotzdem ein Bild
        tmp = ziel + '.tmp.jpg'
        if os.path.exists(tmp):
            os.remove(tmp)
        try:
            fehler = ARTEN[art](einst, tmp)
        except subprocess.TimeoutExpired:
            fehler = ('Kamera antwortet nicht', 'Zeitüberschreitung')
        if not fehler:
            os.replace(tmp, ziel)
        return fehler


def auftrag_ausfuehren(ziel):
    """Aufnahmewunsch aus dem Regeldienst (MQTT, /run/pi-ager/webcam_neu) erledigen; True, wenn einer da war"""
    from ..core import austausch, pfade
    from ..settings import store
    pfad = os.path.join(pfade.run(), 'webcam_neu')
    try:
        alter = time.time() - os.path.getmtime(pfad)
        os.remove(pfad)
    except OSError:
        return False
    e = store.laden()
    an = e['anbindung']
    if alter > 60 or not an.get('webcam_aktiv'):
        return False
    fehler = neues_bild(an, ziel, lambda: licht_fuer_bild(e['licht'], an, austausch.zustand_lesen, austausch.befehl_senden))
    if fehler:
        log.warning('Webcam-Bild über MQTT: %s', ': '.join(x for x in fehler if x))
    return True


def auftraege_starten(ziel):
    """Faden der Weboberflaeche: Aufnahmewuensche jede Sekunde abholen"""
    def lauf():
        while True:
            try:
                auftrag_ausfuehren(ziel)
            except Exception:
                log.exception('Webcam-Auftrag')
            time.sleep(1)
    threading.Thread(target=lauf, name='webcam', daemon=True).start()


def bild(einst, ziel, licht=None, neu=False, aufnehmen=True):
    """einst: Einstellungen „anbindung“; licht: Funktion ohne Argumente, die bei Bedarf das Licht einschaltet;
    neu: neues Bild aufnehmen (sonst das zuletzt gespeicherte zeigen);
    aufnehmen: False = nur das gespeicherte Bild zeigen, nie aufnehmen (nicht angemeldet)"""
    if os.environ.get('PIAGER_HARDWARE') == 'sim':
        return _platzhalter('Simulation', 'hier erscheint das Bild der Webcam')
    art = einst.get('webcam_art') or 'usb'
    if art not in ARTEN:
        return _platzhalter('Art unbekannt', art[:40])
    alt = bild_zeit(ziel)
    if alt and not neu:
        return _senden(ziel)              # letztes Bild bleibt stehen
    if not aufnehmen:
        return _senden(ziel) if alt else _platzhalter('Noch kein Bild', 'Aufnehmen nach dem Anmelden')
    fehler = neues_bild(einst, ziel, licht)
    if fehler:
        return _senden(ziel, fehler) if alt else _platzhalter(*fehler)   # altes Bild weiter zeigen, Grund im Kopf
    return _senden(ziel)


def kameras_suchen(ausfuehren=subprocess.run):
    """angeschlossene Kameras: USB (/dev/video* mit Namen) und Pi-Kameras (rpicam-hello --list-cameras)"""
    gefunden = []
    for pfad in sorted(glob.glob('/sys/class/video4linux/video*'), key=lambda p: int(p.rsplit('video', 1)[1] or 0)):
        nr = pfad.rsplit('video', 1)[1]
        try:
            name = open(os.path.join(pfad, 'name')).read().strip()
            index = open(os.path.join(pfad, 'index')).read().strip()
        except OSError:
            continue
        # Pi-interne Geraete (Codec, ISP, unicam) sind keine Webcams; je USB-Kamera nur der erste Knoten
        if index != '0' or any(x in name.lower() for x in ('bcm2835', 'unicam', 'rpivid', 'pispbe', 'rp1-cfe')):
            continue
        gefunden.append({'art': 'usb', 'geraet': f'/dev/video{nr}', 'name': name})
    prog = shutil.which('rpicam-hello') or shutil.which('libcamera-hello')
    if prog:
        try:
            r = ausfuehren([prog, '--list-cameras', '-n'], capture_output=True, text=True, timeout=20)
            for zeile in (r.stdout or '').splitlines():
                zeile = zeile.strip()
                if zeile[:1].isdigit() and ':' in zeile:
                    nr, rest = zeile.split(':', 1)
                    gefunden.append({'art': 'picam', 'geraet': nr.strip(), 'name': rest.strip().split('[')[0].strip()})
        except (OSError, subprocess.TimeoutExpired):
            pass
    return gefunden
