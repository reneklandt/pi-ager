# Offen bis zur Inbetriebnahme am echten Pi-Ager

Stand 18.12.2026, Version 4.1.3-mod 1.4 (am echten Pi-Ager installiert und live getestet, siehe unten; Zubehör teilweise offen).

## Stand 18.12.2026: Neufassung am echten Pi-Ager installiert (4.1.3-mod 1.4)

Neue SD-Karte mit Raspberry Pi OS Lite 64 Bit (Trixie, Kernel 6.18, Python 3.13) im Zero 2 W. Installation mit `install.sh --ja`, Einstellungen aus der Datenbank der alten Karte (Sicherung 16.12.) samt `system_key.bin` übernommen: 90 Einstellungen, 4 Reifetabellen.

**Am Gerät geprüft und in Ordnung:**
- Boot-Block in `config.txt`, serielle Konsole aus `cmdline.txt` entfernt, `/dev/spidev1.0`, `/dev/serial0`, nach Korrektur `/dev/i2c-3` mit SHT3x an 0x44.
- Alle 8 Relais aktiv LOW: Heizung, Befeuchter, Entfeuchter, Abluft, Licht je 5 s im Relaistest (GPIO-Pegel mitgelesen), Umluft und UV laufen nach Zeitplan, Kühlung über die Regelung (Start 15:01, Kompressor an bei 5,5 °C, Schwelle 4,5 °C; Feuchte fiel beim Kühlen von 75 auf 65 %, Befeuchter dabei gesperrt). Regelung danach wieder gestoppt (Befeuchter ohne Wasser).
- MiThermometer `ATC_028A3B` sendet BTHome v2, Werte alle paar Sekunden. **Batterie 2,07–2,27 V (0 %), Knopfzelle tauschen.**
- Nextion verbunden, MQTT verbunden (Broker im Heimnetz), Webcam (USB, Sunplus Full HD) liefert mit Licht ein gutes Bild.
- Weboberfläche: alle 65 Seiten 200, keine Skriptfehler, 0,3–1,4 s je Seite. Speicher: 140 MB frei bei laufenden Diensten.
- Update-Weg `piager-update installieren` dreimal am Gerät benutzt, mit Sicherung und Umschalten.

**Am Gerät gefunden und in 1.4 behoben:**
- `/dev/i2c-3` fehlte (Modul `i2c-dev` wird auf frischem OS nicht geladen) → `install.sh` legt `/etc/modules-load.d/piager.conf` an.
- Regeldienst brach ohne Sensorbus in jedem Zyklus ab („NoneType has no attribute lesen“) → Bus wird erst beim Lesen geöffnet, Sensorfehler wird gemeldet.
- Speichern der Einstellungen schlug fehl (`/etc/pi-ager/.lock` von root mit 0644 angelegt) → Sperre braucht kein Schreibrecht mehr, `install.sh` setzt 0664.
- Doppeltes `[all]` in `config.txt` → nur noch, wenn der letzte Abschnitt nicht schon `[all]` ist.
- NFS: erster Versuch (NFS 3) lief 60 s in die Zeitgrenze, ohne den zweiten Versuch → erst NFS 4, dann NFS 3, je 45 s.
- Neu: Batterie des MiThermometers in der Übersicht und Meldung `mi_akku`.
- Webcam-Bild schwarz: Das Licht für das Bild ging nur im Lichtmodus „Automatik“ an (übernommen war „aus“) → „Webcam: Licht beim Bild“ wirkt jetzt in jedem Modus. Das Webcam-Kurzlicht ist vom Licht-Knopf getrennt.
- Übersicht (Wunsch René): „Licht 10 min“ ersetzt durch „Licht 20 s“. Ein zweiter Klick („Licht aus“) schaltet sofort aus, danach gilt wieder die Lichteinstellung.
- Webcam (Wunsch René): Das letzte Bild bleibt dauerhaft stehen (mit Aufnahmezeit), neu aufgenommen wird nur mit „Neues Bild“; schlägt die Aufnahme fehl, bleibt das alte Bild und der Grund steht darunter. Antippen vergrößert das Bild, „← Zurück“, Esc oder die Zurück-Taste des Handys schließen es.
- System → Update und Sicherung (Wunsch René): statt dreimal „Jetzt sichern“, „Datensicherungen“ und „Einstellungen sichern“ nur noch eine Karte „Datensicherung“ mit einem Knopf (bei eingerichtetem NAS sichert er auf Pi und NAS). Vor jedem Update werden Einstellungen und Daten automatisch gesichert.
- Display-Firmware: Erster Versuch brach bei 94 % ab (ein Block wurde erst nach mehr als 1,4 s bestätigt). Danach schrieb der neu gestartete Display-Dienst in den offenen Upload, seitdem antwortet das Display nicht mehr → Uploader wartet je Block bis 10 s, weckt das Display vor „connect“ und startet nach einem Abbruch im Upload den Display-Dienst nicht wieder. Nach Stromlos-Machen am 18.12. 17:30–17:38 mit der neuen Fassung vollständig übertragen (NX3224K028_011R, 5 MB, 100 %, Display-Dienst danach verbunden).

