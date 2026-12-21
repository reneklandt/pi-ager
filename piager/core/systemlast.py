# -*- coding: utf-8 -*-
"""Systemlast des Raspberry Pi: CPU, Arbeitsspeicher und Last im Verlauf sowie die Prozesse mit der meisten Last.

Liest nur /proc (keine Zusatzpakete). Die Weboberflaeche misst alle 30 Sekunden und haelt 24 Stunden im
Speicher (rund 2900 Punkte). Damit der Verlauf einen Neustart der Weboberflaeche (z. B. beim Update) uebersteht,
wird er alle 5 Minuten nach /run/pi-ager/systemlast.json geschrieben; nach einem Neustart des Pi beginnt er neu.
"""
import collections
import json
import os
import pwd
import threading
import time

from . import pfade

TAKT = 30                 # s zwischen zwei Messungen
DAUER = 24 * 3600         # s Verlauf
SICHERN_ALLE = 10         # Messungen (= 5 min)
DATEI = 'systemlast.json'


def _lesen(pfad):
    with open(pfad) as f:
        return f.read()


def cpu_zeiten(proc='/proc'):
    """(beschaeftigt, gesamt) in Jiffies ueber alle Kerne aus der ersten Zeile von /proc/stat"""
    w = [int(x) for x in _lesen(os.path.join(proc, 'stat')).split('\n', 1)[0].split()[1:]]
    leer = w[3] + (w[4] if len(w) > 4 else 0)            # idle + iowait
    gesamt = sum(w[:8])                                   # guest ist in user schon enthalten
    return gesamt - leer, gesamt


def kerne(proc='/proc'):
    n = sum(1 for z in _lesen(os.path.join(proc, 'stat')).splitlines() if z.startswith('cpu') and z[3:4].isdigit())
    return max(1, n)


def speicher(proc='/proc'):
    """Arbeitsspeicher in kB: gesamt, belegt (ohne Puffer/Cache, wie „verfuegbar“ in free) und Auslagerung"""
    m = {}
    for z in _lesen(os.path.join(proc, 'meminfo')).splitlines():
        teil = z.split()
        if len(teil) >= 2:
            m[teil[0].rstrip(':')] = int(teil[1])
    gesamt = m.get('MemTotal', 0)
    frei = m.get('MemAvailable', m.get('MemFree', 0) + m.get('Buffers', 0) + m.get('Cached', 0))
    return {'gesamt': gesamt, 'belegt': max(0, gesamt - frei),
            'swap_gesamt': m.get('SwapTotal', 0), 'swap_belegt': max(0, m.get('SwapTotal', 0) - m.get('SwapFree', 0))}


def lastmittel(proc='/proc'):
    return [float(x) for x in _lesen(os.path.join(proc, 'loadavg')).split()[:3]]


def _dienst(proc, pid):
    """systemd-Dienst des Prozesses aus /proc/<pid>/cgroup (z. B. piager-web), sonst ''"""
    try:
        for z in _lesen(os.path.join(proc, pid, 'cgroup')).splitlines():
            pfad = z.rsplit(':', 1)[-1]
            for teil in reversed(pfad.split('/')):
                if teil.endswith(('.service', '.scope')):
                    return teil.rsplit('.', 1)[0]
    except OSError:
        pass
    return ''


_NUTZER = {}


