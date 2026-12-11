# -*- coding: utf-8 -*-
"""Verzeichnisse des Regeldienstes (per Umgebung aenderbar fuer Tests und Emulator)."""
import os


def var():
    """dauerhafte Laufzeitdaten: Gelerntes, Reifetabellen-Fortschritt, Messwertverlauf"""
    return os.environ.get('PIAGER_VAR', '/var/lib/pi-ager')


def run():
    """fluechtig: aktueller Zustand und Befehle der Weboberflaeche"""
    return os.environ.get('PIAGER_RUN', '/run/pi-ager')


def datei(basis, name):
    os.makedirs(basis, exist_ok=True)
    return os.path.join(basis, name)
