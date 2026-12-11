# -*- coding: utf-8 -*-
"""Lineare Interpolation in Kennlinien (Stuetzpunkte nach Solltemperatur), wie pi_ager_helper im Original."""


def wert(kennlinie, soll, spalte, x='soll'):
    if not kennlinie:
        return 0.0
    punkte = sorted(kennlinie, key=lambda z: z[x])
    if soll <= punkte[0][x]:
        return punkte[0][spalte]
    if soll >= punkte[-1][x]:
        return punkte[-1][spalte]
    for a, b in zip(punkte, punkte[1:]):
        if a[x] <= soll <= b[x]:
            d = (soll - a[x]) / (b[x] - a[x])
            return a[spalte] + d * (b[spalte] - a[spalte])
    return 0.0


def anwenden(pt, pf, soll_t):
    """Werte der Kennlinien fuer die aktuelle Solltemperatur in die Regler-Parameter uebernehmen"""
    pt = dict(pt, offset_kuehlen=wert(pt.get('kennlinie'), soll_t, 'kuehlen'),
              offset_heizen=wert(pt.get('kennlinie'), soll_t, 'heizen'))
    pf = dict(pf, befeuchter_verzoegerung=wert(pf.get('kennlinie_befeuchter'), soll_t, 'verzoegerung'),
              versatz_befeuchten=wert(pf.get('kennlinie_befeuchter'), soll_t, 'versatz'),
              entfeuchten_verzoegerung=wert(pf.get('kennlinie_entfeuchter'), soll_t, 'verzoegerung'),
              versatz_entfeuchten=wert(pf.get('kennlinie_entfeuchter'), soll_t, 'versatz'))
    return pt, pf
