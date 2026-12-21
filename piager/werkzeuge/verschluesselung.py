# -*- coding: utf-8 -*-
"""Verschluesselte Sicherung auf dem NAS (ab 4.1.3-mod 1.6.5).

Die Sicherung auf dem NAS wird mit dem Passwort der Weboberflaeche verschluesselt (AES-256-GCM). Der Pi kennt
das Passwort selbst nicht, nur dessen Pruefwert. Deshalb leitet die Weboberflaeche bei der Anmeldung und beim
Setzen des Passworts daraus einen Schluessel ab (scrypt) und legt ihn in /etc/pi-ager/sicherung.key ab
(nur fuer den Web-Dienst und root lesbar, nie Teil einer Sicherung). Die naechtliche Sicherung nimmt diesen
Schluessel. Zum Entschluesseln genuegt das Passwort: Salz und Verfahren stehen im Kopf der Datei.

Dateiformat <name>.tar.gz.enc:
    Zeile 1  PIAGER-SICHERUNG-1
    Zeile 2  JSON-Kopf (kdf, n, r, p, salz, iv, pruef, zeit)
    Rest     AES-256-GCM-Geheimtext, die letzten 16 Byte sind das GCM-Tag (Kopfzeilen als zusaetzliche Daten)

Entschluesseln auf einem anderen Rechner (Python 3 mit dem Paket cryptography):
    python3 -m piager.werkzeuge.verschluesselung entschluesseln Datei.tar.gz.enc [Ziel.tar.gz]
oder in der Weboberflaeche unter System → Update und Sicherung → Datensicherung.
"""
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import time

from ..settings import store

KENNUNG = b'PIAGER-SICHERUNG-1\n'
ENDUNG = '.enc'
DATEI = 'sicherung.key'
KDF = {'n': 2 ** 15, 'r': 8, 'p': 1}      # rund 32 MB Speicher, am Pi Zero 2 W unter einer Sekunde
BLOCK = 1024 * 1024
TAG = 16


class Fehler(Exception):
    pass


def pfad():
    return os.path.join(store.basis(), DATEI)


def ableiten(passwort, salz, n, r, p):
    return hashlib.scrypt(passwort.encode('utf-8'), salt=salz, n=n, r=r, p=p, maxmem=128 * r * n + 16 * 1024 * 1024,
                          dklen=32)


def _pruefwert(schluessel):
    return hmac.new(schluessel, b'piager-sicherung-pruefwert', hashlib.sha256).hexdigest()[:32]


# ------------------------------------------------------------------ Schluessel am Pi
def laden():
    """gemerkter Schluessel oder None"""
    try:
        with open(pfad(), encoding='utf-8') as f:
            d = json.load(f)
        d['schluessel_bytes'] = bytes.fromhex(d['schluessel'])
        d['salz_bytes'] = bytes.fromhex(d['salz'])
        return d
    except (OSError, ValueError, KeyError):
        return None


def merken(passwort, web_version, erzwingen=False):
    """aus dem Passwort einen Schluessel ableiten und ablegen (bei der Anmeldung nur, wenn noch keiner zur aktuellen
    Passwort-Version passt). Liefert True, wenn neu abgeleitet wurde."""
    alt = laden()
    if alt and not erzwingen and alt.get('web_version') == web_version:
        return False
    salz = secrets.token_bytes(16)
    schluessel = ableiten(passwort, salz, **KDF)
    store._schreibe_json(pfad(), {'salz': salz.hex(), 'schluessel': schluessel.hex(), 'web_version': web_version,
                                  'erstellt': round(time.time()), **KDF}, modus=0o600)
    return True


def schluessel_aus_passwort(passwort):
    """frischer Schluessel (neues Salz) aus einem eingegebenen Passwort, Format wie laden(); fuer Downloads"""
    salz = secrets.token_bytes(16)
    return {'salz': salz.hex(), 'salz_bytes': salz, 'schluessel_bytes': ableiten(passwort, salz, **KDF), **KDF}


def zustand():
    """fuer die Weboberflaeche: ist ein Schluessel da, seit wann"""
    d = laden()
    return {'aktiv': bool(d), 'erstellt': d.get('erstellt') if d else None}