**Noch offen am echten Gerät:**
- ~~NFS-Sicherung~~ erledigt 18.12. 15:37: Firewall-Regel Pi → NAS TCP 2049, Zielordner `PiAgerBackup` auf dem NAS angelegt (root_squash → nobody), Sicherung per NFS 4 erfolgreich.
- Das Web-Passwort des Originals ist kürzer als 8 Zeichen; das neue Web-Passwort ist das des SSH-Benutzers.
- Fleischfühler (keine angesteckt, Anzeige „–“), Waagen (aktiv, zeigen −3/−2 g ohne Last, Startgewicht 8888 g aus der alten DB), Display-Firmware übertragen, Benachrichtigungen je Kanal testen, mehrere Tage Regelbetrieb mit Wasser im Befeuchter.
- Release v4.1.3-mod-1.4 mit Paket und SHA256SUMS seit 18.12.2026 auf GitHub, das Repo ist öffentlich.
- Online-Update am echten Gerät getestet: 1.3 aus dem öffentlichen Release installiert, in der Oberfläche „Nach Updates suchen“ → „Version 4.1.3-mod 1.4 installieren“: Laden, SHA256-Prüfung, Sicherung, Umschalten in etwa 1 min, Dienste laufen, Einstellungen erhalten.
- 1.4.1: Sicherungen auf dem Pi einzeln löschbar, nur noch die letzten 5 bleiben (Wunsch René). Bestehende Störungen werden nach einem Neustart nicht erneut gemeldet und verschickt (vorher „Batterie schwach“ nach jedem Update).
- 1.4.2: Beim Neustart des Regeldienstes mitten im Kühlen ging der Kompressor sofort aus und 6 s später wieder an (Kompressorschutz verletzt), und die laufende Lernmessung (Überschwingen nach dem Ausschalten) ging verloren, deshalb hatte die Automatik am 18.12. trotz eines Zyklus noch nichts gelernt. Jetzt wird der laufende Zustand in gelernt.json gesichert, nach dem Neustart gilt die Kompressorpause, danach läuft der Zyklus weiter.
- 1.4.3: Am echten Schrank dauert ein Kühlzyklus etwa 2–2,5 h; das 1-h-Mittel schwankte damit um rund 2 K. Standard jetzt 3 h (Einstellungen → Sensoren → Messung), nach einem Neustart aus dem Verlauf vorgefüllt. Ein Durchschnitt außerhalb der Schaltpunkte blinkt langsam (nur geregelte Größen, nicht bei Abtauen, offener Tür oder Kalibrierung). Regeltabelle: Soll · Ein · Aktuell · Aus.
- 1.5: Schnelleres Lernen bei großem Nachlauf (bis 0,3 K je Intervall), Gelerntes in der Regeltabelle, Kompressor-Statistik, Feuchte bei „Kühlen“ als nicht geregelt markiert, MQTT-Durchschnitt (`temperature_mean`, `humidity_mean`, `compressor_duty`, `compressor_cycles`). Display: Durchschnitt statt Momentanwert (einstellbar), rotes Blinken bei Abweichung/Störung, Helligkeit nachts, Abschaltzeit. Display-Teil am echten Gerät noch zu prüfen (Touch-Test 19.12.).
- 1.5.1: Versionsgeschichte in der Software (Wunsch René). Pflege: bei jeder Version oben in piager/CHANGELOG.md und CHANGELOG.en.md eintragen, ein Test prüft, dass die Version aus VERSION oben steht.
- Regelbetrieb seit 18.12. 16:08 (Befeuchter gefüllt), Betriebsart „Kühlen“ (aus dem Original übernommen, also ohne Befeuchten): Kühlen ein bei 4,53 °C, aus bei 2,88 °C, Nachlauf bis etwa 1,0 °C; Feuchte fällt beim Kühlen auf 36–45 % und steigt danach auf 77–80 %. Keine Warnungen im Protokoll, 137 MB Speicher frei, 27 °C, keine Drosselung.
- Benachrichtigung: Telegram-Test angekommen. E-Mail: Server lehnt die Anmeldung ab (535), das aus der alten DB übernommene Kennwort ist vermutlich veraltet → in den Einstellungen neu eintragen.
- MQTT: alle Werte kommen in Home Assistant an (gleiche Themen wie im Original).