def _nutzer(uid):
    if uid not in _NUTZER:
        try:
            _NUTZER[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _NUTZER[uid] = str(uid)
    return _NUTZER[uid]


def _befehl(proc, pid, name):
    """kurze Beschreibung: bei Python das Modul oder Skript, sonst das Programm"""
    try:
        teile = [t for t in _lesen(os.path.join(proc, pid, 'cmdline')).split('\x00') if t]
    except OSError:
        return name
    if not teile:
        return ''                                         # Kernel-Thread
    prog = os.path.basename(teile[0].split(' ')[0])      # manche Programme schreiben alles in ein Argument
    if prog.startswith('python') and len(teile) > 1:
        if '-m' in teile and teile.index('-m') + 1 < len(teile):
            return teile[teile.index('-m') + 1]
        skript = next((t for t in teile[1:] if not t.startswith('-')), '')
        return (os.path.basename(skript) or prog)[:40]
    return prog[:40]


def prozesse(proc='/proc'):
    """{pid: {name, befehl, dienst, nutzer, jiffies, rss}} aller Prozesse (rss in kB)"""
    seite = os.sysconf('SC_PAGE_SIZE') // 1024 if hasattr(os, 'sysconf') else 4
    aus = {}
    for pid in os.listdir(proc):
        if not pid.isdigit():
            continue
        try:
            st = _lesen(os.path.join(proc, pid, 'stat'))
            name = st[st.index('(') + 1:st.rindex(')')]
            f = st[st.rindex(')') + 2:].split()
            jiffies = int(f[11]) + int(f[12])            # utime + stime
            rss = int(_lesen(os.path.join(proc, pid, 'statm')).split()[1]) * seite
            uid = os.stat(os.path.join(proc, pid)).st_uid
        except (OSError, ValueError, IndexError):
            continue                                      # Prozess inzwischen beendet
        aus[pid] = {'name': name, 'jiffies': jiffies, 'rss': rss, 'uid': uid}
    return aus


class Sammler:
    def __init__(self, proc='/proc', uhr=time.time, datei=None):
        self.proc, self.uhr, self.datei = proc, uhr, datei
        self.verlauf = collections.deque(maxlen=DAUER // TAKT + 10)
        self.sperre = threading.Lock()
        self.tick = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100
        self.kerne = kerne(proc)
        self._cpu = None              # (beschaeftigt, gesamt) der letzten Messung
        self._proz = None             # (zeit, prozesse) fuer die Prozessliste
        self._n = 0
        self.laden()

    # ---------------------------------------------------------------- Verlauf
    def messen(self):
        jetzt = self.uhr()
        b, g = cpu_zeiten(self.proc)
        cpu = None
        if self._cpu and g > self._cpu[1]:
            cpu = round(100 * (b - self._cpu[0]) / (g - self._cpu[1]), 1)
        self._cpu = (b, g)
        sp = speicher(self.proc)
        last = lastmittel(self.proc)
        punkt = {'zeit': round(jetzt), 'cpu': cpu,
                 'ram': round(100 * sp['belegt'] / sp['gesamt'], 1) if sp['gesamt'] else None,
                 'last': round(100 * last[0] / self.kerne, 1)}
        with self.sperre:
            if cpu is not None:                       # die erste Messung liefert noch keine CPU-Last
                self.verlauf.append(punkt)
            grenze = jetzt - DAUER
            while self.verlauf and self.verlauf[0]['zeit'] < grenze:
                self.verlauf.popleft()
        self._n += 1
        if self._n % SICHERN_ALLE == 0:
            self.sichern()
        return punkt

    def daten(self, stunden=24):
        jetzt = self.uhr()
        von = jetzt - stunden * 3600
        with self.sperre:
            punkte = [p for p in self.verlauf if p['zeit'] >= von]
        sp = speicher(self.proc)
        last = lastmittel(self.proc)
        return {'von': von, 'bis': jetzt, 'takt': TAKT, 'kerne': self.kerne, 'daten': punkte,
                'aktuell': {'cpu': punkte[-1]['cpu'] if punkte else None,
                            'ram_belegt': sp['belegt'], 'ram_gesamt': sp['gesamt'],
                            'swap_belegt': sp['swap_belegt'], 'swap_gesamt': sp['swap_gesamt'],
                            'last': last}}

    # ---------------------------------------------------------------- Prozesse
    def top(self, anzahl=10, warten=time.sleep):
        """Prozesse mit der meisten CPU-Last seit der letzten Abfrage (mind. 1 s), dazu ihr Arbeitsspeicher"""
        alt = self._proz
        if alt is None or self.uhr() - alt[0] < 1:
            if alt is None:
                alt = (self.uhr(), prozesse(self.proc))
            warten(1)
        neu = (self.uhr(), prozesse(self.proc))
        self._proz = neu
        dauer = max(0.5, neu[0] - alt[0])
        ram_gesamt = speicher(self.proc)['gesamt'] or 1
        liste = []
        for pid, p in neu[1].items():
            vorher = alt[1].get(pid)
            delta = p['jiffies'] - vorher['jiffies'] if vorher and vorher['name'] == p['name'] else 0
            liste.append({'pid': int(pid), 'name': p['name'],
                          'cpu': round(100 * max(0, delta) / self.tick / dauer / self.kerne, 1),
                          'ram': p['rss'], 'ram_anteil': round(100 * p['rss'] / ram_gesamt, 1), 'uid': p['uid']})
        liste.sort(key=lambda x: (x['cpu'], x['ram']), reverse=True)
        oben = liste[:anzahl]
        for x in oben:                                # Details nur fuer die angezeigten Prozesse
            pid = str(x['pid'])
            x['befehl'] = _befehl(self.proc, pid, x['name'])
            x['dienst'] = _dienst(self.proc, pid)
            x['nutzer'] = _nutzer(x.pop('uid'))
        return {'dauer': round(dauer, 1), 'anzahl': len(liste), 'prozesse': oben}

    # ---------------------------------------------------------------- Datei
    def _pfad(self):
        return self.datei or os.path.join(pfade.run(), DATEI)

    def sichern(self):
        with self.sperre:
            punkte = list(self.verlauf)
        try:
            pfad = self._pfad()
            tmp = pfad + '.neu'
            with open(tmp, 'w') as f:
                json.dump(punkte, f, separators=(',', ':'))
            os.replace(tmp, pfad)
        except OSError:
            pass                      # nur ein Zwischenspeicher; ohne ihn beginnt der Verlauf nach einem Neustart neu

    def laden(self):
        try:
            punkte = json.loads(_lesen(self._pfad()))
        except (OSError, ValueError):
            return
        grenze = self.uhr() - DAUER
        with self.sperre:
            self.verlauf.extend(p for p in punkte if isinstance(p, dict) and p.get('zeit', 0) >= grenze)


_SAMMLER = None
_START = threading.Lock()


def sammler():
    """gemeinsamer Sammler der Weboberflaeche; startet beim ersten Aufruf den Messfaden"""
    global _SAMMLER
    with _START:
        if _SAMMLER is None:
            try:
                s = Sammler()
            except (OSError, ValueError):
                return None           # kein /proc (z. B. anderes Betriebssystem)
            _SAMMLER = s

            def schleife():
                while True:
                    try:
                        s.messen()
                    except (OSError, ValueError, ZeroDivisionError):
                        pass
                    time.sleep(TAKT)
            threading.Thread(target=schleife, name='systemlast', daemon=True).start()
        return _SAMMLER
