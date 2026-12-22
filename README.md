# Pi-Ager 4.1.3-mod

**Steuerung für den Reifeschrank auf dem Raspberry Pi.** Aus einem Kühlschrank, ein paar Relais und Sensoren wird ein Reifeschrank für Fleisch und Wurst. Der Pi-Ager hält dort Temperatur und Luftfeuchte und arbeitet Reifeprogramme ab. Bedient wird er im Browser.

Aktuelle Version: **4.1.3-mod 1.8.10** (siehe [`piager/VERSION`](piager/VERSION)) · Handbuch und Demo: **[piager.kloudt.de](https://piager.kloudt.de)**

Was sich je Version geändert hat: [`piager/CHANGELOG.md`](piager/CHANGELOG.md) (englisch: [`CHANGELOG.en.md`](piager/CHANGELOG.en.md)), in der Software unter System → Update → Versionsgeschichte.

> **Stand:** getestet im Emulator, im Schrankmodell und seit 18.12.2026 am echten Pi-Ager (Raspberry Pi Zero 2 W, Raspberry Pi OS Lite 64 Bit): Sensoren, Relais, Regelung, Webcam, MQTT, Display-Verbindung und Update. Fleischfühler, Waagen und ein mehrtägiger Regelbetrieb stehen noch aus. Die Pakete stehen unter [Releases](../../releases).

## Das kann der Pi-Ager

- ✅ **Hält Temperatur und Feuchte:** Kühlen, Heizen, Befeuchten und Entfeuchten werden automatisch und aufeinander abgestimmt geregelt.
- ✅ **Reifeprogramme:** Reifetabellen laufen Schritt für Schritt ab und machen nach einem Stromausfall weiter.
- ✅ **Lernende Regelung:** Sie misst, wie der Schrank nachläuft, und verschiebt die Schaltpunkte. So bleibt die Temperatur ruhig im Band. Mindestpause und Mindestlaufzeit schonen den Kompressor.
- ✅ **Taut selbst ab:** Eis am Verdampfer erkennt der Pi-Ager an der nachlassenden Kühlleistung und taut nur dann ab, nicht stur nach Zeit.
- ✅ **Sicher bei Sensorausfall:** Ein Notbetrieb hält den Schrank kühl, Summer und Nachricht melden den Fehler.
- ✅ **Bedienung im Browser:** Die Oberfläche passt sich an PC, Tablet und Handy an, auf Deutsch und Englisch. Ein Nextion-Display am Schrank ist optional.
- ✅ **Meldet sich, wenn etwas ist:** über Telegram, E-Mail, Pushover oder Gotify. Für Home Assistant und ioBroker gibt es MQTT.
- ✅ **Alles im Blick:** Diagramme mit Schaltzuständen, Waagen mit Gewichtsverlust, Fleischfühler, Stromsensor am Kompressor und Webcam.
- ✅ **Einfach zu pflegen:** Installation als Paket, Online-Update mit automatischem Rückweg, Einstellungen als lesbare Dateien.

## Ausprobieren ohne Hardware

- **[Demo](https://piager.kloudt.de/demo/):** die Weboberfläche mit Beispieldaten, inklusive Simulation zum Ausprobieren eigener Sollwerte.
- **Emulator:** `emulator/` bildet GPIO, I²C und SPI nach. Die Regelung läuft dort gegen ein Schrankmodell.
- **Schrankmodell auf der Kommandozeile:** `python3 -m piager.sim.vergleich [stunden] [außen] [soll_t] [soll_rh] [modus]`

## Voraussetzungen

- Raspberry Pi mit **Raspberry Pi OS Lite 64 Bit** (Bookworm oder Trixie)
- Pi-Ager-Platine oder dieselbe Belegung. Pins, Relais und Sensorbus bleiben wie beim Original-Pi-Ager, an der Verdrahtung muss nichts geändert werden.
- Klimasensor innen, optional außen: SHT3x/SHT85/SHT4x, AHT10/20/30, DHT11/DHT22, SHT75 oder Xiaomi MiThermometer (BLE)

> Arbeiten an der 230-V-Seite (Relais, Kompressor, Heizung) gehören in die Hände einer Elektrofachkraft.

## Installation

1. Raspberry Pi OS Lite (64 Bit) mit dem Raspberry Pi Imager schreiben. Benutzer, WLAN und SSH gleich im Imager einstellen.
2. `pi-ager-<version>.tar.gz` und `SHA256SUMS` aus den [Releases](../../releases) auf den Pi kopieren.
3. Auf dem Pi:
   ```bash
   sha256sum -c SHA256SUMS          # muss „OK“ melden
   tar xzf pi-ager-<version>.tar.gz
   cd pi-ager-<version>
   sudo ./install.sh
   ```
4. Nach dem Neustart `http://<pi>/` im Browser öffnen und ein Passwort festlegen.

Was `install.sh` macht:
- installiert die Pakete
- richtet die Boot-Konfiguration ein (Sensorbus, SPI, Display) und sichert vorher die alten Dateien
- startet die Dienste
- übernimmt Einstellungen und Reifetabellen aus einer vorhandenen Pi-Ager-4.x-Datenbank, die alte Datenbank wird dabei nur gelesen
- startet bei einer Neuinstallation die automatische Schrank-Kalibrierung

Alle Optionen, Hardware-Belegung und Fehlersuche stehen in [`piager/paket/INSTALLATION.md`](piager/paket/INSTALLATION.md).

## Update und Rückweg

- **Online-Update:** Unter System → „Update und Datensicherung“ auf „Nach Updates suchen“ tippen. Der Pi prüft das Paket gegen `SHA256SUMS`, sichert die Daten und testet die neue Version. Startet sie nicht sauber, geht er automatisch zur vorigen Version zurück.
- **Ohne Internet:** Das Paket herunterladen und unter „Update von Hand“ hochladen.
- **Von Hand zurück:** `sudo piager-update zurueck`
- **Deinstallieren:** `sudo /opt/piager/aktuell/deinstallieren.sh` entfernt die Dienste und löscht keine Daten.

## Wo was liegt

| Pfad | Inhalt |
|---|---|
| `/etc/pi-ager/settings.json` | alle Einstellungen, lesbar und gegen das Schema geprüft |
| `/etc/pi-ager/reifetabellen/` | eine Reifetabelle je Datei |
| `/var/lib/pi-ager/` | Messwerte, Gelerntes, Sicherungen |
| `/opt/piager/aktuell` | die laufende Version (frühere bleiben für den Rückweg) |

Dienste: `piager-regelung`, `piager-web`, `piager-mi`, `piager-nextion`, `piager-update.path`

## Für Entwickler

| Verzeichnis | Inhalt |
|---|---|
| [`piager/control/`](piager/control) | Regelung ohne Hardware (Temperatur, Feuchte, Abtauen) |
| [`piager/core/`](piager/core) | Regeldienst: Hardware, Sensoren, Reifetabellen, Befehle |
| [`piager/web/`](piager/web) | Weboberfläche (Flask, läuft offline, Deutsch/Englisch) |
| [`piager/settings/`](piager/settings) | Einstellungsschema mit Standardwerten, Grenzen und Hilfetexten |
| [`piager/sim/`](piager/sim) | Schrankmodell mit Vereisung |
| [`piager/paket/`](piager/paket) | Installer, Update, Deinstallation |
| [`emulator/`](emulator), [`demo/`](demo) | Emulator und Demo |

```bash
python3 -m unittest discover -s piager/tests -t .     # Tests
python3 -m piager.werkzeuge.paket_bauen                # Paket bauen
```

Technische Details zur Regelung: [`piager/LIESMICH.md`](piager/LIESMICH.md) · Funktionsabgleich mit dem Original: [`piager/FUNKTIONEN.md`](piager/FUNKTIONEN.md)

## Lizenz

[![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

GPL v3.0, siehe [LICENSE](LICENSE). Wie beim Original gilt: **Die Software darf nicht gewerblich genutzt werden, z. B. in Fertig-Kühlschränken zum Verkauf.**

Neufassung 4.1.3-mod: René Klandt ([reneklandt](https://github.com/reneklandt))

---

## Original

Der Pi-Ager 4.1.3-mod ist eine Neufassung von Regelung, Weboberfläche und Installation. Sie beruht auf dem **Pi-Ager 4.1.3** des Pi-Ager-Teams: **[Tronje-the-Falconer/Pi-Ager](https://github.com/Tronje-the-Falconer/Pi-Ager)**. Hardware, Platine, Pinbelegung und die Funktionen des Originals wurden übernommen.

Ersteller des Originals: [Tronje the Falconer](https://github.com/Tronje-the-Falconer), [Flatmike](https://github.com/Flatmike), [GSV-Ha-Ma](https://github.com/GSV-Ha-Ma), [GSV-DerBurgermeister](https://github.com/GSV-DerBurgermeister), [phylax2020](https://github.com/phylax2020), [Marfinho](https://github.com/Marfinho), [GSV-Steinbacher](https://github.com/GSV-Steinbacher), [Tommy_J](https://www.grillsportverein.de/forum/members/tommy_j.54659/) (Idee und erste Fassung im [Forum des Grillsportvereins](https://www.grillsportverein.de/forum/threads/reifeschranksteuerung-per-raspberry-pi-tutorial.231649/)). Vielen Dank für die Vorarbeit!
