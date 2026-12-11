# Pi-Ager neu (Branch `neu`)

Neuentwicklung des Pi-Agers in Python. Sie ersetzt PHP und das alte `opt/pi-ager` schrittweise.
Der alte Stand liegt unverändert auf `main`.

## Aufbau

| Verzeichnis | Inhalt |
|---|---|
| `settings/` | Einstellungsschema (Standardwerte, Grenzen, Texte, Hilfe), Dateispeicher, Übernahme aus der alten DB |
| `control/` | Regelung ohne Hardware: Temperatur (`temperatur.py`), Feuchte (`feuchte.py`) |
| `sim/` | Schrankmodell mit Nachlauf und Vergleich alte gegen neue Regelung |
| `core/` | Regeldienst: Hardware, Sensoren, Reifetabellen, Zustand, Befehle (Etappe 2) |
| `web/` | Weboberfläche mit Handy-Seite (Etappe 3) |
| `tests/` | `python3 -m unittest discover -s piager/tests -t .` |

## Einstellungen auf dem Dateisystem

- `/etc/pi-ager/settings.json` enthält alle Einstellungen, gruppiert und lesbar.
- `/etc/pi-ager/reifetabellen/<Name>.json` enthält eine Reifetabelle je Datei, Dauer in Stunden, Luftzeiten in Minuten.
- **Update:** Ein Update fasst `/etc/pi-ager` nicht an. Fehlende neue Einstellungen bekommen ihren Standardwert, unbekannte bleiben erhalten.
- **Schreiben:** Jeder Schreibvorgang ist atomar und wird gegen das Schema geprüft.
- **Übernahme aus Pi-Ager 4.x:** `python3 -m piager.settings.migrate_sqlite /var/www/config/pi-ager.sqlite3 [--trocken]`. Die alte Datenbank wird dabei nur gelesen.
- Die Datenbank enthält nur noch Messwerte (Verlauf), keine Einstellungen.

## Regelung – was anders ist

Die alte Automatik wird mit `python3 -m piager.sim.vergleich [h] [außen] [soll_t] [soll_rh] [modus]` gegen die neue verglichen.

1. **Kühlen und Heizen schaukeln sich nicht mehr auf.**
   - Vorher heizte die Heizung bis an die Einschaltschwelle der Kühlung, die Kühlung danach bis unter die der Heizung.
   - Jetzt regelt die Hauptrichtung im Band ± primäre Hysterese/2. Die Gegenrichtung greift erst bei der sekundären Hysterese ein und schaltet schon am Rand des Hauptbands ab.
   - Danach gilt eine Wechselsperre.
2. **Hauptrichtung aus der Außentemperatur**, mit 1 K Abstand. Ohne Außensensor ergibt sie sich aus dem Temperaturverlauf in den Pausen.
3. **Lernende Schaltpunkte:**
   - Der Nachlauf nach jedem Schalten wird gemessen, also wie weit Verdampfer oder Heizung noch nachwirken.
   - Alle 30 min werden die Schaltpunkte um höchstens 0,1 K verschoben, sodass die Temperatur das Band ganz nutzt, ohne es zu verlassen.
   - Gelernt wird je Außentemperaturstufe (5 K).
4. **Kompressorschutz:** Mindestpause und Mindestlaufzeit.
5. **Feuchte:**
   - Befeuchten und Entfeuchten haben getrennte Bänder mit Totzone und Wechselsperre. Der Nachlauf beider wird gelernt.
   - Während der Kompressor läuft, entfeuchtet er selbst, Abluft und Entfeuchter warten.
   - Bei großem Temperaturunterschied zur Außenluft läuft die Abluft nur in Stößen.
   - Obergrenze ist die maximal erreichbare Feuchte.

Ergebnis im Modell (48 bzw. 72 h, ausgewertet ohne die ersten 6 h):

| Außen / Soll | Kompressorstarts/h | Temperatur im Band | Wechsel Be-/Entfeuchten | Feuchte im Band |
|---|---|---|---|---|
| 20 °C / 12 °C 80 % | 2,31 → 0,62 | 50 % → 91 % | 454 → 0 | 61 % → 87 % |
| 12 °C / 12 °C 80 % | 0,71 → 0,07 | 80 % → 98 % | 879 → 8 | 47 % → 82 % |
| 8 °C / 12 °C 80 % | – | 94 % → 98 % | 1008 → 32 | 42 % → 80 % |
| 3 °C / 16 °C 85 % | – | 31 % → 98 % | 1355 → 177 | 46 % → 65 % |
| 28 °C / 14 °C 75 % | 1,81 → 0,93 | 42 % → 88 % | 142 → 0 | 65 % → 82 % |

Das Modell ist eine Näherung. Die Lernfunktion passt die Schaltpunkte am echten Schrank an.

## Regeldienst (Etappe 2)

`python3 -m piager.core.dienst` (systemd: `piager/system/pi-ager.service`, läuft als root wegen GPIO).

| Datei | Inhalt |
|---|---|
| `/etc/pi-ager/settings.json` | Einstellungen (nur die Kalibrierung schreibt `feuchte.saettigung`) |
| `/var/lib/pi-ager/betrieb.json` | Regelung an/aus – übersteht Neustarts |
| `/var/lib/pi-ager/gelernt.json` | gelernte Schaltpunkt-Verschiebungen (alle 10 min und beim Beenden) |
| `/var/lib/pi-ager/reifetabelle.json` | laufende Reifetabelle (Name, Start, Versatz) |
| `/var/lib/pi-ager/verlauf.sqlite3` | Messwerte, Aufbewahrung `grenzen.verlauf_tage` |
| `/run/pi-ager/zustand.json` | aktueller Zustand für die Weboberfläche |
| `/run/pi-ager/befehle/*.json` | Befehle der Weboberfläche (start, stop, reifetabelle_start/stop, kalibrierung_start/abbruch, relaistest, licht, uv, summer_aus, gelerntes_vergessen) |

Sicherheit: Fällt der Schranksensor aus, gehen Kühlen, Heizen, Be- und Entfeuchten aus (Summer). UV ist bei offener Tür
immer aus. Relaistest nur bei gestoppter Regelung, höchstens 60 s. Abtauen nach Dauerlauf (`temperatur.abtauen_nach`).
Ein Fehler im Zyklus schaltet alle Relais ab, der Dienst läuft weiter.

Test mit Simulation: `PIAGER_HARDWARE=sim PIAGER_TEMPO=60 PIAGER_ETC=/tmp/x/etc PIAGER_VAR=/tmp/x/var PIAGER_RUN=/tmp/x/run python3 -m piager.core.dienst`
