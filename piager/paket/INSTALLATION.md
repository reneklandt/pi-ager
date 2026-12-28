# Pi-Ager MOD (Neufassung) – Installation, Update, Rückweg

Neufassung „MOD“ von René Klandt auf Basis von Pi-Ager 4.1.3 (Pi-Ager-Team, GPL v3).

> **Versionsstand: 4.1.3-mod 1.8.15** (technisch `4.1.3-mod-1.8.15`)
> - Inoffizielle Neufassung von Regelung und Weboberfläche des Pi-Agers. Sie beruht auf Pi-Ager 4.1.3 (GPL v3) und kann alles, was das Original kann, auch Fleischfühler, Stromsensor, Waagen, MQTT, NFS-Sicherung, Webcam und Nextion-Display.
> - Getestet im Emulator, im Schrankmodell und **seit 18.12.2026 am echten Pi-Ager** (Raspberry Pi Zero 2 W, Raspberry Pi OS Lite 64 Bit Trixie, frische Installation mit Übernahme der alten Datenbank): Klimasensor SHT3x, MiThermometer, alle Relais, Kühlung über die Regelung, Webcam mit Licht, MQTT, Display-Verbindung, Update und Weboberfläche. Noch offen am echten Gerät: Fleischfühler und Waagen unter Last, Display-Firmware übertragen, NFS-Sicherung (Netzweg), mehrere Tage Regelbetrieb.
> - Neu in 1.4: Anzeige der Batterie des MiThermometers (Übersicht, Meldung bei schwacher Knopfzelle), System → Protokoll mit Zeitspannen und dauerhaftem Meldungsprotokoll, Übersicht mit höchstens 10 Meldungen. Behoben nach dem Test am echten Gerät: Sensorbus fehlte auf frischem Raspberry Pi OS (Modul `i2c-dev`), Speichern der Einstellungen schlug nach der Installation fehl (Rechte der Sperrdatei), Regeldienst stürzte ohne Sensorbus in jedem Zyklus ab, NFS versucht jetzt zuerst NFS 4.
> - Oberfläche auf Deutsch und Englisch (Auswahl unter Einstellungen → System oder unten auf jeder Seite).
> - Neu in 1.3: Waagen-Wizard Schritt für Schritt wie im Original (System → Zubehör), Display-Firmware mit eigenem Uploader und Fortschrittsbalken in Prozent (das pip-Paket „nextion“ 3.0.0 bricht beim Upload ab und meldet trotzdem Erfolg, es wird nicht mehr installiert), Bluetooth-Geräte suchen und das MiThermometer per Knopf übernehmen.
> - Neu in 1.2: alle übrigen Anleitungen aus den Hilfetexten des Originals direkt in den Einstellungen – Telegram-Bot, Pushover, E-Mail, Ereignisse und Summer, Fleischfühler und Stromsensor (LEM HO 6-P/SP33 für 3,3 V, Leitung dreimal durch den Sensor), MQTT-Themen, NFS-Freigabe.
> - Neu in 1.1: Anleitungen zu Waage, Nextion-Display und MiThermometer unter System → Zubehör, Display-Firmware des Originals im Paket, MiThermometer auch mit BTHome, Waage zeigt nach dem Kalibrieren sofort richtig an.

## Was das Paket ändert

| | Original | Neufassung |
|---|---|---|
| Programm | `/opt/pi-ager` (bleibt unangetastet) | `/opt/piager/releases/<version>`, aktiv ist `/opt/piager/aktuell` |
| Einstellungen | `/var/www/config/pi-ager.sqlite3` (bleibt unangetastet) | `/etc/pi-ager/settings.json` und `reifetabellen/`, beim ersten Start aus der alten Datenbank übernommen |
| Laufzeitdaten | dieselbe Datenbank | `/var/lib/pi-ager` (Verlauf, Gelerntes, Sicherungen) |
| Dienste | `pi-ager_main`, `lighttpd` | `piager-regelung`, `piager-web`, `piager-mi`, `piager-nextion`, `piager-wlan`, `piager-update.path`, `piager-nfs-zeitplan.timer` |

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
| Sensor SDA / SCL | 17 / 27 | | Display TX / RX | 14 / 15 |
| Waage 1 Daten / Takt | 5 / 6 | | Waage 2 Daten / Takt | 10 / 9 |
| MCP3204 (SPI1) MISO / MOSI / SCLK / CS | 19 / 20 / 21 / 16 | | | |

