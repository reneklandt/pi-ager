# -*- coding: utf-8 -*-
"""Messwertverlauf (nur Messdaten - Einstellungen liegen in /etc/pi-ager)."""
import contextlib
import sqlite3

from . import pfade

GERAETE = ('kuehlen', 'heizung', 'befeuchter', 'entfeuchter', 'abluft', 'umluft', 'licht', 'uv')


class Verlauf:
    def __init__(self, pfad=None):
        self.pfad = pfad or pfade.datei(pfade.var(), 'verlauf.sqlite3')
        with self._db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS messwerte (
                zeit INTEGER PRIMARY KEY, t REAL, rh REAL, t_aussen REAL, rh_aussen REAL,
                soll_t REAL, soll_rh REAL, relais INTEGER, waage1 REAL, waage2 REAL,
                fleisch1 REAL, fleisch2 REAL, fleisch3 REAL, fleisch4 REAL)''')

    @contextlib.contextmanager
    def _db(self):
        db = sqlite3.connect(self.pfad, timeout=10)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            with db:
                yield db
        finally:
            db.close()

    def speichern(self, zeit, werte, relais):
        maske = sum(1 << i for i, g in enumerate(GERAETE) if relais.get(g))
        with self._db() as db:
            db.execute('INSERT OR REPLACE INTO messwerte (zeit, t, rh, t_aussen, rh_aussen, soll_t, soll_rh, relais, '
                       'waage1, waage2, fleisch1, fleisch2, fleisch3, fleisch4) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (int(zeit), werte.get('t'), werte.get('rh'), werte.get('t_aussen'), werte.get('rh_aussen'),
                        werte.get('soll_t'), werte.get('soll_rh'), maske, werte.get('waage1'), werte.get('waage2'),
                        werte.get('fleisch1'), werte.get('fleisch2'), werte.get('fleisch3'), werte.get('fleisch4')))

    def lesen(self, von, bis, punkte=600):
        """gleichmaessig ausgeduennt auf ca. 'punkte' Werte"""
        with self._db() as db:
            n = db.execute('SELECT count(*) FROM messwerte WHERE zeit BETWEEN ? AND ?', (von, bis)).fetchone()[0]
            schritt = max(1, n // max(1, punkte))
            zeilen = db.execute('SELECT * FROM (SELECT *, row_number() OVER (ORDER BY zeit) AS nr FROM messwerte '
                                'WHERE zeit BETWEEN ? AND ?) WHERE nr % ? = 0 ORDER BY zeit', (von, bis, schritt)).fetchall()
        spalten = ('zeit', 't', 'rh', 't_aussen', 'rh_aussen', 'soll_t', 'soll_rh', 'relais', 'waage1', 'waage2',
                   'fleisch1', 'fleisch2', 'fleisch3', 'fleisch4')
        return [dict(zip(spalten, z[:len(spalten)])) for z in zeilen]

    def aufraeumen(self, aelter_als):
        with self._db() as db:
            db.execute('DELETE FROM messwerte WHERE zeit < ?', (int(aelter_als),))