Der echte Pi-Ager bleibt vorerst aus. René schaltet ihn in einigen Tagen bis Monaten ein. Dann:

1. **Abgleich mit dem Original**
   - Laufende Originalversion auf dem Pi feststellen, auch Änderungen an Dateien gegenüber 4.1.3.
   - Prüfen, ob das Pi-Ager-Team inzwischen eine neuere Version veröffentlicht hat. Änderungen an Regelung, Sensoren, GPIO und Datenbank übernehmen bzw. abgleichen.
   - Einstellungen und Reifetabellen der echten Datenbank mit der Übernahme (`piager.settings.migrate_sqlite`) prüfen: Kennlinien, Sensortyp, MiThermometer-Name, Offsets.
   - Hardware prüfen: I²C-Overlay Bus 3 (GPIO 17/27), Relais aktiv LOW, USV-Eingänge, Schalter GPIO 22.
   - Zubehör prüfen, soweit vorhanden: Fleischfühler (`/dev/spidev1.0`, Werte gegen ein Thermometer), Stromsensor (Strom bei laufendem Kompressor > 1 A), Waagen (Waagen-Wizard mit 1 kg, danach muss die Anzeige ohne Tara stimmen), Nextion (mitgelieferte Firmware übertragen – **der eigene Uploader ist nur gegen ein nachgebildetes Display getestet**, Balken muss bis 100 % laufen und das Display neu starten; Seiten, Tasten, Licht), MiThermometer (System → Zubehör → „Geräte suchen“, Übernehmen; Werbeformat custom oder BTHome), MQTT, Webcam.
   - **16.12.: SD-Karte des Schranks mit Lesefehlern.** Test der Neufassung auf neuer Karte mit Raspberry Pi OS Lite **64 Bit** (Entscheidung René), alte Karte bleibt als Rückweg. Einstellungen aus dem DB-Dump der alten Karte.
   - **Neu in 1.3 (16.12.), nur im Emulator getestet:**
     - MiThermometer unter Einstellungen → Sensoren: „Firmware und Einstellung“ → Prüfen (liest Version, Gerät, Werbeformat per GATT). Am echten `ATC_028A3B` zuerst nur prüfen. Werbeformat umstellen und Firmware-Update (OTA, pvvx 5.9) erst danach und mit Sensor neben dem Pi; während des Auftrags fehlen die Außenwerte einige Minuten. Werksfirmware geht nur über den Browser-Flasher.
     - WLAN unter Einstellungen → WLAN: erst nur Anzeige prüfen (wlan0 Client „pi-ager-wlan“, wlan1 AP „PI_AGER_AP“). Der Zero 2 W hat kein LAN: Verbinden mit einem anderen Netz nur testen, wenn der AP auf wlan1 als Rückweg erreichbar ist. Fehlschlag muss nach etwa 45 s zum alten Netz zurückkehren. Ländercode-Speichern ruft `raspi-config nonint do_wifi_country` auf.
     - Licht „Automatik: bei Schalter und Webcam-Bild“: Licht an bei offenem Schalter (auch wenn „Licht und Schalter“ auf unabhängig steht) und etwa 15 s bei jedem Webcam-Bild.
     - Webcam-Arten Pi-Kamera (rpicam-still), Bild-Adresse und RTSP (ffmpeg von Hand installieren); „Kameras suchen“.
   - Frischer Raspi: Boot-Block in `config.txt` und serielle Konsole aus `cmdline.txt` – nur am echten Pi testbar.
