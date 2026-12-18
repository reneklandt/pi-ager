# -*- coding: utf-8 -*-
"""Versionsgeschichte (CHANGELOG.md / CHANGELOG.en.md) und Release-Hinweise als sicheres HTML.

Nur das kleine Markdown, das die Dateien und die GitHub-Releases benutzen: Überschriften (#, ##, ###),
Listen (- oder *), Absätze, **fett** und `code`. Alles andere wird als Text ausgegeben (escaped)."""
import os
import re

from markupsafe import Markup, escape

PFAD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'CHANGELOG{}.md')


def _inline(text):
    t = str(escape(text))
    t = re.sub(r'`([^`]+)`', r'<code>\1</code>', t)
    t = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', t)
    return t


def html(text, ueberschrift_ab=2):
    """Markdown-Ausschnitt -> Markup. ueberschrift_ab: Ebene, die '##' im HTML bekommt"""
    aus, liste, absatz = [], False, []

    def absatz_ende():
        if absatz:
            aus.append('<p>' + _inline(' '.join(absatz)) + '</p>')
            absatz.clear()

    for zeile in (text or '').splitlines():
        z = zeile.rstrip()
        m = re.match(r'^(#{1,4})\s+(.*)$', z)
        punkt = re.match(r'^\s*[-*]\s+(.*)$', z)
        if (m or not punkt) and liste:
            aus.append('</ul>')
            liste = False
        if m:
            absatz_ende()
            ebene = min(6, len(m.group(1)) - 2 + ueberschrift_ab)
            anker = re.sub(r'[^0-9a-z]+', '-', m.group(2).lower()).strip('-')
            aus.append(f'<h{max(ebene, 2)} id="v-{anker}">{_inline(m.group(2))}</h{max(ebene, 2)}>')
        elif punkt:
            absatz_ende()
            if not liste:
                aus.append('<ul>')
                liste = True
            aus.append('<li>' + _inline(punkt.group(1)) + '</li>')
        elif not z.strip():
            absatz_ende()
        else:
            absatz.append(z.strip())
    if liste:
        aus.append('</ul>')
    absatz_ende()
    return Markup('\n'.join(aus))


def lesen(sprache='de'):
    """Inhalt der Versionsgeschichte ohne die Hauptüberschrift"""
    for pfad in ((PFAD.format('.en'),) if sprache == 'en' else ()) + (PFAD.format(''),):
        try:
            with open(pfad, encoding='utf-8') as f:
                text = f.read()
            return re.sub(r'^# .*\n', '', text, count=1)
        except OSError:
            continue
    return ''


def versionen(sprache='de'):
    """Versionsnummern in der Reihenfolge der Datei"""
    return re.findall(r'^## (\S+(?: \S+)?) \(', lesen(sprache), re.M)
