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

## Abtauen (neu in Etappe 2b)

Das Original taut nach Zeit ab: alle 6 h Kompressor aus und Heizung an, bis Soll + 4 K erreicht sind. Das bleibt
erhalten. Neu kommt dazu:

- **Erkennung nachlassender Kühlleistung.** Je Kühlvorgang wird gerechnet: Abkühlrate im Lauf + Erwärmungsrate in der
  Pause davor. Die Erwärmungsrate ist die Wärmelast von außen. Im Sommer bei 25 °C ist sie hoch und der Schrank
  erwärmt sich nach jedem Kühlen schnell. Weil beide Raten addiert werden, bleibt die Kennzahl bei Hitze gleich. Sie
  sinkt nur, wenn Eis den Verdampfer isoliert. Bezugswert sind die Vorgänge 2 bis 4 nach dem letzten Abtauen.
- **Dauerlauf.** Schafft der Kompressor das Band nicht mehr (Laufzeit über dem Dreifachen des Bezugs, mindestens
  45 min, und die Temperatur fällt in 20 min um weniger als 0,2 K), wird ebenfalls abgetaut.
- Vorgänge mit offener Tür, Abluft oder Heizung zählen nicht.
- Danach wird die Abtautemperatur gehalten (Standard 15 min), dann folgt eine Abtropfzeit von 3 min. `halten = 0`
  entspricht dem Original.

Das Schrankmodell (`sim/anlage.py`) bildet die Vereisung nach: Kondensat unter 0 °C friert an, Eis senkt die
Kühlleistung, Abtauen braucht Wärme aus Luft und Heizung.

## Ergebnisse Schrankmodell, 72 h, Modus 4, alt (4.1.3 mit Zeit-Abtauung) → neu

| Lage (außen / Soll) | Temperatur im Band | Feuchte im Band | Be↔Ent-Wechsel | Kompressor-Laufzeit | Kühlleistung min. | Abtauvorgänge |
|---|---|---|---|---|---|---|
| 25 °C / 3 °C 80 % (Sommer, Fleisch) | 1,5 % → 98,8 % | 29 % → 79 % | 1 → 0 | 65 h → 29 h | 26 % → 72 % | 12 → 1 |
| 20 °C / 3 °C 80 % | 54 % → 100 % | 44 % → 78 % | 65 → 2 | 60 h → 16 h | 55 % → 95 % | 12 → 0 |
| 12 °C / 3 °C 80 % | 60 % → 99,7 % | 63 % → 84 % | 373 → 2 | 44 h → 9 h | 78 % → 99 % | 12 → 0 |
| 20 °C / 12 °C 80 % | 59 % → 96 % | 58 % → 85 % | 843 → 12 | 24 h → 4 h | – | 0 → 0 |
| 12 °C / 12 °C 80 % | 82 % → 98 % | 47 % → 74 % | 1371 → 2 | 4,5 h → 0,3 h | – | 0 → 0 |
| 3 °C / 16 °C 85 % (Winter, heizen) | 31 % → 97 % | 46 % → 66 % | 1355 → 194 | – | – | – |
| 28 °C / 14 °C 75 % | 40 % → 93 % | 67 % → 82 % | 344 → 2 | 43 h → 6 h | 60 % → 98 % | 0 → 0 |

Hauptgründe für die kürzeren Laufzeiten im Modell:
- Die alte Regelung ließ beim Entfeuchten die Abluft auch während des Befeuchtens laufen und holte so warme Außenluft
  herein.
- Ihre kurze Kompressorpause von 60 s führte zu vielen kurzen Läufen.
- Bei 3 °C vereiste der Verdampfer schneller, als die Zeit-Abtauung (endet sofort bei Soll + 4 K) ihn freibekam.

Neu hält die Mindestpause von 300 s den Verdampfer in jeder Pause etwas frei. Die Zahlen stammen aus einem Modell und
sind keine Messung am echten Schrank.

## Weboberfläche (Etappe 3)

`piager/web` (Flask, ohne externe Bibliotheken im Browser, läuft offline):
- **Seiten:**
  - Übersicht
  - Handy (`/handy`, eigene Seite mit Reitern unten)
  - Diagramme
  - Reifetabellen mit Editor und Start ab Schritt
  - Einstellungen, aus dem Schema erzeugt
  - System: Export und Import von `/etc/pi-ager` als ZIP, Messung der maximalen Feuchte, Relaistest,
    Betriebsstunden, Gelerntes zurücksetzen, Passwort
- **Hilfe:** Jede Einstellung hat dieselbe aufklappbare Hilfe (`makros.html: hilfe()`), der Text kommt aus dem Schema.
- **Sicherheit:**
  - Eigene Anmeldung, Passwort-Hash in `/etc/pi-ager/web.json`. Die Ersteinrichtung ist nur aus dem Heimnetz möglich.
  - CSRF-Token bei jedem POST.
  - CSP ohne Inline-Skripte.
  - Sperre nach 8 Fehlversuchen.
  - Übersicht ohne Anmeldung lesbar ist abschaltbar (`system.oeffentlich_lesen`).
- **Betrieb:** `piager/system/pi-ager-web.service` (gunicorn, www-data).
- **Entwicklung:** `python3 -m piager.web.app --port 8090`.