> **USV (Adafruit PowerBoost 1000C):** Vor dem Einbau zwei Widerstände tauschen: **R16 von 1 kΩ auf 10 kΩ** (Ladestrom 100 statt 1000 mA; sonst kann der Laderegler bei Netzwiederkehr mit leerem Akku überhitzen, und der Pi-Ager fällt aus) und **R2 auf 300 kΩ** („Akku schwach“ bei ca. 3,6 statt 3,2 V, schützt den LiPo-Akku). Anleitung: Original-Repo, Branch `resources`, `module/USV`. Das Modul liefert höchstens 1 A und reicht nur für den Pi Zero 2 W. Unter Einstellungen → Grenzen „Bei leerem USV-Akku herunterfahren“ einschalten.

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
  - Wie im Original braucht der Sensor die Firmware ATC/pvvx. Werbeformat „custom“ (pvvx, wie im Original), „atc1441“ oder „BTHome“ ohne Verschlüsselung.
  - Flashen mit einem Android-Gerät in Chrome (mit PC-Browsern klappt es laut Forum oft nicht):
    1. https://pvvx.github.io/ATC_MiThermometer/TelinkMiFlasher.html öffnen.
    2. „Connect“ drücken und das Gerät wählen, dann „Do Activation“.
    3. „Custom Firmware ver x.x“ wählen, dann „Start Flashing“.
    4. Neu verbinden. Der Sensor heißt jetzt ATC_xxxxxx (die letzten drei Bytes der MAC, vorne immer A4:C1:38).
    5. Das Werbeformat einstellen, „Send Config“ und danach unbedingt „Disconnect“ drücken. Solange das Flashtool verbunden ist, sendet der Sensor nichts.
  - Die ausführliche Anleitung steht in der Oberfläche unter Einstellungen → Sensoren.
  - Den Sensor suchen unter Einstellungen → Sensoren → „Geräte suchen“: 30 s lang erscheinen alle Bluetooth-Geräte mit Namen, Sensoren mit Werten, Akku und Signal. Ein Xiaomi-Sensor mit Werksfirmware wird als solcher markiert. „Übernehmen“ trägt den Sensor ein und macht ihn zum Außensensor, falls noch keiner gewählt ist. Auf der Kommandozeile geht das mit `sudo piager-mi-suchen`.
  - Von Hand: den Namen unter Einstellungen → Sensoren → „MiThermometer“ eintragen (aus der alten Datenbank wird er übernommen), dann bei Sensor innen oder außen „Xiaomi MiThermometer (BLE)“ wählen.
  - Der Dienst `piager-mi` empfängt die Werte. Werte älter als 2 Minuten gelten wie im Original als Sensorausfall.
  - Die Übersicht zeigt neben „Außen“ die Batterie (Spannung und %). Unter 2,3 V (bzw. 10 %) erscheint sie rot, und die Meldung „Batterie Außensensor“ kommt (auch als Benachrichtigung wählbar). Eine neue CR2032 hat etwa 3,0 V; die Firmware zeigt schon ab 2,2 V 0 %.

## Zubehör

