# -*- coding: utf-8 -*-
"""Kompressor-Statistik aus dem Messwertverlauf (neu, 18.12.2026).

Laufzeitanteil, Zyklen und Dauer des letzten Laufs zeigen frueh Vereisung, eine undichte Tuer oder
einen zu kleinen Kompressor: Der Anteil steigt, die Laeufe werden laenger, die Pausen kuerzer.
"""
KUEHLEN_BIT = 1          # verlauf.GERAETE[0] == 'kuehlen'


def statistik(schaltungen, jetzt, fenster=86400):
    """schaltungen: [(zeit, relaismaske), ...] wie Verlauf.schaltungen (erster Eintrag = Stand bei Fensterbeginn)"""
    if not schaltungen:
        return None
    von = max(jetzt - fenster, schaltungen[0][0])
    if jetzt - von < 600:
        return None
    an_seit, laufzeit, zyklen = None, 0.0, 0
    laeufe, pausen, aus_seit = [], [], None
    vorher = None
    for zeit, maske in schaltungen:
        zeit = max(zeit, von)
        an = bool(maske & KUEHLEN_BIT)
        if an == vorher:
            continue
        if an:
            if vorher is not None:                         # Einschalten im Fenster = ein Zyklus
                zyklen += 1
                if aus_seit is not None:
                    pausen.append(zeit - aus_seit)
            an_seit = zeit
        elif an_seit is not None:
            laufzeit += zeit - an_seit
            if vorher is not None and an_seit > von:
                laeufe.append(zeit - an_seit)
            an_seit, aus_seit = None, zeit
        else:
            aus_seit = zeit
        vorher = an
    if an_seit is not None:
        laufzeit += jetzt - an_seit
    erg = {'stunden': round((jetzt - von) / 3600, 1), 'anteil': round(100 * laufzeit / (jetzt - von)),
           'zyklen': zyklen, 'laeuft_seit': round((jetzt - an_seit) / 60) if an_seit is not None else None,
           'letzter_lauf': round(laeufe[-1] / 60) if laeufe else None,
           'letzte_pause': round(pausen[-1] / 60) if pausen else None,
           'mittlerer_lauf': round(sum(laeufe) / len(laeufe) / 60) if laeufe else None}
    return erg
