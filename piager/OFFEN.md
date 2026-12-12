# Offen bis zur Inbetriebnahme am echten Pi-Ager

Stand 12.12.2026, Version 2026.12.6-MOD (nur Modell und Emulator getestet).

Der echte Pi-Ager bleibt vorerst aus. René schaltet ihn in einigen Tagen bis Monaten ein. Dann:

1. **Abgleich mit dem Original**
   - Laufende Originalversion auf dem Pi feststellen, auch Änderungen an Dateien gegenüber 4.1.3.
   - Prüfen, ob das Pi-Ager-Team inzwischen eine neuere Version veröffentlicht hat. Änderungen an Regelung, Sensoren, GPIO und Datenbank übernehmen bzw. abgleichen.
   - Einstellungen und Reifetabellen der echten Datenbank mit der Übernahme (`piager.settings.migrate_sqlite`) prüfen: Kennlinien, Sensortyp, MiThermometer-Name, Offsets.
   - Hardware prüfen: I²C-Overlay Bus 3 (GPIO 17/27), Relais aktiv LOW, USV-Eingänge, Schalter GPIO 22.
2. **Paket für die Neuinstallation bauen**
   - Version anheben, `python3 -m piager.werkzeuge.paket_bauen`, Tests grün, privates Release.
   - Installation neben dem Original (`--port 8080`). Die Sicherung macht der Installer.
3. **Erste Tage am echten Schrank**
   - Stundenmittel von Temperatur und Feuchte gegen den Sollwert prüfen.
   - Abtauerkennung beobachten (Kühlleistung, Anzahl Abtauvorgänge).
   - Bei Winterbetrieb `feuchte.auf_solltemperatur = heizen` erwägen.
   - Notbetrieb einmal testen: Sensor abziehen, nach 2 min muss die Kühlung takten.
   - Benachrichtigungen: Übernahme aus der alten DB prüfen (Mailpasswort per `/home/pi/system_key.bin`), je Kanal Testnachricht.
   - Kalibrierung: Bei Neuinstallation ohne Übernahme startet sie beim ersten Start automatisch (mit der Kennlinie 26–30 h, Schrank leer!). Unterbrechen ist jederzeit möglich, Bericht danach aufheben. Bei Übernahme aus dem Original von Hand unter System starten, wenn der Schrank leer ist; Stufenliste ggf. kürzen. Ergebnis prüfen (Nachlauf, Schwankung), dann übernehmen.
   - Gotify und Monitor64 einrichten (Freigabe René): Gotify-App „Pi-Ager“ anlegen, Monitor64-Prüfung Typ Push (Periode 10 min, Gruppe nach Wahl), Adresse/Token nur in den Pi-Ager-Einstellungen. Netzweg vom Pi zu Gotify und Monitor64 prüfen.

## Bekannte offene Punkte aus dem Modell
- 22 °C außen / 2 °C / 85 %: 125 Be-/Entfeuchtungswechsel in 72 h, Mittel −0,8 %. Ursache noch nicht untersucht (vermutlich Befeuchter-Versatz +9 % bei 2 °C gegen das Entfeuchtungsband).
- Winter 3/16/85 ohne Solltemperatur-Bezug: 170 Wechsel. Ursache: Befeuchter schießt im Modell auch temperaturbereinigt 4–6 % über, das Lernen endet an seiner Grenze (0,8 × Hysterese); größere Grenze = weniger Wechsel, aber trockener. Das Original hat rund 1600. Mit Bezug sind es 4.
- Die Grafiken zur Vereisung im Blog stammen aus einer älteren Rechnung.
