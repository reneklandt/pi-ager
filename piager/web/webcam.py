# -*- coding: utf-8 -*-
"""Webcam (Original webcam.php mit fswebcam): Bild nur beim Aufruf, hoechstens alle 5 s neu."""
import html
import os
import shutil
import subprocess
import threading
import time

from flask import Response, send_file

_lock = threading.Lock()
PLATZHALTER = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><rect width="640" height="360" fill="#333"/>'
               '<text x="320" y="170" fill="#ddd" font-family="sans-serif" font-size="26" text-anchor="middle">{}</text>'
               '<text x="320" y="210" fill="#aaa" font-family="sans-serif" font-size="18" text-anchor="middle">{}</text></svg>')


def _platzhalter(z1, z2=''):
    try:                                    # Sprache der Oberflaeche (Englisch: Texte uebersetzen)
        from flask import g
        from . import sprache
        sp = g.get('sprache', 'de')
        z1, z2 = sprache.text(z1, sp), sprache.text(z2, sp)
    except Exception:
        pass
    return Response(PLATZHALTER.format(html.escape(z1), html.escape(z2)), mimetype='image/svg+xml', headers={'Cache-Control': 'no-store'})


def bild(einst, ziel):
    if os.environ.get('PIAGER_HARDWARE') == 'sim':
        return _platzhalter('Simulation', 'hier erscheint das Bild der Webcam')
    if not shutil.which('fswebcam'):
        return _platzhalter('fswebcam fehlt', 'sudo apt install fswebcam')
    with _lock:
        try:
            frisch = time.time() - os.path.getmtime(ziel) < 5
        except OSError:
            frisch = False
        if not frisch:
            geraet = einst.get('webcam_geraet') or '/dev/video0'
            if not geraet.startswith('/dev/video') or not geraet[10:].isdigit():
                return _platzhalter('Gerät ungültig', geraet[:40])
            r = subprocess.run(['fswebcam', '-q', '-d', geraet, '-r', einst.get('webcam_aufloesung') or '1280x720',
                                '--jpeg', '85', '-S', '5', '--no-banner', ziel + '.tmp.jpg'],
                               capture_output=True, text=True, timeout=30)
            if r.returncode != 0 or not os.path.exists(ziel + '.tmp.jpg'):
                return _platzhalter('Keine Kamera', (r.stderr or '').strip()[:60])
            os.replace(ziel + '.tmp.jpg', ziel)
    antwort = send_file(ziel, mimetype='image/jpeg', max_age=0)
    antwort.headers['Cache-Control'] = 'no-store'
    return antwort
