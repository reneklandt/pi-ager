# Pi-Ager MOD (Neufassung) – Installation, Update, Rückweg

Neufassung „MOD“ von René Klandt auf Basis von Pi-Ager 4.1.3 (Pi-Ager-Team, GPL v3).

> **Versionsstand**
> - Dieses Paket ist eine inoffizielle Neufassung von Regelung und Weboberfläche des Pi-Agers. Grundlage ist Pi-Ager 4.1.3, GPL.
> - Getestet wurde es im Emulator und im Schrankmodell, aber noch nicht über eine ganze Reifung an echter Hardware. Die ersten Tage bitte beobachten.
> - **Noch nicht enthalten (Etappe 4):** Waagen, Fleischfühler, Kompressor-Stromsensor, Nextion-Display, Messenger (E-Mail, Pushover, Telegram), MQTT, NFS-Sicherung und Webcam. Wer davon etwas braucht, bleibt vorerst beim Original. Der Rückweg ist jederzeit möglich, siehe unten.

## Was das Paket ändert

| | Original | Neufassung |
|---|---|---|
| Programm | `/opt/pi-ager` (bleibt unangetastet) | `/opt/piager/releases/<version>`, aktiv ist `/opt/piager/aktuell` |
| Einstellungen | `/var/www/config/pi-ager.sqlite3` (bleibt unangetastet) | `/etc/pi-ager/settings.json` und `reifetabellen/`, beim ersten Start aus der alten Datenbank übernommen |
| Laufzeitdaten | dieselbe Datenbank | `/var/lib/pi-ager` (Verlauf, Gelerntes, Sicherungen) |
| Dienste | `pi-ager_main`, `lighttpd` | `piager-regelung`, `piager-web`, `piager-mi`, `piager-update.path` |

Original und Neufassung laufen nie gleichzeitig: `piager-regelung` hat `Conflicts=pi-ager_main.service`. Beide steuern dieselben Relais.

## Hardware: Belegung wie im Original

Die Neufassung nutzt die Platine des Originals unverändert, Pins nach BCM:

| Funktion | GPIO | | Funktion | GPIO |
|---|---|---|---|---|
| Heizung | 3 | | Umluft | 24 |
| Kühlung (Kompressor) | 4 | | UV-Licht | 25 |
| Befeuchter | 18 | | Licht | 8 |
| Abluft | 23 | | Entfeuchter | 7 |
| Summer | 13 | | Schalter (Tür) | 22 |
| USV Akku leer | 11 | | Netzüberwachung | 26 |
| Sensor SDA / SCL | 17 / 27 | | | |

- Die Relais sind aktiv LOW wie im Original: Beim Start sind alle aus, und beim Beenden schaltet der Dienst alle ab.
- **Arbeiten an der 230-V-Seite (Relais, Kompressor, Heizung) nur durch eine Elektrofachkraft.** Für die Neufassung muss an der Verdrahtung nichts geändert werden.

### Klimasensoren (innen und außen)

- **SHT3x, SHT85, SHT4x, AHT10/20/30:**
  - Wie im Original laufen sie über den Software-I²C-Bus 3 an GPIO 17/27, also den Stecker „Sensor“ der Platine.
  - Auf einem Pi-Ager-Image steht das schon in `/boot/firmware/config.txt`:
    ```
    dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27
    ```
  - Test: `sudo i2cdetect -y 3`. Der Sensor erscheint unter 0x44/0x45 (SHT) oder 0x38 (AHT).
  - **I²C nicht über raspi-config einschalten.** Das wäre Bus 1 auf GPIO 2/3, und GPIO 3 schaltet die Heizung.
- **DHT11/DHT22, SHT75:**
  - Sie hängen wie im Original an GPIO 17 (und 27). Dafür muss der Bus wie im Original umgeschaltet sein, also kein i2c-gpio auf 17/27.
  - Die nötigen Bibliotheken holt `install.sh` per pip. Dafür braucht der Pi Internet.
- **Xiaomi MiThermometer (LYWSD03MMC u. a.):**
  - Nötig ist die Firmware ATC/pvvx mit dem Werbeformat „custom“ (pvvx) oder „atc1441“, wie im Original.
  - Den Sensor suchen mit `sudo piager-mi-suchen`. Das zeigt 30 s lang alle Sensoren in Reichweite mit Namen (ATC_xxxxxx), Werten und Akku.
  - Den Namen trägt man unter Einstellungen → Sensoren → „MiThermometer“ ein. Aus der alten Datenbank wird er übernommen.
  - Dann bei Sensor innen oder außen „Xiaomi MiThermometer (BLE)“ wählen.
  - Der Dienst `piager-mi` empfängt die Werte. Werte älter als 10 Minuten gelten als Sensorausfall.

## Installation

1. Das Paket `pi-ager-neu-<version>.tar.gz` und die Datei `SHA256SUMS` herunterladen und auf den Pi kopieren, z. B. mit `scp`.
2. Auf dem Pi:
   ```bash
   sha256sum -c SHA256SUMS                    # muss „OK“ melden
   tar xzf pi-ager-neu-<version>.tar.gz
   cd pi-ager-neu-<version>
   sudo ./install.sh                          # Weboberfläche auf Port 80, ersetzt die alte Oberfläche
   # oder: sudo ./install.sh --port 8080      # alte Oberfläche bleibt auf Port 80 erreichbar
   ```
