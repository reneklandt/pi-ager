# -*- coding: utf-8 -*-
"""Messwertverlauf (nur Messdaten - Einstellungen liegen in /etc/pi-ager)."""
import contextlib
import os
import shutil
import sqlite3
import threading
import time

from . import pfade

GERAETE = ('kuehlen', 'heizung', 'befeuchter', 'entfeuchter', 'abluft', 'umluft', 'licht', 'uv')
SPALTEN = ('zeit', 't', 'rh', 't_aussen', 'rh_aussen', 'soll_t', 'soll_rh', 'relais', 'waage1', 'waage2',
           'fleisch1', 'fleisch2', 'fleisch3', 'fleisch4')


def maske(relais):
    return sum(1 << i for i, g in enumerate(GERAETE) if relais.get(g))


class Verlauf:
    def __init__(self, pfad=None):
        self.pfad = pfad or pfade.datei(pfade.var(), 'verlauf.sqlite3')
        self._schreiber = None             # dauerhafte Verbindung nur fuer speichern() (Regeldienst)
        self._schreiber_sperre = threading.Lock()
        with self._db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS messwerte (
                zeit INTEGER PRIMARY KEY, t REAL, rh REAL, t_aussen REAL, rh_aussen REAL,
                soll_t REAL, soll_rh REAL, relais INTEGER, waage1 REAL, waage2 REAL,
                fleisch1 REAL, fleisch2 REAL, fleisch3 REAL, fleisch4 REAL)''')
        self._gruppe_schreiben()

    def _gruppe_schreiben(self):
        """Datenbank fuer die Gruppe (Weboberflaeche, System → Datenbank) schreibbar machen; nur der Eigentuemer darf"""
        for endung in ('', '-wal', '-shm'):
            try:
                st = os.stat(self.pfad + endung)
                if st.st_uid == os.geteuid() and not st.st_mode & 0o020:
                    os.chmod(self.pfad + endung, (st.st_mode & 0o777) | 0o060)
            except OSError:
                pass

    @contextlib.contextmanager
    def _db(self):
        db = sqlite3.connect(self.pfad, timeout=10)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')   # WAL: fsync nur beim Checkpoint, Daten bleiben konsistent
            with db:
                yield db
        finally:
            db.close()

    def _schreibverbindung(self):
        """Der Regeldienst schreibt alle paar Sekunden. Eine dauerhafte Verbindung haelt die WAL-Datei offen:
        so gibt es nicht bei jedem Schliessen einen Checkpoint mit fsync (spart Schreibzugriffe auf der SD-Karte)."""
        if self._schreiber is None:
            db = sqlite3.connect(self.pfad, timeout=10, check_same_thread=False)
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')
            self._schreiber = db
        return self._schreiber

    def schliessen(self):
        with self._schreiber_sperre:
            if self._schreiber is not None:
                self._schreiber.close()
                self._schreiber = None

    def speichern(self, zeit, werte, relais):
        with self._schreiber_sperre:
            neu = self._schreiber is None
            try:
                self._speichern(self._schreibverbindung(), zeit, werte, relais)
            except sqlite3.Error:
                if self._schreiber is not None:   # Verbindung verwerfen, naechster Aufruf oeffnet neu
                    self._schreiber.close()
                    self._schreiber = None
                raise
        if neu:
            self._gruppe_schreiben()             # -wal/-shm entstehen jetzt und bleiben: Weboberflaeche muss sie nutzen

    @staticmethod
    def _speichern(db, zeit, werte, relais):
        with db:
            db.execute('INSERT OR REPLACE INTO messwerte (zeit, t, rh, t_aussen, rh_aussen, soll_t, soll_rh, relais, '
                       'waage1, waage2, fleisch1, fleisch2, fleisch3, fleisch4) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (int(zeit), werte.get('t'), werte.get('rh'), werte.get('t_aussen'), werte.get('rh_aussen'),
                        werte.get('soll_t'), werte.get('soll_rh'), maske(relais), werte.get('waage1'), werte.get('waage2'),
                        werte.get('fleisch1'), werte.get('fleisch2'), werte.get('fleisch3'), werte.get('fleisch4')))

    def lesen(self, von, bis, punkte=600):
        """gleichmaessig ausgeduennt auf ca. 'punkte' Werte"""
        with self._db() as db:
            n = db.execute('SELECT count(*) FROM messwerte WHERE zeit BETWEEN ? AND ?', (von, bis)).fetchone()[0]
            schritt = max(1, n // max(1, punkte))
            zeilen = db.execute('SELECT * FROM (SELECT *, row_number() OVER (ORDER BY zeit) AS nr FROM messwerte '
                                'WHERE zeit BETWEEN ? AND ?) WHERE nr % ? = 0 ORDER BY zeit', (von, bis, schritt)).fetchall()
        return [dict(zip(SPALTEN, z[:len(SPALTEN)])) for z in zeilen]

    def schaltungen(self, von, bis, hoechstens=20000):
        """alle Schaltwechsel im Zeitraum, ungeduennt: [(zeit, relais), ...], erster Eintrag = Stand bei 'von'"""
        with self._db() as db:
            vorher = db.execute('SELECT zeit, relais FROM messwerte WHERE zeit < ? ORDER BY zeit DESC LIMIT 1',
                                (von,)).fetchone()
            zeilen = db.execute('SELECT zeit, relais FROM (SELECT zeit, relais, lag(relais) OVER (ORDER BY zeit) AS '
                                'vor FROM messwerte WHERE zeit BETWEEN ? AND ?) WHERE vor IS NULL OR vor != relais '
                                'ORDER BY zeit LIMIT ?', (von, bis, hoechstens)).fetchall()
        aus = [list(z) for z in zeilen]
        if vorher is not None and (not aus or aus[0][0] > von):
            aus.insert(0, [int(von), vorher[1]])
        return aus

    def schaltprotokoll(self, von=None, bis=None, hoechstens=2000):
        """Relaiswechsel mit den Messwerten zum Schaltzeitpunkt (wie logfile.txt des Originals).
        Ergebnis (eintraege, gekuerzt), aelteste zuerst; je Eintrag die Messwerte, 'relais' {geraet: bool}
        und 'geaendert' [geraete] (leer beim ersten Eintrag ohne Vorgaenger)."""
        von = int(von) if von is not None else 0
        bis = int(bis) if bis is not None else 2 ** 62
        with self._db() as db:
            vorher = db.execute('SELECT relais FROM messwerte WHERE zeit < ? ORDER BY zeit DESC LIMIT 1',
                                (von,)).fetchone()
            zeilen = db.execute('SELECT zeit, t, rh, t_aussen, rh_aussen, soll_t, soll_rh, relais, vor FROM '
                                '(SELECT *, lag(relais) OVER (ORDER BY zeit) AS vor FROM messwerte '
                                'WHERE zeit BETWEEN ? AND ?) WHERE vor IS NULL OR vor != relais '
                                'ORDER BY zeit DESC LIMIT ?', (von, bis, hoechstens + 1)).fetchall()
        gekuerzt = len(zeilen) > hoechstens
        aus = []
        for z in reversed(zeilen[:hoechstens]):
            maske_jetzt, vor = z[7] or 0, z[8]
            if vor is None and vorher is not None:
                vor = vorher[0] or 0
                if vor == maske_jetzt:
                    continue                      # erster Wert im Zeitraum, aber kein Wechsel
            e = dict(zip(('zeit', 't', 'rh', 't_aussen', 'rh_aussen', 'soll_t', 'soll_rh'), z[:7]))
            e['relais'] = {g: bool(maske_jetzt >> i & 1) for i, g in enumerate(GERAETE)}
            e['geaendert'] = [] if vor is None else [g for i, g in enumerate(GERAETE) if (maske_jetzt ^ vor) >> i & 1]
            aus.append(e)
        return aus, gekuerzt

    # ------------------------------------------------ System → Datenbank (Ansicht und Bearbeitung wie phpLiteAdmin)
    def info(self):
        with self._db() as db:
            n, a, b = db.execute('SELECT count(*), min(zeit), max(zeit) FROM messwerte').fetchone()
        return {'zeilen': n, 'aelteste': a, 'neueste': b, 'groesse': os.path.getsize(self.pfad)}

    def seite(self, von=None, bis=None, ab=0, anzahl=50):
        """Zeilen neueste zuerst: (zeilen als dicts, gesamt im Zeitraum)"""
        von = int(von) if von is not None else 0
        bis = int(bis) if bis is not None else 2 ** 62
        with self._db() as db:
            n = db.execute('SELECT count(*) FROM messwerte WHERE zeit BETWEEN ? AND ?', (von, bis)).fetchone()[0]
            z = db.execute(f'SELECT {", ".join(SPALTEN)} FROM messwerte WHERE zeit BETWEEN ? AND ? '
                           'ORDER BY zeit DESC LIMIT ? OFFSET ?', (von, bis, int(anzahl), int(ab))).fetchall()
        return [dict(zip(SPALTEN, x)) for x in z], n

    def zeile(self, zeit):
        with self._db() as db:
            z = db.execute(f'SELECT {", ".join(SPALTEN)} FROM messwerte WHERE zeit = ?', (int(zeit),)).fetchone()
        return dict(zip(SPALTEN, z)) if z else None

    def vorher_sichern(self):
        """vor der ersten Aenderung des Tages eine Kopie <datei>.vor-bearbeitung anlegen (wird taeglich ersetzt)"""
        ziel = self.pfad + '.vor-bearbeitung'
        try:
            if time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(ziel))) == time.strftime('%Y-%m-%d'):
                return ziel
        except OSError:
            pass
        quelle = sqlite3.connect(self.pfad, timeout=10)
        try:
            kopie = sqlite3.connect(ziel + '.tmp')
            with kopie:
                quelle.backup(kopie)
            kopie.close()
        finally:
            quelle.close()
        shutil.move(ziel + '.tmp', ziel)
        return ziel

    def zeile_aendern(self, zeit, werte):
        """werte: {spalte: zahl oder None} ohne 'zeit'"""
        felder = [k for k in werte if k in SPALTEN and k != 'zeit']
        if not felder:
            return 0
        self.vorher_sichern()
        with self._db() as db:
            return db.execute(f'UPDATE messwerte SET {", ".join(k + " = ?" for k in felder)} WHERE zeit = ?',
                              [werte[k] for k in felder] + [int(zeit)]).rowcount

    def zeilen_loeschen(self, von, bis):
        """alle Zeilen mit von <= zeit <= bis (einzelne Zeile: von == bis); Anzahl geloeschter Zeilen"""
        self.vorher_sichern()
        with self._db() as db:
            return db.execute('DELETE FROM messwerte WHERE zeit BETWEEN ? AND ?', (int(von), int(bis))).rowcount

    def letzte_zeit(self):
        with self._db() as db:
            z = db.execute('SELECT max(zeit) FROM messwerte').fetchone()[0]
        return z

    def aufraeumen(self, aelter_als):
        with self._db() as db:
            db.execute('DELETE FROM messwerte WHERE zeit < ?', (int(aelter_als),))
