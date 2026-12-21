# -*- coding: utf-8 -*-
"""
Anmeldung der Weboberflaeche. Passwort-Hash in /etc/pi-ager/web.json (wird mit den Einstellungen gesichert).
Gibt es noch kein Passwort, darf es einmalig aus dem Heimnetz (private Adresse) gesetzt werden.
"""
import hmac
import ipaddress
import json
import os
import secrets
import time

from werkzeug.security import check_password_hash, generate_password_hash

from ..settings import store

_FEHLVERSUCHE = {}       # ip -> [zeitpunkte]


def _pfad():
    return os.path.join(store.basis(), 'web.json')


def laden():
    try:
        with open(_pfad(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _speichern(daten):
    store._schreibe_json(_pfad(), daten, modus=0o660)


def schluessel():
    """geheimer Schluessel fuer Sitzungs-Cookies (einmalig erzeugt)"""
    d = laden()
    if not d.get('schluessel'):
        d['schluessel'] = secrets.token_hex(32)
        _speichern(d)
    return d['schluessel']


def eingerichtet():
    return bool(laden().get('passwort'))


def passwort_setzen(neu):
    if len(neu) < 8:
        raise ValueError('mindestens 8 Zeichen')
    d = laden()
    d['passwort'] = generate_password_hash(neu)
    d.setdefault('schluessel', secrets.token_hex(32))
    d['version'] = d.get('version', 0) + 1           # alte Sitzungen werden ungueltig
    _speichern(d)
    sicherungsschluessel(neu, erzwingen=True)


def sicherungsschluessel(passwort, erzwingen=False):
    """Schluessel fuer die verschluesselte NAS-Sicherung aus dem Passwort ableiten (siehe werkzeuge/verschluesselung).
    Ein Fehler hier darf die Anmeldung nie verhindern."""
    try:
        from ..werkzeuge import verschluesselung
        verschluesselung.merken(passwort, laden().get('version', 0), erzwingen=erzwingen)
    except Exception as e:                       # noqa: BLE001 - z. B. schreibgeschuetzt, kein scrypt
        import logging
        logging.getLogger(__name__).warning('Schlüssel für die Sicherung nicht abgeleitet: %s', e)


def pruefen(passwort, ip):
    jetzt = time.time()
    versuche = [t for t in _FEHLVERSUCHE.get(ip, []) if t > jetzt - 600]
    if len(versuche) >= 8:
        return False, 'Zu viele Fehlversuche – bitte 10 Minuten warten.'
    d = laden()
    if d.get('passwort') and check_password_hash(d['passwort'], passwort):
        _FEHLVERSUCHE.pop(ip, None)
        sicherungsschluessel(passwort)          # nur beim ersten Mal bzw. nach einer Passwortaenderung
        return True, ''
    _FEHLVERSUCHE[ip] = versuche + [jetzt]
    return False, 'Passwort falsch.'


def sitzungs_version():
    return laden().get('version', 0)


def heimnetz(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


def gleich(a, b):
    return hmac.compare_digest(str(a or ''), str(b or ''))
