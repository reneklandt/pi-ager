# Offen bis zur Inbetriebnahme am echten Pi-Ager

Stand 12.12.2026, Version 4.1.3-mod 1.3 (Modell, Emulator und Testinstallation; Zubehör noch nicht an echter Hardware).

Der echte Pi-Ager bleibt vorerst aus. René schaltet ihn in einigen Tagen bis Monaten ein. Dann:

1. **Abgleich mit dem Original**
   - Laufende Originalversion auf dem Pi feststellen, auch Änderungen an Dateien gegenüber 4.1.3.
   - Prüfen, ob das Pi-Ager-Team inzwischen eine neuere Version veröffentlicht hat. Änderungen an Regelung, Sensoren, GPIO und Datenbank übernehmen bzw. abgleichen.
   - Einstellungen und Reifetabellen der echten Datenbank mit der Übernahme (`piager.settings.migrate_sqlite`) prüfen: Kennlinien, Sensortyp, MiThermometer-Name, Offsets.
   - Hardware prüfen: I²C-Overlay Bus 3 (GPIO 17/27), Relais aktiv LOW, USV-Eingänge, Schalter GPIO 22.
   - Zubehör prüfen, soweit vorhanden: Fleischfühler (`/dev/spidev1.0`, Werte gegen ein Thermometer), Stromsensor (Strom bei laufendem Kompressor > 1 A), Waagen (Waagen-Wizard mit 1 kg, danach muss die Anzeige ohne Tara stimmen), Nextion (mitgelieferte Firmware übertragen – **der eigene Uploader ist nur gegen ein nachgebildetes Display getestet**, Balken muss bis 100 % laufen und das Display neu starten; Seiten, Tasten, Licht), MiThermometer (System → Zubehör → „Geräte suchen“, Übernehmen; Werbeformat custom oder BTHome), MQTT, Webcam.
   - Frischer Raspi: Boot-Block in `config.txt` und serielle Konsole aus `cmdline.txt` – nur am echten Pi testbar.
2. **Paket für die Neuinstallation bauen**
   - Version anheben (4.1.3-mod-1.x), `python3 -m piager.werkzeuge.paket_bauen`, Tests grün, privates Release mit tar.gz und SHA256SUMS. Auf dem Pi Lese-Token eintragen, dann geht das Update online.
   - Installation neben dem Original (`--port 8080`). Die Sicherung macht der Installer.
3. **Erste Tage am echten Schrank**
   - Stundenmittel von Temperatur und Feuchte gegen den Sollwert prüfen.
   - Abtauerkennung beobachten (Kühlleistung, Anzahl Abtauvorgänge).
   - Bei Winterbetrieb `feuchte.auf_solltemperatur = heizen` erwägen.
   - Notbetrieb einmal testen: Sensor abziehen, nach 2 min muss die Kühlung takten.
   - Benachrichtigungen: Übernahme aus der alten DB prüfen (Mailpasswort per `/home/pi/system_key.bin`), je Kanal Testnachricht.
   - Kalibrierung: Bei Neuinstallation ohne Übernahme startet sie beim ersten Start automatisch (mit der Kennlinie 26–34 h, Schrank leer!). Unterbrechen ist jederzeit möglich, Bericht danach aufheben. Bei Übernahme aus dem Original von Hand unter System starten, wenn der Schrank leer ist; Stufenliste ggf. kürzen. Ergebnis prüfen (Nachlauf, Schwankung), dann übernehmen.
   - Gotify und Monitor64 einrichten (Freigabe René): Gotify-App „Pi-Ager“ anlegen, Monitor64-Prüfung Typ Push (Periode 10 min, Gruppe nach Wahl), Adresse/Token nur in den Pi-Ager-Einstellungen. Netzweg vom Pi zu Gotify und Monitor64 prüfen.