- **Fleischfühler (MCP3204):** bis zu vier Thermometer an den Buchsen 1–4, 17 Typen wie im Original (Fantast, Maverick, iGrill2, ThermoWorks, ET-73 …). Typ je Buchse unter Einstellungen → Fleischfühler und Strom.
- **Stromsensor LEM HO 6-P (AC/DC) an Buchse 4:** misst den Strom des Kompressors. Wie im Original meldet der Pi-Ager „Kühlung läuft nicht“, wenn die letzten drei Schaltzustände „an“ sind und kaum Strom fließt, und „Kompressor läuft, obwohl aus“ im umgekehrten Fall. Schwelle 1,0 A, Wiederholung alle 15 min.
- **Waagen (HX711):** Tara und Kalibrieren unter Einstellungen → Waagen. Mit Startgewicht zeigt die Übersicht den Gewichtsverlust in %. Diagramm unter Diagramme.
  - Kalibrieren mit dem Waagen-Wizard (Einstellungen → Waagen → „Waagen-Wizard starten“), wie im Original Schritt für Schritt:
    1. Waage wählen, alles abnehmen, „Waage ist leer – weiter“. Die Waage misst leer.
    2. Ein bekanntes Gewicht anhängen, z. B. 1 kg Zucker, das Gewicht in g eingeben, „Gewicht hängt – weiter“.
    3. Ergebnis: angezeigtes Gewicht und neuer Referenzwert. Gewicht abnehmen.
  - Referenzwert und Nullpunkt werden berechnet und gespeichert, ein Tara danach ist nicht nötig.
  - Typische Referenzwerte (Original): 10-kg-Zelle 205, 20 kg 102, 20 kg Edelstahl 186, 50 kg Edelstahl 74.
- **MQTT:** alle 5 s, Themen wie im Original (`<Rechnername>/status/temperature_avg`, `…/status_cooling_compressor`, `…/scale1` usw.).
  - Home Assistant richtet den Pi-Ager von selbst als Gerät ein (Autodiscovery, Präfix `homeassistant`), mit allen Werten und dem Webcam-Bild. Umstellen unter Einstellungen → MQTT: alle Werte, nur Webcam-Bild oder aus. Mit Webcam gibt es dort auch den Knopf „Neues Webcam-Bild“ (Befehl an `<Name>/webcam/neu`), das Bild kommt nach etwa 10 bis 30 Sekunden.
- **Sicherung auf NAS (NFS):** täglich zur eingestellten Uhrzeit, optional mit Abbild der SD-Karte, alte Stände werden rotiert. Ab 1.6.5 mit dem Passwort der Weboberfläche verschlüsselt, siehe „Verschlüsselte Sicherung vom NAS“. Von Hand: System → „Jetzt auf NAS sichern“ oder `sudo piager-update nfs`.
  - Der Pi versucht zuerst NFS 4 (nur TCP-Port 2049), dann NFS 3 (zusätzlich Port 111 und mountd). Liegt das NAS hinter einer Firewall, reicht für NFS 4 eine Regel für TCP 2049 vom Pi zum NAS. Bei NFS 4 ist der Pfad relativ zur Wurzel der Freigaben (OpenMediaVault: `server:/freigabe`, bei NFS 3 `server:/export/freigabe`).
  - Nach einer frischen Installation holt der Pi die Sicherung des Tages nach, wenn die eingestellte Uhrzeit schon vorbei ist.
- **Webcam:** USB-Kamera über `fswebcam`, Bild auf Übersicht und System.
- **Nextion-Display:** gleiche Display-Firmware wie das Original. Werte, Schaltzustände, Licht, Start/Stopp und Sollwerte.
  - Die Firmware des Originals für alle sechs Typen ist im Paket enthalten (NX3224K/F/T 024/028).
  - Einrichten:
    1. Einstellungen → Nextion-Display: Display einschalten und den Typ wählen. Er steht auf der Rückseite des Displays.
    2. Auf derselben Seite „Firmware übertragen“ (eigener Uploader mit Fortschrittsanzeige wie im Original, 115200 Baud, 3–10 min).
  - Die Regelung läuft dabei weiter. Eigene Firmware: .tft oder, wie im Original, eine .zip mit pi-ager.tft.
  - Ohne Pi: Die .tft auf eine microSD (FAT32) kopieren und ins Display stecken.
- **Meldung „Schaltzustand geändert“** (Original GPIO_status_changed): Einstellungen → MQTT (Expertenansicht).

## Fertiges SD-Karten-Image

Für Raspberry Pi Zero 2 W und 3 (64 Bit), auch 4. Nicht für den ersten Pi Zero/Zero W und den Pi 5. Das System ist verkleinert (kein Übersetzer, kein Fernzugriff, kein cloud-init) und schreibt möglichst wenig auf die SD-Karte.