# ------------------------------------------------------------------ Ver- und Entschluesseln
def _kopf(k, iv):
    kopf = {'kdf': 'scrypt', 'n': k['n'], 'r': k['r'], 'p': k['p'], 'salz': k['salz'], 'iv': iv.hex(),
            'pruef': _pruefwert(k['schluessel_bytes']), 'zeit': round(time.time())}
    return KENNUNG + json.dumps(kopf, separators=(',', ':')).encode() + b'\n'


def verschluesseln(quelle, ziel, k):
    """quelle: Dateiobjekt (binaer, lesend), ziel: Dateiobjekt (binaer, schreibend), k: Ergebnis von laden()"""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    iv = secrets.token_bytes(12)
    kopf = _kopf(k, iv)
    enc = Cipher(algorithms.AES(k['schluessel_bytes']), modes.GCM(iv)).encryptor()
    enc.authenticate_additional_data(kopf)
    ziel.write(kopf)
    while True:
        teil = quelle.read(BLOCK)
        if not teil:
            break
        ziel.write(enc.update(teil))
    ziel.write(enc.finalize())
    ziel.write(enc.tag)


def kopf_lesen(f):
    if f.readline() != KENNUNG:
        raise Fehler('Keine verschlüsselte Pi-Ager-Sicherung.')
    zeile = f.readline()
    try:
        kopf = json.loads(zeile)
    except ValueError:
        raise Fehler('Kopf der Sicherung beschädigt.')
    return kopf, KENNUNG + zeile


def entschluesseln(quelle, ziel, passwort):
    """quelle: Dateiobjekt mit seek (binaer), ziel: Dateiobjekt. Erst nach erfolgreicher Pruefung des GCM-Tags ist
    der Inhalt von ziel gueltig; bei Fehler wird Fehler ausgeloest."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    kopf, roh = kopf_lesen(quelle)
    try:
        schluessel = ableiten(passwort, bytes.fromhex(kopf['salz']), int(kopf['n']), int(kopf['r']), int(kopf['p']))
        iv = bytes.fromhex(kopf['iv'])
    except (KeyError, ValueError):
        raise Fehler('Kopf der Sicherung beschädigt.')
    if not hmac.compare_digest(_pruefwert(schluessel), kopf.get('pruef', '')):
        raise Fehler('Passwort falsch (oder die Sicherung stammt aus der Zeit vor einer Passwortänderung).')
    start = quelle.tell()
    quelle.seek(0, os.SEEK_END)
    ende = quelle.tell() - TAG
    if ende < start:
        raise Fehler('Sicherung unvollständig.')
    quelle.seek(ende)
    tag = quelle.read(TAG)
    quelle.seek(start)
    dec = Cipher(algorithms.AES(schluessel), modes.GCM(iv, tag)).decryptor()
    dec.authenticate_additional_data(roh)
    rest = ende - start
    while rest > 0:
        teil = quelle.read(min(BLOCK, rest))
        if not teil:
            raise Fehler('Sicherung unvollständig.')
        rest -= len(teil)
        ziel.write(dec.update(teil))
    try:
        ziel.write(dec.finalize())
    except InvalidTag:
        raise Fehler('Sicherung beschädigt oder verändert (Prüfsumme stimmt nicht).')


def datei_entschluesseln(quelle, ziel, passwort):
    tmp = ziel + '.tmp'
    try:
        with open(quelle, 'rb') as q, open(tmp, 'wb') as z:
            entschluesseln(q, z, passwort)
        os.replace(tmp, ziel)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def main(argv):
    if len(argv) < 2 or argv[0] != 'entschluesseln':
        print(__doc__)
        return 1
    quelle = argv[1]
    ziel = argv[2] if len(argv) > 2 else (quelle[:-len(ENDUNG)] if quelle.endswith(ENDUNG) else quelle + '.entschluesselt')
    if os.path.exists(ziel):
        print(f'{ziel} gibt es schon.', file=sys.stderr)
        return 1
    try:
        datei_entschluesseln(quelle, ziel, getpass.getpass('Passwort der Pi-Ager-Weboberfläche: '))
    except (Fehler, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    print('Entschlüsselt:', ziel)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
