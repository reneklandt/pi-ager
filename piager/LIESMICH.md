# Pi-Ager MOD (Branch `neu`)

Neufassung „MOD“ von René Klandt, Version siehe `VERSION`. Installation, Update und Rückweg: `paket/INSTALLATION.md`.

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
2. **Hauptrichtung aus der Außentemperatur**, mit 1 °C Abstand. Ohne Außensensor ergibt sie sich aus dem Temperaturverlauf in den Pausen.
3. **Lernende Schaltpunkte:**
   - Der Nachlauf nach jedem Schalten wird gemessen, also wie weit Verdampfer oder Heizung noch nachwirken.
   - Alle 30 min werden die Schaltpunkte um höchstens 0,1 °C verschoben, sodass die Temperatur das Band ganz nutzt, ohne es zu verlassen.
   - Gelernt wird je Außentemperaturstufe (5 °C).
4. **Kompressorschutz:** Mindestpause und Mindestlaufzeit.
5. **Feuchte:**
   - Befeuchten und Entfeuchten haben getrennte Bänder wie im Original und eine Wechselsperre. Überlappen sie, hat das Band Vorrang, das näher am Sollwert liegt (bei Gleichstand der Befeuchter wie im Original). Der Nachlauf beider wird gelernt.
   - Der Befeuchter läuft nie während des Kühlens (wie im Original), zusätzlich hart verriegelt vor den Relais.
   - Während der Kompressor läuft, entfeuchtet er selbst, Abluft und Entfeuchter warten.
   - Bei großem Temperaturunterschied zur Außenluft läuft die Abluft nur in Stößen.
   - Obergrenze ist die maximal erreichbare Feuchte.

Ergebnisse im Modell: siehe Abschnitt „Ergebnisse Schrankmodell“ weiter unten.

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

Das Original taut nach Zeit ab: alle 6 h Kompressor aus und Heizung an, bis Soll + 4 °C erreicht sind. Das bleibt
erhalten. Neu kommt dazu:

- **Erkennung nachlassender Kühlleistung.** Je Kühlvorgang wird gerechnet: Abkühlrate im Lauf + Erwärmungsrate in der
  Pause davor. Die Erwärmungsrate ist die Wärmelast von außen. Im Sommer bei 25 °C ist sie hoch und der Schrank
  erwärmt sich nach jedem Kühlen schnell. Weil beide Raten addiert werden, bleibt die Kennzahl bei Hitze gleich. Sie
  sinkt nur, wenn Eis den Verdampfer isoliert. Bezugswert sind die Vorgänge 3 bis 8 nach dem letzten Abtauen.
- **Dauerlauf.** Schafft der Kompressor das Band nicht mehr (Laufzeit über dem Dreifachen des Bezugs, mindestens
  45 min, und die Temperatur fällt in 20 min um weniger als 0,2 °C), wird ebenfalls abgetaut.
- Vorgänge mit offener Tür, Abluft oder Heizung zählen nicht.
- Danach wird die Abtautemperatur gehalten (Standard 15 min), dann folgt eine Abtropfzeit von 3 min. `halten = 0`
  entspricht dem Original.

Das Schrankmodell (`sim/anlage.py`) bildet die Vereisung nach: Kondensat unter 0 °C friert an, Eis senkt die
Kühlleistung, Abtauen braucht Wärme aus Luft und Heizung.

## Ergebnisse Schrankmodell, 72 h, Modus 4, alt (4.1.3 mit Zeit-Abtauung) → neu

| Lage (außen / Soll) | Temperatur im Band | Feuchte im Band | Be↔Ent-Wechsel | Kompressor-Laufzeit | Kühlleistung min. | Abtauvorgänge |
|---|---|---|---|---|---|---|
| 25 °C / 3 °C 80 % (Sommer, Fleisch) | 87,3 % → 98,8 % | 33,9 % → 78,7 % | 651 → 0 | 25,0 h → 29,0 h | 96 % → 72 % | 12 → 1 |
| 20 °C / 3 °C 80 % | 83,4 % → 100 % | 31,6 % → 77,6 % | 743 → 2 | 19,7 h → 16,4 h | 97 % → 95 % | 12 → 0 |
| 12 °C / 3 °C 80 % | 75,9 % → 99,7 % | 33,0 % → 84,4 % | 809 → 2 | 15,6 h → 8,8 h | 97 % → 99 % | 12 → 0 |
| 20 °C / 12 °C 80 % | 71,2 % → 96,4 % | 47,9 % → 85,0 % | 1173 → 12 | 6,5 h → 3,7 h | 98 % → 98 % | 0 → 0 |
| 12 °C / 12 °C 80 % | 82,2 % → 98,0 % | 47,2 % → 74,0 % | 1371 → 2 | 4,5 h → 0,3 h | 98 % → 99 % | 0 → 0 |
| 3 °C / 16 °C 85 % (Winter, heizen) | 31,4 % → 97,4 % | 45,7 % → 65,5 % | 1355 → 194 | – | – | – |
| 28 °C / 14 °C 75 % | 75,7 % → 92,7 % | 43,3 % → 82,0 % | 1063 → 2 | 5,2 h → 5,8 h | 98 % → 98 % | 0 → 0 |