1. Die ZIP-Datei entpacken und das Image (`.img`) mit **Win32 Disk Imager** auf eine SD-Karte ab 8 GB schreiben: Image-Datei und Laufwerk der Karte wählen, „Write“. Die Karte wird dabei vollständig gelöscht. Raspberry Pi Imager („Eigenes Image“, ohne Anpassungen) und balenaEtcher gehen auch.
2. Wer möchte, trägt auf der Partition `bootfs` in der Datei `pi-ager.txt` Heimnetz, Kennwörter und SSH ein. Nötig ist das nicht.
3. Display anstecken, Karte einsetzen, einschalten. Der erste Start dauert einige Minuten, weil die Karte vergrößert wird.
4. Mit dem WLAN **pi-ager** verbinden (Kennwort 1234567890) und http://10.0.0.1 öffnen. Dort das Kennwort der Weboberfläche festlegen und unter Einstellungen → WLAN das Kennwort des Hotspots ändern.
5. Das Nextion-Display wird erkannt und bekommt die passende Firmware (3–10 min, den Fortschritt zeigt das Display). **Solange nicht ausschalten.** Bricht es doch ab: Pi-Ager ganz stromlos machen und wieder einschalten, dann beginnt es von vorn. Ohne Display sucht der Pi-Ager bei jedem Einschalten erneut.
6. Die Regelung ist aus, bis sie unter Einstellungen → Betrieb gestartet wird.

Selbst bauen: `piager/paket/image/bauen.sh` im Quellcode.

## Installation auf einem frischen Raspberry Pi

1. Raspberry Pi OS Lite (64 Bit, Bookworm oder Trixie) mit dem Raspberry Pi Imager auf die SD-Karte schreiben. Im Imager Benutzer, WLAN und SSH einstellen.
2. Den Pi starten, per SSH anmelden und das Paket wie unten beschrieben installieren.
3. `install.sh` richtet auf einem frischen System zusätzlich die Boot-Konfiguration ein, genau wie das Pi-Ager-Image des Originals:
   - Sensorbus 3 an GPIO 17/27 (`dtoverlay=i2c-gpio,bus=3,…`)
   - SPI1 für den MCP3204 (`dtoverlay=spi1-1cs,cs0_pin=16`)
   - serielle Schnittstelle für das Display (`enable_uart=1`, `dtoverlay=miniuart-bt`, serielle Konsole aus)
   - Vorher legt es `config.txt.vor-piager-<Datum>` und `cmdline.txt.vor-piager-<Datum>` an. Der Block in `config.txt` ist mit „Pi-Ager“ markiert.
   - Damit `/dev/i2c-3` entsteht, lädt der Pi beim Start das Modul `i2c-dev` (`/etc/modules-load.d/piager.conf`). Das Pi-Ager-Image erledigt das über raspi-config, ein frisches Raspberry Pi OS nicht.
4. Danach einmal neu starten (`install.sh` fragt, mit `--neustart` ohne Frage).
5. Mit `--ohne-boot` lässt `install.sh` die Boot-Konfiguration unangetastet.
6. WLAN und Hotspot: Der Dienst `piager-wlan` schaltet den WLAN-Stromsparmodus aus und öffnet bei Bedarf den Hotspot „pi-ager“ (Kennwort 1234567890 wie im Original, bitte ändern). Ist kein WLAN eingerichtet oder das WLAN 2 Minuten weg, ist die Weboberfläche über den Hotspot unter http://10.0.0.1 erreichbar; dort unter Einstellungen → WLAN das Heimnetz einrichten. „Dauerhaft“ hält den Hotspot zusätzlich offen.
7. Betriebssystem entschlacken (Pi Zero 2 W mit 512 MB): `install.sh` schaltet ab, was der Pi-Ager nicht braucht:
   - tägliches Laden der Paketlisten (nur ohne `unattended-upgrades`), Handbuch-Index, e2scrub, pNFS-Blocklayout, Bluetooth-Mediensteuerung, cloud-init nach der Ersteinrichtung
   - Ton aus, Grafikspeicher (CMA) 64 MB statt 256 MB, Kamera-Erkennung aus, wenn keine Kamera angeschlossen ist (USB-Webcams gehen weiter)
   - Systemprotokoll dauerhaft auf der SD-Karte (höchstens 20 MB), damit nach einem Absturz etwas zu sehen ist
   - Gemerkt in `/opt/piager/entschlackt`; `deinstallieren.sh` schaltet alles wieder ein. Mit `--ohne-entschlacken` bleibt das Betriebssystem unverändert.