2. **Paket für die Neuinstallation bauen**
   - Version anheben (4.1.3-mod-1.x), `python3 -m piager.werkzeuge.paket_bauen`, Tests grün, Release mit tar.gz und SHA256SUMS. Der Pi findet es über „Nach Updates suchen“.
   - Installation neben dem Original (`--port 8080`). Die Sicherung macht der Installer.
3. **Erste Tage am echten Schrank**
   - Stundenmittel von Temperatur und Feuchte gegen den Sollwert prüfen.
   - Abtauerkennung beobachten (Kühlleistung, Anzahl Abtauvorgänge).
   - Bei Winterbetrieb `feuchte.auf_solltemperatur = heizen` erwägen.
   - Notbetrieb einmal testen: Sensor abziehen, nach 2 min muss die Kühlung takten.
   - Benachrichtigungen: Übernahme aus der alten DB prüfen (Mailpasswort steht in 4.0.1 im Klartext, verschlüsselt nur per `/home/pi/system_key.bin`), je Kanal Testnachricht.
   - Kalibrierung: Bei Neuinstallation ohne Übernahme startet sie beim ersten Start automatisch (mit der Kennlinie 26–34 h, Schrank leer!). Unterbrechen ist jederzeit möglich, Bericht danach aufheben. Bei Übernahme aus dem Original von Hand unter System starten, wenn der Schrank leer ist; Stufenliste ggf. kürzen. Ergebnis prüfen (Nachlauf, Schwankung), dann übernehmen.
   - Gotify und Monitor64 einrichten (Freigabe René): Gotify-App „Pi-Ager“ anlegen, Monitor64-Prüfung Typ Push (Periode 10 min, Gruppe nach Wahl), Adresse/Token nur in den Pi-Ager-Einstellungen. Netzweg vom Pi zu Gotify und Monitor64 prüfen.

4. **Repo öffentlich (18.12.2026):** Verlauf bereinigt (Autor der frühen Commits, interne Notizen), seitdem braucht das Online-Update keinen Token.

## Abgleich mit dem laufenden Original (16.12.2026)
- Auf dem echten Pi läuft **4.0.1 build 211224**, nicht 4.1.3. Die Übernahme der Datenbank (`migrate_sqlite`) ist auf 4.1.3 ausgelegt und muss gegen das Schema von 4.0.1 geprüft werden.
- Einstellungen laut Statusseite:
  - Soll 3,0 °C / 70 %
  - Kühlen ein 4,5 / aus 2,9 °C, Heizen ein −1,0 / aus 6,0 °C
  - Befeuchter ein 72,3 / aus 77,3 %, 1 min nach Kühlen
  - Umluft dauernd, Abluft aus, UV 240/240 min, Licht aus
  - Abtauen fest alle 6 h, Dauer 15–25 min
  - SHT3x innen, MiThermometer außen
- Zuerst aus dem Log geschätzt (Hysterese 1,6/8,0, Kühlen +0,7). Ersetzt durch die echten Werte, siehe unten.
- Schrankprofil `geeicht` in `piager/sim/anlage.py`, an 5 Tagen Log (28.06.–03.07.2026, außen 20–36 °C) angepasst. Laufzeit je Tag 73/53/34/33 % gegen gemessen 73/54/45/40 %.
- Befund am echten Schrank: Beim Kühlen trocknet der Verdampfer die Luft auf etwa 32 %. Der Befeuchter darf erst 1 min nach dem Kompressor laufen und schafft dann 77 %. Die Feuchte pendelt deshalb dauernd zwischen etwa 31 und 78 %, im Mittel 57 % bei Soll 70 %. Das Original meldete dazu 315-mal `humidifier_failure` in 5 Tagen. Die Neufassung zeigt am geeichten Modell dasselbe Bild. Mit dieser Hardware ist 70 % bei 3 °C im Sommer nicht zu halten. Am echten Schrank prüfen:
  - Umluft beim Kühlen drosseln
  - Befeuchter näher an den Sensor oder kräftiger
  - Sollfeuchte senken