Die alte Regelung ist mit ihrer Taupunkt-Prüfung (`dewpoint_check`) und der Zeit-Abtauung alle 6 h nachgebildet.

Was die Zahlen zeigen:
- **Feuchte:** Die alte Regelung schaltet Befeuchter und Entfeuchter/Abluft hunderte Male gegeneinander, weil beide
  Schwellen dicht beieinander liegen. Neu gibt es getrennte Bänder mit Totzone und Wechselsperre.
- **Temperatur:** Die Zeit-Abtauung hebt die Temperatur alle 6 h auf Soll + 4 °C, also 12 Ausreißer in 72 h. Neu wird
  nur abgetaut, wenn die Kühlleistung wirklich nachlässt. Bei 25 °C außen war das einmal nötig.
- **Ehrlicher Preis:** Die Tabelle ist mit der Schwelle 30 % gerechnet. Dabei läuft der Verdampfer zwischen zwei
  Abtauvorgängen mit etwas Eis (Kühlleistung bis 72 %), der Kompressor im Sommer 29 h statt 25 h.
- **Standard jetzt 20 %:** Ohne Eis schwankt die Kennzahl um höchstens 10 % (Profil „gut“, 28 °C außen / 7 °C Soll,
  96 h; bei 3 °C Soll höchstens 6 %, im Profil „einfach“ 1–2 %). Der Bezug sind dafür die Kühlvorgänge 3–8 nach dem
  Abtauen, weil die ersten noch warm und während des Lernens laufen. 20 % lässt also mindestens 10 % Abstand. Bei
  25 °C / 3 °C (Profil „einfach“) taut die Regelung damit zweimal in 72 h ab, der Kompressor läuft 29 h. Das Eis
  fällt dabei kurz vor dem Abtauen bis auf 73 % Kühlleistung. Einstellbar unter Einstellungen → Abtauen (10–70 %).
  Ab Soll 8 °C (`abtauen.grenze`) wird wie im Original gar nicht abgetaut.
- **Abtauen nach Zeit** ist optional und zunächst aus, auch nach der Übernahme aus der alten Datenbank.

### Schrankprofile im Modell

`PIAGER_SIM_SCHRANK` wählt das Schrankmodell (Simulation, Tests, Emulator):

| Profil | Wärmeeintrag | Kälteleistung | bei 25 °C außen / 3 °C Soll |
|---|---|---|---|
| `einfach` (Standard, Tabelle oben) | 0,004 /min | 0,020 /min | Kompressor ca. 40 % der Zeit, vereist deutlich |
| `gut` (Emulator) | 0,0022 /min | 0,028 /min | ca. 0,9 Starts/h, ca. 11 % Laufzeit, in den Pausen taut das Eis fast ganz ab, kein Abtauen nötig |

Wie stark ein echter Schrank vereist, hängt an der Dämmung, an der Feuchte und daran, wie lange die Pausen sind.
Mit Messwerten vom echten Gerät (Laufzeit und Pause des Kompressors im Sommer) lässt sich das Profil anpassen.

Die Zahlen stammen aus einem Modell und sind keine Messung am echten Schrank.

## Weboberfläche (Etappe 3)

`piager/web` (Flask, ohne externe Bibliotheken im Browser, läuft offline):
- **Seiten:**
  - Übersicht: Sensorwerte innen und außen (Temperatur, Feuchte, absolute Feuchte) und die Regeltabelle wie im
    Original mit Ist, Soll, Ein, Aus und Hysterese je Gerät (aktuell gültige, gelernte Schaltpunkte)
  - Handy (`/handy`, eigene Seite mit Reitern unten)
  - Diagramme: Linien über die Legende ausblendbar (merkt sich der Browser), Fadenkreuz und Tooltip mit genauen
    Werten, Schaltzustände je Gerät als eigene Spur wie im Original. Schaltwechsel speichert der Regeldienst sofort,
    `/api/verlauf` liefert sie ungedünnt (`schaltungen`), die Schaltzeiten sind also auch über einen Monat genau.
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
