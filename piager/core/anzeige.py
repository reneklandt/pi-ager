# -*- coding: utf-8 -*-
"""Gemeinsame Anzeige-Regeln fuer Weboberflaeche und Nextion-Display (neu, 18.12.2026)."""

AKTIV = {0: ('kuehlen',), 1: ('kuehlen', 'befeuchten'), 2: ('heizen', 'befeuchten'),
         3: ('kuehlen', 'heizen', 'befeuchten'), 4: ('kuehlen', 'heizen', 'befeuchten', 'entfeuchten')}
# Meldungen, die nur Hinweise sind (Web: gelbe Chips) - und die schwache Batterie des Aussensensors,
# die sonst bis zum Tausch dauernd blinken wuerde
HINWEISE = {'abtauen', 'tuer', 'reifetabelle_ende', 'netz', 'wartung', 'mi_akku', 'schalter'}


def abweichung(z):
    """{'t': bool, 'rh': bool}: Durchschnitt ausserhalb der Schaltpunkte geregelter Groessen.
    Nicht beim Abtauen, bei offener Tuer, waehrend der Kalibrierung oder ohne genug Daten."""
    erg = {'t': False, 'rh': False}
    m1 = z.get('mittel_1h') or {}
    a = z.get('abtauen') or {}
    sk = z.get('schrankkalibrierung') or {}
    if (not z.get('laeuft') or (m1.get('minuten') or 0) < 10 or z.get('tuer_offen')
            or (a.get('phase') not in (None, 'aus')) or (sk.get('aktiv') and not sk.get('pausiert'))):
        return erg
    aktiv = AKTIV.get(z.get('modus'), ())
    s = (z.get('temperatur') or {}).get('schwellen') or {}
    fi = z.get('feuchte') or {}
    fs = fi.get('schwellen') or {}
    if m1.get('t') is not None:
        # Verglichen wird mit den Schaltpunkten OHNE das Gelernte: Die Regelung verschiebt die Punkte gerade so,
        # dass der Schrank trotz Nachlauf im urspruenglichen Bereich um den Sollwert bleibt. Mit den verschobenen
        # Punkten wuerde ein Mittel genau auf dem Sollwert als Abweichung gelten (Fehler bis 1.5.3).
        gel = ((z.get('gelernt') or {}).get('temperatur') or {}).get((z.get('temperatur') or {}).get('stufe')) or {}
        g = []
        for richtung in ('kuehlen', 'heizen'):
            if richtung in aktiv and s.get(f'{richtung}_ein') is not None and s.get(f'{richtung}_aus') is not None:
                g += [s[f'{richtung}_ein'] - (gel.get(f'{richtung}_ein') or 0),
                      s[f'{richtung}_aus'] - (gel.get(f'{richtung}_aus') or 0)]
        erg['t'] = bool(g) and not (min(g) <= m1['t'] <= max(g))
    rh = m1.get('rh')
    if rh is not None:
        if 'befeuchten' in aktiv and fs.get('bef_ein') is not None and rh < fs['bef_ein']:
            erg['rh'] = True
        if (z.get('modus') == 4 and fi.get('entfeuchtung_vorhanden') is not False and fs.get('ent_ein') is not None
                and rh > fs['ent_ein']):
            erg['rh'] = True
    return erg


def stoerung(z):
    """True, wenn eine echte Stoerung aktiv ist (keine reinen Hinweise)"""
    return any(n not in HINWEISE for n in (z.get('aktive_meldungen') or []))