### Einstellungen von der alten SD-Karte übernehmen

Wer den Pi-Ager auf einer neuen Karte frisch aufsetzt, kann die Einstellungen der alten Installation trotzdem übernehmen. Dafür vor `install.sh` von der alten Karte (oder ihrer Sicherung) zwei Dateien auf den neuen Pi kopieren:

```bash
sudo mkdir -p /var/www/config
sudo cp pi-ager.sqlite3 /var/www/config/pi-ager.sqlite3     # alte Datenbank
cp system_key.bin /home/pi/system_key.bin                     # Schlüssel für das Mailpasswort (4.0.x/4.1.x)
chmod 600 /home/pi/system_key.bin
```

`install.sh` findet die Datenbank dort und übernimmt Einstellungen, Reifetabellen, Kennlinien, Feuchtekorrektur, Zubehör und Benachrichtigungen (mit Mailpasswort, wenn der Schlüssel da ist). Ohne die Dateien startet die Neufassung mit den Standardwerten des Originals. Getestet am 18.12.2026 mit der Datenbank eines Pi-Agers 4.0.1.

## Installation

1. Das Paket `pi-ager-<version>.tar.gz` und die Datei `SHA256SUMS` herunterladen und auf den Pi kopieren, z. B. mit `scp`.
2. Auf dem Pi:
   ```bash
   sha256sum -c SHA256SUMS                    # muss „OK“ melden
   tar xzf pi-ager-<version>.tar.gz
   cd pi-ager-<version>
   sudo ./install.sh                          # Weboberfläche auf Port 80, ersetzt die alte Oberfläche
   # oder: sudo ./install.sh --port 8080      # alte Oberfläche bleibt auf Port 80 erreichbar
   ```
3. `install.sh` erledigt Folgendes, nach einer Rückfrage:
   - installiert die Pakete
   - **sichert alle vorhandenen Daten** nach `/var/lib/pi-ager/sicherungen/`
   - übernimmt die Einstellungen aus der alten Datenbank
   - stoppt den Original-Regeldienst und bei Port 80 auch lighttpd und merkt sich beides für den Rückweg
   - startet die neuen Dienste
4. `install.sh` fragt nach dem Passwort für die Weboberfläche (mindestens 8 Zeichen; das Passwort der alten Oberfläche lässt sich nur weiterverwenden, wenn es so lang ist). Mit `--ja` fragt es nicht. Dann beim ersten Aufruf von `http://<IP des Pi>/` sofort festlegen, denn bis dahin kann jeder im Netz es setzen.
5. Unter Einstellungen alles prüfen, vor allem Betriebsart, Sollwerte und Sensoren. Die Übernahme-Meldungen zeigt `install.sh` an.
6. Unter Einstellungen → Betrieb die Regelung starten.

Weitere Optionen von `install.sh`:
- `--sim`: ohne Hardware, mit Schrankmodell zum Ausprobieren
- `--ohne-apt` und `--ohne-pip`: ohne Paketinstallation
- `--ohne-boot`: Boot-Konfiguration nicht ändern
- `--neustart`: nach geänderter Boot-Konfiguration ohne Rückfrage neu starten
- `--ja`: ohne Rückfrage

## Update