4. **Repo öffentlich machen (Entscheidung René 12.12.2026: erst nach dem finalen Live-Test)**
   - Vorher den Verlauf bereinigen: 7 Commits auf `neu` tragen als Autor oder Committer `root@<interner Rechnername>` (7387bb8b, 7605814b, 763d9fba, 90436997, c0dc3eb0, cc4813e4, f9474ac0). Mit `git filter-repo --mailmap` auf `reneklandt <141825760+reneklandt@users.noreply.github.com>` umschreiben, danach Force-Push auf `privat/neu` (Freigabe René, Sicherung des alten Stands als Bundle vorher). Danach ändern sich alle Commit-Kennungen ab dem ersten betroffenen Commit, der Release-Tag muss neu gesetzt werden.
   - Interne Notizen entfernen oder neutral fassen: dieser Abschnitt 3 (Gotify/Monitor64 mit Netzweg im Heimnetz), `LOKAL.md` („Dieses Repository ist privat“), Emulator-README (Pfade).
   - Code, Hilfetexte, Demo und Verlauf sind sonst geprüft (12.12.2026): keine internen Adressen, keine Zugangsdaten. Beispieladressen sind 192.168.x.y.
   - Danach braucht das Online-Update keinen Lese-Token mehr. Hilfetext „Zugangsschlüssel (Token)“ und INSTALLATION.md entsprechend kürzen.
   - Im Blog den Hinweis „privates Projekt“ durch den Link aufs Repo ersetzen.

## Abgleich mit dem laufenden Original (16.12.2026)
- Auf dem echten Pi läuft **4.0.1 build 211224**, nicht 4.1.3. Die Übernahme der Datenbank (`migrate_sqlite`) ist auf 4.1.3 ausgelegt und muss gegen das Schema von 4.0.1 geprüft werden.
- Einstellungen laut Statusseite:
  - Soll 3,0 °C / 70 %
  - Kühlen ein 4,5 / aus 2,9 °C, Heizen ein −1,0 / aus 6,0 °C
  - Befeuchter ein 72,3 / aus 77,3 %, 1 min nach Kühlen
  - Umluft dauernd, Abluft aus, UV 240/240 min, Licht aus
  - Abtauen fest alle 6 h, Dauer 15–25 min
  - SHT3x innen, MiThermometer außen
- In der Neufassung abgebildet als: Modus 3, Hysterese 1,6/8,0, Kennlinie Kühlen +0,7, Befeuchter-Hysterese 5 mit Versatz +4,8 und 1 min Sperre, Abtau-Zyklus 6 h.
- Schrankprofil `geeicht` in `piager/sim/anlage.py`, an 5 Tagen Log (28.06.–03.07.2026, außen 20–36 °C) angepasst. Laufzeit je Tag 73/53/34/33 % gegen gemessen 73/54/45/40 %.
- Befund am echten Schrank: Beim Kühlen trocknet der Verdampfer die Luft auf etwa 32 %. Der Befeuchter darf erst 1 min nach dem Kompressor laufen und schafft dann 77 %. Die Feuchte pendelt deshalb dauernd zwischen etwa 31 und 78 %, im Mittel 57 % bei Soll 70 %. Das Original meldete dazu 315-mal `humidifier_failure` in 5 Tagen. Die Neufassung zeigt am geeichten Modell dasselbe Bild. Mit dieser Hardware ist 70 % bei 3 °C im Sommer nicht zu halten. Am echten Schrank prüfen:
  - Umluft beim Kühlen drosseln
  - Befeuchter näher an den Sensor oder kräftiger
  - Sollfeuchte senken
- Die Einstellungsseite des Originals braucht eine Anmeldung, sie ist noch nicht gelesen. Ebenso fehlen Kennlinien, Offsets und der Name des MiThermometers.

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
- Waagen-Wizard, Display-Firmware mit Fortschritt und eigenem Uploader (nextion 3.0.0 defekt), Bluetooth-Geräteliste mit Übernehmen, Demo-Einstellungen gelten für die Simulation (1.3).