- Einstellungen, Admin und Benachrichtigungen per Digest-Anmeldung vollständig gelesen (nur lesend). SSH mit denselben Daten geht nicht.
  - Daraus eine 4.0.1-Datenbank gebaut (leere Vorlage `var/www/config/pi-ager.sqlite3` + Webwerte) und die Übernahme `migrate_sqlite` darüber laufen lassen. Damit ist die Übernahme gegen das 4.0.1-Schema geprüft.
  - Echte Werte: Hysterese 1,6/7,0, Kennlinie Kühlen 0,8 (2 °C) / 0,5 (ab 6 °C), Heizen −0,5, Befeuchter Hysterese 5, Kennlinie Versatz 5/4/3/−2/−3/−4 und Sperre 1/2/3/5/5/5 min, Entfeuchter 7/+2, Sättigung 93, Kompressorpause 30 s, Umluft 1440/0, Abluft 0/1440, UV 240/240 ab 01:30, Licht aus, Grenzen 0/35 °C, Abtauen 6 h, +5 K, Umluft.
  - Hardware: SHT3x (0x44) innen, MiThermometer `ATC_028A3B` außen, Fühler 1–3 MAVERICK, Fühler 4 leer, Nextion NX3224K028, Schalter: UV aus / Licht an bei offenem Schalter, Waagen kalibriert (90,4/770,7 und 89,5/735,0), aber nicht aktiv.
  - Reifetabellen dryaging1, dryaging2, Salami, SalamiM wie in der Vorlage (SalamiM zeilengleich geprüft).
  - Benachrichtigung: Mail (465), Telegram, MQTT (Broker im Heimnetz) aktiv, NFS-Sicherung aktiv. Das Mailpasswort steht im Klartext in der Datenbank.
- Korrigiert in der Übernahme: Mailpasswort im Klartext wird übernommen (bisher verworfen), Ja/Nein- und Minutenwerte mit richtigem Typ, Abtauen nach Zeit wie im Original an, Display an (das Original startet es immer), Kompressorpause ab 30 s erlaubt.
- Logik verglichen (Original-Quelltext 4.0.1 im Repo = laufende Version):
  - Relais/GPIO, aktiv LOW, Schalter mit UV/Licht, Ereignis Schalter ein/aus: gleich.
  - Fleischfühler: alle 19 Typen, Umrechnung, Mittelung gleich. Stromprüfung wie im Original nur mit Stromsensor an Fühler 4. **Am echten Schrank ist Fühler 4 leer, die Kühlrelais-Prüfung lief dort also nie**, obwohl sie eingeschaltet ist.
  - MiThermometer: Werbedaten pvvx custom wie im Original. Ausfall jetzt nach 120 s ohne Daten wie im Original (vorher 600 s).
  - Nextion: alle 61 Tasten, alle Anzeigefelder (Taupunkt ist auch im Original aus).
  - MQTT: gleiche Themen `<hostname>/status/...`. Fehlende Werte werden wie im Original nicht gesendet (vorher leerer Text).
  - Abtauen: gleiche Zieltemperatur (Soll + 5 K) und Umluft. Die Neufassung hält zusätzlich 15 min und lässt abtropfen.
  - Absichtlich anders: Heizen schaltet in Automatik schon am unteren Rand des Kühlbandes ab (Original erst bei 4,5 °C), und Lernen verschiebt die Schaltpunkte je Außentemperatur.