**Über die Weboberfläche (online):**
1. Unter System → „Update und Datensicherung“ auf **„Nach Updates suchen“** tippen. Der Pi fragt die Releases des GitHub-Projekts ab (Einstellungen → System → „Updates: GitHub-Projekt“).
2. Nur bei einem eigenen, privaten Fork braucht der Pi einen Zugangsschlüssel: auf GitHub unter Settings → Developer settings → Fine-grained tokens einen Token nur für dieses Projekt mit „Contents: Read-only“ anlegen und unter Einstellungen → System → „Updates: Zugangsschlüssel“ eintragen. Er wird nie angezeigt.
3. Gibt es eine neuere Version, erscheint **„Version … installieren“**. Der Pi lädt das Paket, prüft es gegen `SHA256SUMS` aus demselben Release und installiert es nur, wenn die Prüfsumme stimmt.

**Über die Weboberfläche (Datei):** Ohne Internet am Pi das Paket herunterladen und unter „Update von Hand“ hochladen.

Danach läuft alles von selbst ab:
   1. Paket prüfen
   2. **Daten sichern** (Einstellungen, Reifetabellen, Gelerntes, Verlauf, alte Datenbank)
   3. neue Version auspacken und testen
   4. umschalten und Dienste neu starten
   5. Gesundheitsprüfung: Der Regeldienst muss Zustand schreiben und die Weboberfläche antworten. Klappt das nicht, schaltet er **automatisch zurück** auf die bisherige Version.
4. Die Seite zeigt den Fortschritt. Die Regelung ist etwa eine Minute unterbrochen, die Relais sind in der Zeit aus.

**Auf der Kommandozeile:**
```bash
sudo piager-update installieren pi-ager-<version>.tar.gz
sudo piager-update liste          # Versionen und Sicherungen
sudo piager-update zurueck        # vorherige Version wieder aktivieren (vorher Datensicherung)
sudo piager-update sichern        # Datensicherung jetzt
```

Mit einem Update neu hinzugekommene Dienste und Timer werden automatisch eingerichtet. Es bleiben die letzten 3 Versionen und die letzten 10 Datensicherungen. Neue Python-Pakete installiert ein Update nicht. Braucht eine Version welche, steht das in ihren Hinweisen, und `install.sh` der neuen Version wird erneut ausgeführt. Das ist jederzeit gefahrlos möglich.

## Datensicherung zurückspielen

Eine Sicherung ist ein `tar.gz` mit `etc/` (für /etc/pi-ager), `var/` (für /var/lib/pi-ager) und gegebenenfalls `alt/pi-ager.sqlite3`. Sie liegt in `/var/lib/pi-ager/sicherungen/`. Unter System → Update und Sicherung → „Sicherungen auf dem Pi“ lässt sie sich ab 1.6.9 nur mit dem Passwort der Weboberfläche herunterladen und kommt dann verschlüsselt (`.tar.gz.enc`, Entschlüsseln wie unten). Der Sitzungsschlüssel der Weboberfläche ist in keiner Sicherung enthalten; nach dem Zurückspielen meldet man sich einmal neu an.
```bash
sudo systemctl stop piager-regelung piager-web piager-mi piager-nextion
mkdir /tmp/rueck && tar xzf SICHERUNG.tar.gz -C /tmp/rueck
sudo cp -a /tmp/rueck/etc/. /etc/pi-ager/
sudo cp -a /tmp/rueck/var/. /var/lib/pi-ager/
sudo systemctl start piager-regelung piager-web piager-mi piager-nextion
```
Einstellungen und Reifetabellen allein gehen auch über System → Update und Sicherung → „Einstellungen auf einen anderen Pi übertragen“ (ZIP, ab 1.6.9 nur nach Eingabe des Passworts; unverschlüsselt, aber mit Zugangsdaten – sicher aufbewahren).

### Verschlüsselte Sicherung vom NAS (ab 1.6.5) und Download vom Pi (ab 1.6.9)

