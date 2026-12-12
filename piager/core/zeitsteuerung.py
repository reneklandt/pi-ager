# -*- coding: utf-8 -*-
"""Zeitsteuerung fuer Umluft, Abluft, Licht und UV."""
import datetime


def zyklus(jetzt, start, ein_min, aus_min):
    """Laufzeit ein_min, Pause aus_min im Wechsel ab start. ein=0: aus; aus=0: dauernd ein."""
    if ein_min <= 0:
        return False
    if aus_min <= 0:
        return True
    periode = (ein_min + aus_min) * 60.0
    return ((jetzt - start) % periode) < ein_min * 60.0


def ab_uhrzeit(jetzt, startzeit, ein_min):
    """taeglich ab startzeit ('hh:mm', Ortszeit) fuer ein_min Minuten"""
    if ein_min <= 0:
        return False
    t = datetime.datetime.fromtimestamp(jetzt)
    h, m = (int(x) for x in startzeit.split(':'))
    beginn = t.replace(hour=h, minute=m, second=0, microsecond=0)
    if beginn > t:
        beginn -= datetime.timedelta(days=1)
    return (t - beginn).total_seconds() < ein_min * 60.0


def licht(jetzt, start, modus, ein, aus, startzeit):
    if modus == 'an':
        return True
    if modus == 'zyklus':
        return zyklus(jetzt, start, ein, aus)
    if modus == 'uhrzeit':
        return ab_uhrzeit(jetzt, startzeit, ein)
    return False