3. `install.sh` erledigt Folgendes, nach einer Rückfrage:
   - installiert die Pakete
   - **sichert alle vorhandenen Daten** nach `/var/lib/pi-ager/sicherungen/`
   - übernimmt die Einstellungen aus der alten Datenbank
   - stoppt den Original-Regeldienst und bei Port 80 auch lighttpd und merkt sich beides für den Rückweg
   - startet die neuen Dienste
4. `install.sh` fragt nach dem Passwort für die Weboberfläche (mindestens 8 Zeichen). Mit `--ja` fragt es nicht. Dann beim ersten Aufruf von `http://<IP des Pi>/` sofort festlegen, denn bis dahin kann jeder im Netz es setzen.
5. Unter Einstellungen alles prüfen, vor allem Betriebsart, Sollwerte und Sensoren. Die Übernahme-Meldungen zeigt `install.sh` an.
6. Unter Einstellungen → Betrieb die Regelung starten.

Weitere Optionen von `install.sh`:
- `--sim`: ohne Hardware, mit Schrankmodell zum Ausprobieren
- `--ohne-apt` und `--ohne-pip`: ohne Paketinstallation
- `--ja`: ohne Rückfrage

## Update

**Über die Weboberfläche:**
1. Unter System → „Update und Datensicherung“ steht der Link zur Download-Seite. Der Pi lädt selbst nichts aus dem Internet.
2. Das neue Paket herunterladen und dort hochladen.
3. Danach läuft alles von selbst ab:
   1. Paket prüfen
   2. **Daten sichern** (Einstellungen, Reifetabellen, Gelerntes, Verlauf, alte Datenbank)
   3. neue Version auspacken und testen
   4. umschalten und Dienste neu starten
   5. Gesundheitsprüfung: Der Regeldienst muss Zustand schreiben und die Weboberfläche antworten. Klappt das nicht, schaltet er **automatisch zurück** auf die bisherige Version.
4. Die Seite zeigt den Fortschritt. Die Regelung ist etwa eine Minute unterbrochen, die Relais sind in der Zeit aus.

**Auf der Kommandozeile:**
```bash
sudo piager-update installieren pi-ager-neu-<version>.tar.gz
sudo piager-update liste          # Versionen und Sicherungen
sudo piager-update zurueck        # vorherige Version wieder aktivieren (vorher Datensicherung)
sudo piager-update sichern        # Datensicherung jetzt
```

Es bleiben die letzten 3 Versionen und die letzten 10 Datensicherungen. Neue Python-Pakete installiert ein Update nicht. Braucht eine Version welche, steht das in ihren Hinweisen, und `install.sh` der neuen Version wird erneut ausgeführt. Das ist jederzeit gefahrlos möglich.

## Datensicherung zurückspielen

Eine Sicherung ist ein `tar.gz` mit `etc/` (für /etc/pi-ager), `var/` (für /var/lib/pi-ager) und gegebenenfalls `alt/pi-ager.sqlite3`. Man lädt sie unter System herunter oder findet sie in `/var/lib/pi-ager/sicherungen/`.
```bash
sudo systemctl stop piager-regelung piager-web piager-mi
mkdir /tmp/rueck && tar xzf SICHERUNG.tar.gz -C /tmp/rueck
sudo cp -a /tmp/rueck/etc/. /etc/pi-ager/
sudo cp -a /tmp/rueck/var/. /var/lib/pi-ager/
sudo systemctl start piager-regelung piager-web piager-mi
```
Einstellungen und Reifetabellen allein gehen auch über System → „Einstellungen sichern“ (ZIP).

## Rückweg zum Original

```bash
sudo /opt/piager/aktuell/deinstallieren.sh
```
- Das Skript stoppt und entfernt die Dienste der Neufassung und aktiviert `pi-ager_main` sowie gegebenenfalls `lighttpd` wieder.
- Es löscht nichts: `/opt/piager`, `/etc/pi-ager` und `/var/lib/pi-ager` bleiben, ebenso das Original in `/opt/pi-ager` und seine Datenbank.
- Was die Neufassung an Einstellungen geändert hat, landet nicht in der alten Datenbank. Das Original läuft mit seinem letzten Stand weiter.

## Fehlersuche

| Problem | Prüfen |
|---|---|
| Weboberfläche nicht erreichbar | `systemctl status piager-web`, Port belegt? (`sudo ss -ltnp`) |
| „Sensorfehler“ | `sudo i2cdetect -y 3`, Sensortyp unter Einstellungen → Sensoren, Protokoll |
| MiThermometer ohne Werte | `sudo piager-mi-suchen`, `systemctl status bluetooth piager-mi`, Firmware/Werbeformat |
| Relais schalten nicht | Läuft die Regelung? (Einstellungen → Betrieb). Relaistest unter System bei gestoppter Regelung |
| Update hängt | System → Protokoll → Update, oder `journalctl -u piager-update` |

Protokolle: `journalctl -u piager-regelung -f` (bzw. `piager-web`, `piager-mi`, `piager-update`), oder in der Oberfläche unter System → Protokoll.