Die Sicherung auf dem NAS (`<Name>_<Datum>.tar.gz.enc`) ist mit dem **Passwort der Weboberfläche** verschlüsselt (AES-256-GCM, Schlüsselableitung scrypt), denn sie enthält eingetragene Zugangsdaten (E-Mail, Telegram, MQTT, Hotspot) und eine NFS-Freigabe ist oft für das ganze Heimnetz lesbar.
- **Wie:** Der Pi kennt das Passwort nicht, nur dessen Prüfwert. Bei der Anmeldung und beim Setzen des Passworts leitet die Weboberfläche daraus einen Schlüssel ab und legt ihn in `/etc/pi-ager/sicherung.key` ab (Rechte 600, nie Teil einer Sicherung). Nach dem Update auf 1.6.5 also **einmal ab- und wieder anmelden**; bis dahin bleibt die NAS-Sicherung unverschlüsselt, aber nur für den Eigentümer lesbar (System → Datensicherung zeigt den Zustand).
- **Entschlüsseln:** Einstellungen → Sicherung auf NAS → „Verschlüsselte Sicherung entschlüsseln“ (dort stehen auch der letzte Stand und „Jetzt auf NAS sichern“): Datei hochladen, Passwort eingeben, heraus kommt das normale `tar.gz` zum Zurückspielen wie oben. Ohne Weboberfläche (im entpackten Paket, Python 3 mit `cryptography`):
  ```bash
  python3 -m piager.werkzeuge.verschluesselung entschluesseln PiAgerBackup_<Datum>.tar.gz.enc
  ```
- **Passwort ändern:** Neue Sicherungen nutzen das neue Passwort, ältere brauchen das alte. **Ohne Passwort lässt sich eine Sicherung nicht mehr öffnen** – das Passwort darum z. B. in einem Passwortmanager aufbewahren.
- Die NAS-Sicherung enthält den Sitzungsschlüssel der Weboberfläche nicht; nach dem Zurückspielen meldet man sich einmal neu an. Die Sicherungen vor Updates auf dem Pi selbst bleiben unverschlüsselt (dort nur für root und die Weboberfläche lesbar), damit der automatische Rückweg ohne Passwort funktioniert.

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
| „/dev/i2c-3 fehlt“ | `lsmod \| grep i2c_dev`, sonst `sudo modprobe i2c-dev` und `/etc/modules-load.d/piager.conf` mit `i2c-dev`; Overlay in `config.txt`, Neustart |
| „Fehler“ beim Speichern der Einstellungen | `ls -l /etc/pi-ager/.lock` muss für die Gruppe www-data beschreibbar sein (`sudo chmod 664 /etc/pi-ager/.lock`); ab 1.4 behoben |
| Batterie Außensensor | Knopfzelle CR2032 im MiThermometer tauschen; die Meldung endet über 2,5 V |
| MiThermometer ohne Werte | Einstellungen → Sensoren → „Geräte suchen“ oder `sudo piager-mi-suchen`, `systemctl status bluetooth piager-mi`, Firmware/Werbeformat |
| Relais schalten nicht | Läuft die Regelung? (Einstellungen → Betrieb). Relaistest unter System bei gestoppter Regelung |
| Update hängt | System → Protokoll → Update, oder `journalctl -u piager-update` |
| „GitHub verweigert den Zugriff“ | Token fehlt, abgelaufen oder ohne „Contents: Read-only“ für das Projekt |
| Fleischfühler zeigen nichts | `ls /dev/spidev1.0` (fehlt: Boot-Konfiguration, Neustart), Fühlertyp eingestellt? |
| Waage zeigt Unsinn | Tara, dann Kalibrieren mit bekanntem Gewicht; Verdrahtung Daten/Takt |
| Display bleibt dunkel | `systemctl status piager-nextion`, `ls -l /dev/serial0`, serielle Konsole aus? Display unter Einstellungen eingeschaltet? |
| NFS-Sicherung schlägt fehl | Freigabe `server:/pfad`, Rechte auf dem NAS für die IP des Pi, `journalctl -u piager-nfs -u piager-nfs-zeitplan`. „keine Antwort in 45 s (Firewall?)“: Port 2049 vom Pi zum NAS freigeben |
| Webcam-Bild schwarz | Schrank ohne Licht: „Webcam: Licht beim Bild“ unter Einstellungen → Webcam einschalten (Licht etwa 15 s an, in jedem Lichtmodus) |

Protokolle: `journalctl -u piager-regelung -f` (bzw. `piager-web`, `piager-mi`, `piager-update`), oder in der Oberfläche unter System → Protokoll.