- Der Emulator läuft seit 16.12. mit diesen Werten, aber ohne Mail-, Telegram- und MQTT-Zugang und ohne NFS.
- SSH-Zugang seit 16.12. (Nutzer pi, sudo). Echte Datenbank kopiert und durch `migrate_sqlite` geschickt: gleiche Werte wie aus dem Web, zusätzlich **Feuchtekorrektur SHT3x +3,0 %** und **beide Waagen aktiv** (in der Weboberfläche nicht sichtbar). Mailpasswort ist in der DB Fernet-verschlüsselt und lässt sich mit `/home/pi/system_key.bin` entschlüsseln; die Übernahme auf dem Pi bekommt es also. Reifetabellen gleich der Vorlage.
- Installierter Code: jede Datei entspricht einem Upstream-Stand bis 21.12.2024 (keine lokalen Logikänderungen, nur `phpliteadmin.config.php`). Danach kamen upstream nur Sensortreiber und der Entfeuchter-Nachlauf (in der Neufassung vorhanden).
- Gerät: **Raspberry Pi Zero 2 W, armhf (32 Bit), 425 MB RAM** (286 MB frei bei laufendem Original), Debian 12, Python 3.11. Overlays i2c-gpio Bus 3 (17/27) mit SHT3x an 0x44, spi1-1cs cs 16, enable_uart + miniuart-bt, keine serielle Konsole. Pakete bleak 0.20, flask 2.2, gunicorn 20.1, serial 3.5 aus dem Repo verfügbar. Neufassung braucht im Emulator rund 90 MB.
- install.sh: `python3-rpi-lgpio` steht in Konflikt mit `python3-rpi.gpio` und hätte die Bibliothek des Originals entfernt (Rückweg kaputt). Jetzt bleibt eine vorhandene `python3-rpi.gpio`.

## Bekannte offene Punkte aus dem Modell
- 22 °C außen / 2 °C / 85 %: 125 Be-/Entfeuchtungswechsel in 72 h, Mittel −0,8 %. Ursache noch nicht untersucht (vermutlich Befeuchter-Versatz +9 % bei 2 °C gegen das Entfeuchtungsband).
- Winter 3/16/85 ohne Solltemperatur-Bezug (Schrankprofil „gut“): 98 Wechsel in 72 h, Feuchte 63 % im Band. Ursache: Nach jedem Heizen kühlt der Schrank ab, die relative Feuchte steigt bei gleicher Wassermenge, und der Befeuchter schießt auch temperaturbereinigt über; das Lernen endet an seiner Grenze (0,8 × Hysterese). Mit „beim Heizen“ 12 Wechsel, aber die gemessene Feuchte nur 33 % im Band. Der Pi-Ager meldet ab 24 Wechseln in 24 h „Feuchte pendelt“. Standard bleibt „aus“ wie im Original. Am echten Schrank klären, was besser ist.
- Die Grafiken zur Vereisung im Blog stammen aus einer älteren Rechnung (im Text so gekennzeichnet).
- Demo „Selbst simulieren“ (`demo/simulation.js`) bildet Schrankmodell und Schaltpunkte nach, ohne Lernen und Abtauen. Bei Änderungen an `piager/sim/anlage.py` oder den Schwellen mitziehen.
- Übersetzung: `piager/web/i18n/en.json` direkt pflegen. Fehlende Texte findet `python -m unittest piager.tests.test_sprache`.

## Erledigt seit 1.0
- Englische Oberfläche (1.1).
- Anleitungen Waage, Display, MiThermometer wie im Original; Display-Firmware des Originals im Paket (1.1).
- Alle übrigen Hilfetexte des Originals als Anleitungen in den Einstellungen: Telegram, Pushover, E-Mail, Ereignisse/Summer, Fleischfühler und Stromsensor, MQTT-Themen, NFS (1.2).
- Werkzeuge direkt in den Einstellungen: MiThermometer suchen/prüfen/Werbeformat/Firmware-Update (pvvx 5.9 im Paket), Waagen mit Tara und Kalibrieren, Nextion-Firmware mit Balken, Kamerasuche; neue Seite WLAN; Anleitungen Gotify und Monitor64; Licht-Automatik bei Schalter und Webcam-Bild; Diagramme mit Temperatur und Feuchte zusammen (zwei Achsen) und kompakter Zeitraumwahl samt Benutzerdefiniert und Endzeitpunkt (1.3, 16.12.).
- Waagen-Wizard, Display-Firmware mit Fortschritt und eigenem Uploader (nextion 3.0.0 defekt), Bluetooth-Geräteliste mit Übernehmen, Demo-Einstellungen gelten für die Simulation (1.3).
