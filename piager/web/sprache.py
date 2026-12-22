# -*- coding: utf-8 -*-
"""
Sprache der Oberflaeche (Deutsch, Englisch).

Die Oberflaeche ist auf Deutsch geschrieben. Fuer Englisch wird die fertige Seite uebersetzt: Textknoten und
sichtbare Attribute (title, placeholder, alt, aria-label, data-frage) werden im Woerterbuch i18n/en.json
nachgeschlagen - erst der genaue Text, dann Muster mit Platzhaltern (fuer Texte mit Zahlen oder Namen).
Was fehlt, bleibt deutsch; test_sprache.py findet solche Stellen.

Das JavaScript holt seine Texte ueber /sprache.js (Abschnitt "js" im Woerterbuch, mit {platzhaltern}).
"""
import functools
import html
import json
import os
import re

SPRACHEN = (('auto', 'wie im Browser eingestellt'), ('de', 'Deutsch'), ('en', 'English'))
PFAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'i18n')

_TAG = re.compile(r'(<[^>]*>)')
_ATTR = re.compile(r'''(\s(?:title|placeholder|alt|aria-label|data-frage|data-titel|data-bestaetigen2?)=")([^"]*)(")''')
_KOMMA = re.compile(r'(?<=\d),(?=\d)')
_ROH = ('script', 'style', 'textarea', 'pre')


@functools.lru_cache(maxsize=4)
def woerterbuch(sprache):
    """{'texte': {de: en}, 'muster': [(regex, ersatz)], 'js': {de: en}}"""
    if sprache == 'de':
        return {'texte': {}, 'muster': [], 'js': {}}
    try:
        with open(os.path.join(PFAD, sprache + '.json'), encoding='utf-8') as f:
            roh = json.load(f)
    except (OSError, ValueError):
        return {'texte': {}, 'muster': [], 'js': {}}
    texte = {_norm(k): v for k, v in roh.get('texte', {}).items()}
    muster = [(re.compile('^' + m + '$', re.S), e) for m, e in roh.get('muster', [])]
    return {'texte': texte, 'muster': muster, 'js': roh.get('js', {})}


def _norm(s):
    return ' '.join(s.split())


def text(s, sprache):
    """einen Text uebersetzen (ohne HTML); unbekannt -> unveraendert"""
    if sprache == 'de' or not s:
        return s
    kern = s.strip()
    if not kern or not any(c.isalpha() for c in kern):
        return s
    wb = woerterbuch(sprache)
    n = _norm(kern)
    neu = wb['texte'].get(n)
    if neu is None:
        for m, ersatz in wb['muster']:
            treffer = m.match(n)
            if treffer:
                # Platzhalter selbst wieder uebersetzen (z. B. Geraetenamen in einem Satz)
                teile = {k: (text(v, sprache) if v else v) for k, v in treffer.groupdict().items()}
                neu = ersatz.format(**teile)
                break
    if neu is None:
        return s
    vorn = s[:len(s) - len(s.lstrip())]
    hinten = s[len(s.rstrip()):]
    return vorn + neu + hinten


def zahl(s, sprache):
    """Dezimalkomma -> Punkt (nur Englisch)"""
    return _KOMMA.sub('.', s) if sprache == 'en' else s


def seite(inhalt, sprache):
    """fertiges HTML uebersetzen"""
    if sprache == 'de':
        return inhalt
    teile = _TAG.split(inhalt)
    roh = None
    for i, teil in enumerate(teile):
        if i % 2:                                       # Tag
            name = re.match(r'</?\s*([a-zA-Z0-9]+)', teil)
            name = name.group(1).lower() if name else ''
            if roh:
                if teil.startswith('</') and name == roh:
                    roh = None
                continue
            if name in _ROH and not teil.startswith('</') and not teil.endswith('/>'):
                roh = name
            if name == 'html':
                teil = teil.replace('lang="de"', f'lang="{sprache}"')
            teile[i] = _ATTR.sub(lambda m: m.group(1) + html.escape(
                zahl(text(html.unescape(m.group(2)), sprache), sprache), quote=True) + m.group(3), teil)
        elif not roh and teil.strip():
            klar = html.unescape(teil)
            teile[i] = html.escape(zahl(text(klar, sprache), sprache), quote=False)
    return ''.join(teile)


def js_texte(sprache):
    return woerterbuch(sprache)['js'] if sprache != 'de' else {}


def waehlen(cookie, einstellung, accept):
    """cookie (dieses Geraet) vor Einstellung; 'auto' nach dem Browser (accept: werkzeug accept_languages)"""
    erlaubt = [s for s, _ in SPRACHEN if s != 'auto']
    if cookie in erlaubt:
        return cookie
    if einstellung in erlaubt:
        return einstellung
    try:
        return accept.best_match(erlaubt, default='de') if accept is not None else 'de'
    except Exception:
        return 'de'
