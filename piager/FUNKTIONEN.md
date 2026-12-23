# Funktionsabgleich Original (Pi-Ager 4.1.3) → Neufassung

Grundsatz: Alle Funktionen des Originals bleiben erhalten. Neues kommt nur dazu. Die Spalte „Quelle“ nennt den
Schlüssel oder die Tabelle im Original. Alles davon übernimmt `python3 -m piager.settings.migrate_sqlite` aus der alten
Datenbank.

Stand: Version 4.1.3-mod 1.8.14 (alle Funktionen des Originals, Oberfläche Deutsch und Englisch). ✔ = umgesetzt, ◐ = teilweise, ○ = folgt. „Hardware offen“ = nach dem Original nachgebaut und im Modell getestet, am echten Pi-Ager noch zu prüfen.

## Regelung

| Funktion im Original | Quelle | Neufassung | Stand |
|---|---|---|---|
| Betriebsarten 0–4 (Kühlen … Automatik mit Be- und Entfeuchten) | `modus` | `betrieb.modus`, unverändert | ✔ |
| Kühl-/Heizhysterese, Kompressorpause | `cooling_hysteresis`, `heating_hysteresis`, `delay_cooler` | `temperatur.*`; neu: lernende Schaltpunkte, Hauptrichtung nach Außentemperatur, Mindestlaufzeit, Wechselsperre | ✔ |
| Versatz Kühlen/Heizen je Solltemperatur (Kennlinie, linear) | `temperature_control_params` | `temperatur.kennlinie`, verschiebt wie im Original beide Schaltpunkte | ✔ |
| Befeuchter: Hysterese, Versatz, Sperre nach Kühlen je Solltemperatur | `humidifier_hysteresis`, `humidifier_params` | `feuchte.hysterese_befeuchten`, `feuchte.kennlinie_befeuchter` | ✔ |
| Entfeuchtung: Hysterese, Versatz, Sperre je Solltemperatur | `dehumidifier_hysteresis`, `dehumidifier_params` | `feuchte.hysterese_entfeuchten`, `feuchte.kennlinie_entfeuchter`; getrennte Bänder wie im Original, bei Überlappung hat das näher am Soll liegende Band Vorrang | ✔ |
| Entfeuchten mit Abluft / Abluft+Entfeuchter / Entfeuchter, Nachlauf | `dehumidifier_modus`, `dehumidifier_turn_off_delay` | `feuchte.entfeuchten_mit`, neu zusätzlich „nichts davon vorhanden“ | ✔ |
| Taupunktprüfung (Abluft aus bei feuchterer Außenluft, Hysterese) | `dewpoint_check`, `humidity_check_hysteresis` | `feuchte.abs_feuchte_pruefen`, `feuchte.abs_feuchte_hysterese` | ✔ |
| Maximal erreichbare Feuchte (Sättigung) | `saturation_point` | `feuchte.saettigung`, neu: automatische Messung | ✔ |
| Umluft/Abluft nach Zeit, Umluft läuft mit Kühlen/Heizen/Befeuchten | `circulation_air_*`, `exhaust_air_*` | `luft.*` (Minuten statt Sekunden); neu `luft.umluft_modus = dauernd`: Umluft ununterbrochen, solange die Regelung läuft, auch beim Abtauen | ✔ |
| Umluft während UV | `uv_check` | `luft.uv_umluft` | ✔ |
| Licht und UV nach Zyklus oder Uhrzeit | `light_*`, `uv_*` | `licht.*` | ✔ |
| Licht per Hand (10 min) | `status_light_manual` | Befehl `licht`/`uv` mit Minuten | ✔ |
| Schalter an GPIO 22 steuert UV aus / Licht an | `switch_control_uv_light`, `switch_control_light` | `licht.schalter_uv`, `licht.schalter_licht`; neu: „Tür offen“ sperrt Lernen und Abtauerkennung | ✔ |
| Abtauen nach Zeit: Heizung an, Kompressor aus, bis Soll + x, nur unter Grenze, Umluft wählbar | `config_defrost` | `abtauen.zyklus*`, `temperatur`, `grenze`, `umluft`. Neu: Abtauen bei nachlassender Kühlleistung oder Dauerlauf, Temperatur halten, Abtropfzeit, Höchstdauer | ✔ |
| Reifetabellen mit Start ab Schritt/Stunde, Fortschritt übersteht Neustart | `agingtable_*` | Dateien in `/etc/pi-ager/reifetabellen/`, Fortschritt in `/var/lib/pi-ager` | ✔ |
| Meldung bei Abweichung von der Reifetabelle | `failure_temperature_delta`, `failure_humidity_delta` | `grenzen.tabelle_abweichung_*` | ✔ |
| Grenzwerte innen mit Hysterese, gleitender Mittelwert | `internal_temperature_*`, `temp_avg_maxlen` | `grenzen.*`, `sensoren.mittelung` | ✔ |
| Befeuchterüberwachung | `*_monitoring_humidifier` | `grenzen.befeuchter_*` | ✔ |
| USV: Netzausfall, Akku leer, Herunterfahren | GPIO 26/11, `shutdown_on_batlow`, `bat_low_count_max` | Meldungen, `grenzen.akku_abschalten`; wie im Original erst nach 3 gleichen Messungen. Neu: `grenzen.netzausfall_aus` (Standard an) schaltet bei Netzausfall alle Relais ab, Kompressorpause ab Netzwiederkehr; nur wenn das Netzsignal seit dem Start schon einmal ok war, höchstens 6 h | ✔ |
| Sensoren: DHT11/22, SHT75, SHT85, SHT3x(-mod), AHT1x(-mod), AHT2x, AHT30, SHT4x A/B/C, MiThermometer | `sensortype`, `secondsensortype` | `sensoren.innen/aussen`; I²C wie im Original auf Bus 3 (GPIO 17/27); MiThermometer über eigenen Dienst `piager-mi` (bleak, pvvx/ATC1441), Name aus `atc_device_name` | ✔ |
| Feuchtekorrektur je Sensor | `humidity_offset` | `sensoren.feuchte_versatz_innen/aussen` | ✔ |
| Betriebsstundenzähler UV und Pi-Ager | `time_meter` | `/var/lib/pi-ager/betriebsstunden.json`, neu für alle Relais, Zurücksetzen unter System, Wartungsmeldung UV (`grenzen.uv_wartung_stunden`, Standard 5000 h) | ✔ |
| Messwertverlauf | `all_sensors` | `/var/lib/pi-ager/verlauf.sqlite3`, Diagramme mit Schaltspuren, CSV-Export | ✔ |
| Relais-/Summer-Test | Admin-Seite | Befehl `relaistest`, Summer quittieren | ✔ |

## Zubehör und System

| Funktion im Original | Neufassung | Stand |
|---|---|---|
| Waagen (HX711, Kalibrierung, Tara, Assistent) | Waage 1 GPIO 5/6, Waage 2 GPIO 10/9, Bit-Bang und Filter wie im Original (Ausreißer weg, 1 σ), Tara und Kalibrier-Assistent unter System → Zubehör, Startgewicht → Gewichtsverlust %, Verlauf und Diagramm; Übernahme von Referenz, Nullpunkt, Startgewicht | ✔ (Hardware offen) |
| Fleischfühler (MCP3204, 19 Fühlertypen) | SPI1 wie im Original, 17 Thermometertypen mit den Steinhart-Hart-Werten des Originals, Übersicht, Diagramm, CSV, MQTT | ✔ (Hardware offen) |
| Kompressor-Stromüberwachung (LEM-Stromsensor an Fühler 4) | LEM HO 6-P AC/DC, Meldungen „Kühlung läuft nicht“ / „Kompressor läuft, obwohl aus“ nach drei gleichen Schaltzuständen, Schwelle und Wiederholung wie im Original | ✔ (Hardware offen) |
| Nextion-Display und Firmware-Upload | eigener Dienst `piager-nextion`, Seiten und Tasten wie im Original (beide Themen), Licht 10 min, Start/Stopp, Sollwerte (nicht bei laufender Reifetabelle), Firmware (.tft) unter System → Zubehör | ✔ (Hardware offen) |
| Messenger: E-Mail, Pushover, Telegram, Alarmmuster am Summer; Ereignisse und Ausnahmen einzeln schaltbar | Einstellungen → Benachrichtigungen: je Ereignis E-Mail/Pushover/Telegram und Summer (aus, kurz, lang wie im Original, neu „bis quittiert“), auch beim Ende eines Ereignisses; Testknopf je Kanal; Versand im Hintergrund; Übernahme aus der alten DB inkl. Mailpasswort (Fernet-Schlüssel des Originals). Kühler-Ausfall (`cooler_turned_*_failure`) und `GPIO_status_changed` („Schaltzustand geändert“, Standard aus) seit 4.1.3-mod 1.0 | ✔ |
| MQTT | alle 5 s, Themen und Werte wie im Original, Broker/Port/Benutzer/Passwort übernommen; neu: Home Assistant richtet Werte und Webcam-Bild von selbst ein (Autodiscovery) | ✔ |
| NFS-Sicherung | täglich zur Uhrzeit (Timer), Datensicherung und optional SD-Abbild wie das Original, Rotation, „Jetzt sichern“; nicht während einer Reifetabelle (Abbild); neu: verschlüsselt mit dem Passwort der Weboberfläche (AES-256), Entschlüsseln in der Weboberfläche; Download der Sicherungen vom Pi und ZIP-Export nur mit Passwort (Download verschlüsselt), Sitzungsschlüssel in keiner Sicherung; Einstellungen, Stand, „Jetzt auf NAS sichern“ und Entschlüsseln an einer Stelle (Einstellungen → Sicherung auf NAS) | ✔ |
| Webcam | `fswebcam`, Bild beim Aufruf auf Übersicht und System; neu: letztes Bild bleibt stehen, „Neues Bild“ nimmt auf, Antippen vergrößert (mit Zurück) | ✔ |
| Diagramme, Logs, Admin (Neustart, Herunterfahren, Passwort, Systemdetails) | Diagramme, CSV, System → Protokoll (Meldungen, Schaltvorgänge der Relais wie logfile.txt, journalctl), Neustart/Herunterfahren mit Datensicherung, Systemdetails, Systemlast (CPU, RAM und Last als Verlauf bis 24 h, Prozesse mit der meisten Last). WLAN-Einrichtung (Einstellungen → WLAN) und Hotspot „pi-ager“ (aus / nur ohne WLAN / dauerhaft, Kanal folgt dem Heimnetz); übrige Netzwerkeinstellungen beim Betriebssystem | ✔ |
| Licht/UV von Hand ein/aus | Einstellungen → Betrieb und → Licht und UV: an für Zeit, aus, zurück zur Einstellung; neu Licht „dauerhaft an“ als Einstellung (`licht.licht_modus = an`), Schaltzustand live | ✔ |
| Update, Datensicherung | neu: **Online-Update** aus den GitHub-Releases (Suchen, Installieren, SHA256-Prüfung, Token für private Projekte), Datei-Upload oder `piager-update`, Sicherung vor jedem Update, automatischer Rückweg; eine Karte „Datensicherung“ mit einem Knopf (Pi und ggf. NAS) | ✔ |
| Statistiktabellen leeren | Verlauf wird automatisch gekürzt (`system.verlauf_tage`) | ✔ |
| phpLiteAdmin | System → Datenbank: Messwerte blättern, ändern und löschen, Einstellungen einzeln ändern (mit Prüfung), Laufzeitdaten lesen, SQL nur lesend | ✔ |
| Sprachen | Deutsch und Englisch (Einstellungen → System → Sprache, sonst nach Browser) | ✔ |
| Debug: Messintervall, Reifetabellenstunde in Sekunden | `PIAGER_TEMPO` (Zeitraffer) und Simulation | ✔ |

## Bewusste Abweichungen

- Kühlen und Befeuchten (ebenso Kühlen/Heizen, Be-/Entfeuchten) laufen nie gleichzeitig: harte Verriegelung direkt vor den Relais, unabhängig von allen Einstellungen. Das Original sperrt den Befeuchter ebenfalls, solange gekühlt wird (auch bei Verzögerung 0). Die Neufassung prüft es zusätzlich ein zweites Mal direkt vor den Relais.
- Standardwerte sind die im Betrieb erprobten Werte des Originals (Kennlinien, Hysteresen, Sättigung 93 %, Umluft dauernd). Ausnahme: Mindestpause Kompressor 300 s statt 60 s (Kompressorschutz).
- Start/Stopp und Reifetabellen nur unter Einstellungen → Betrieb (mit Rückfrage), damit während einer Reifung nichts aus Versehen geändert wird.
- Fehler im Regelzyklus schalten alle Relais aus (Notaus) und die Regler merken sich das, damit der Kompressor danach trotzdem seine Mindestpause einhält. Schreibfehler (SD-Karte voll oder defekt) erzeugen die Meldung „Speicher“, die Regelung läuft weiter.
- Notbetrieb bei Ausfall des Schranksensors (`grenzen.notbetrieb`, Standard an): Nach 2 min ohne Werte kühlt der Pi-Ager im 20-min-Takt mit dem Laufzeitanteil der letzten 6 h (10–60 %) weiter. Heizung und Feuchte bleiben aus. Ohne Kühl-Vorgeschichte bleibt alles aus wie im Original.
- Abluft nach Zeit pausiert, solange der Befeuchter läuft oder die Außenluft absolut feuchter ist (`luft.abluft_zeit_pruefen`, Standard an; aus = wie im Original).
- Feuchte auf Solltemperatur beziehen (`feuchte.auf_solltemperatur`, Standard aus wie im Original): Mit „beim Heizen“ regelt der Pi-Ager im Heizbetrieb bei mind. 3 °C kälterer Umgebung die Feuchte, die bei Solltemperatur herrschen würde. Beim Kühlen gilt immer die gemessene Feuchte, denn der Verdampfer entfeuchtet wirklich. Modell 3/16/85 (Schrankprofil „gut“): 12 statt 98 Be-/Entfeuchtungswechsel in 72 h; dafür liegt die gemessene Feuchte nur 33 statt 63 % der Zeit im Sollband, weil sie nach jedem Heizen ansteigt. Ohne die Einstellung meldet der Pi-Ager ab 24 Wechseln in 24 h beim Heizen „Feuchte pendelt“ und empfiehlt sie. In Übergangslagen (12/12) bringt es nichts, daher nicht Standard.
- Lernen des Befeuchter-Nachlaufs korrigiert: Das Lernziel hing im Modus 4 vom eigenen Gelernten ab (Rückkopplung bis an den Anschlag), und Feuchteanstieg durch Abkühlen zählte als Nachlauf. Jetzt temperaturbereinigt, Bezug ohne Gelerntes, je Stufe der Solltemperatur (5 °C).
- Übersicht: große Werte innen und außen sind der Mittelwert der letzten Stunde (wie die Anzeige gekaufter Reifeschränke), darunter der aktuelle Messwert. Die Regelung arbeitet mit dem aktuellen Messwert.
 (Forum: Momentanwerte pendeln mit den Hysteresen; das Original zeigt im Monitor einen Mittelwert über 40–50 min).
- Benachrichtigungen zusätzlich über **Gotify** (eigener Server, App-Token im Kopf `X-Gotify-Key`, Priorität 8 Störung / 5 behoben / 4 Hinweis) und **Monitor64** (Push-Prüfung: `down` mit Text, solange eine angekreuzte Störung besteht, sonst `up`; Herzschlag Standard 5 min, damit Monitor64 auch einen ausgefallenen Pi bemerkt). Beide sind für die wichtigen Störungen vorbelegt und wirken erst mit Adresse/Token. Hinweis-Ereignisse ohne Ende (gestartet, Schalter, Abtauen, Reifetabelle) ändern den Monitor64-Zustand nicht.
- Umluft beim Kühlen optional verzögert (`luft.umluft_verzoegerung_kuehlen`, Standard 0 = wie im Original), damit Restwasser am noch warmen Verdampfer nicht sofort als Feuchtespitze in den Schrank geblasen wird (Forum-Wunsch, Kühlschränke mit dynamischer Kühlung).

- Die Kennlinien-Versätze sind Startwerte; das Lernen gleicht ab, was sie nicht treffen (auch nach außen).
- Außerhalb der Stützpunkte gilt der Randwert. Das Original rechnet die Gerade weiter und kam bei 0 °C Soll auf über
  10 % Befeuchterversatz.
- Abtauen nach Zeit ist optional und zunächst aus, auch nach der Übernahme aus der alten Datenbank (Hinweis in den
  Übernahme-Meldungen). Abgetaut wird automatisch bei nachlassender Kühlleistung (Standard ab 20 %) oder Dauerlauf.
- Abtauen endet im Original sofort bei Soll + x. Im Schrankmodell bleibt dabei ein großer Teil des Eises am Verdampfer.
  Neu wird die Abtautemperatur gehalten, Standard 15 min. Mit `halten = 0` verhält es sich wie im Original.
- Benachrichtigungskanäle ohne Zugangsdaten (z. B. vorbelegtes Gotify ohne Server) bleiben still, statt bei jedem Ereignis eine Warnung zu protokollieren.
- Neu **Schrank kalibrieren** (System → Schrank kalibrieren, Einstellungen → Kalibrierung): Der Pi-Ager fährt nacheinander die Temperaturstufen an (seit 2026.12.6 Standard wie die Kennlinie des Originals, 22, 18, 14, 10, 6, 2 °C; wahlweise eigene Liste), hält jede für einige Takte (Standard 3) und misst je Stufe Anfahrzeit, Nachlauf nach Aus und Ein, die tatsächliche Schwankung, Lauf- und Pausenzeiten, Kühl-/Heizrate, Feuchteänderung je Takt und den Befeuchter-Nachlauf; zum Schluss einen Heiztest. Gehalten wird mit dem Gerät, das die Außentemperatur verlangt (Heizung, wenn außen kälter als Stufe − 1 °C), ein Wechsel höchstens einmal je Stufe. Höchstdauer je Abschnitt (Standard 240 min). Das Ergebnis wird als Startwert der lernenden Schaltpunkte übernommen (auf ±0,8 × Hysterese begrenzt), der vorige Stand bleibt zum Rückgängigmachen erhalten. Beim ersten Start einer Neuinstallation läuft sie einmal automatisch, nicht bei Übernahme aus dem Original (dann hängt vermutlich schon Fleisch im Schrank). Dauer im Modell rund 18 h für 4 Stufen. Kühlen und Heizen bzw. Befeuchten laufen auch dabei nie gleichzeitig. Tür offen wird nicht gewertet.
- Neu **Layout** (Einstellungen → System → Layout): Automatisch (hell/dunkel nach Gerät), Original (Farben und Reiter wie Pi-Ager 4.1.3), Weiß, Dunkel, Warm. Zusätzlich im Fuß jeder Seite eine Auswahl nur für dieses Gerät (Cookie).
- Kalibrierung seit 2026.12.6: **unterbrechen und fortsetzen** (Knopf; Stopp der Regelung, Sensorausfall und Neustart unterbrechen ebenfalls, nach Sensorausfall und Neustart geht es von selbst weiter). Während der Pause regelt der Pi-Ager normal, fertige Temperaturen bleiben erhalten (`/var/lib/pi-ager/kalibrierung_lauf.json`), die angefangene wird wiederholt. **Protokoll** jedes Schritts live unter System, **Bericht** als Text (Tabelle + Protokoll) und Tabelle als CSV zum Herunterladen. Ist das Ziel beim Anfahren absehbar erreichbar, verlängert sich das Zeitlimit bis zum Doppelten. Dauer im Modell 26–34 h.
- Neu **Über** (Fuß jeder Seite): Verweis auf das Original, das Thema im Grillsportverein und die Ersteller (GitHub und Forum), Lizenz.
- Versionsnummer seit 4.1.3-mod 1.0: Stand des Originals + „-mod“ + eigene Zählung. Die Entwicklungsstände 2026.12.x-MOD gelten beim Online-Update als älter.
- Seit 4.1.3-mod 1.4 (erste Installation am echten Pi-Ager, 18.12.2026):
  - **Batterie des MiThermometers** neben „Außen“ in der Übersicht (Spannung und %), rot und Meldung „Batterie Außensensor“ unter 2,3 V bzw. 10 % (neu, im Original nicht angezeigt).
  - **System → Protokoll** mit Auswahl (Meldungen, Relais-Schaltvorgänge mit Soll/Ist und allen Relaisständen, Dienste) und Zeitspanne wie im Original, Meldungen dauerhaft gespeichert; Übersicht zeigt höchstens 10 Meldungen.
  - Übersicht: Knopf „Licht 20 s“ (höchstens 20 s, zweiter Klick schaltet sofort aus) statt „Licht 10 min“. „Webcam: Licht beim Bild“ wirkt in jedem Lichtmodus, das Kurzlicht der Webcam ist vom Knopf getrennt.
  - Webcam: letztes Bild dauerhaft mit Aufnahmezeit, Großansicht mit „← Zurück“ (auch Esc und Zurück-Taste des Handys). Sicherung: nur noch ein Punkt „Datensicherung“.
- Seit 4.1.3-mod 1.4.1: Sicherungen auf dem Pi einzeln löschen, nur die letzten 5 bleiben; bestehende Störungen werden nach einem Neustart nicht erneut gemeldet.
- Seit 4.1.3-mod 1.4.2: Die Temperaturregelung merkt sich einen laufenden Kühl- oder Heizzyklus über einen Neustart des Regeldienstes (Update): Kompressorpause wird eingehalten, der Zyklus läuft danach weiter, die laufende Lernmessung geht nicht verloren.
- Seit 4.1.3-mod 1.4.3: Übersicht zeigt den Durchschnitt über einstellbare Stunden (Standard 3 h statt 1 h, nach einem Neustart sofort aus dem Verlauf), ein vom Regelbereich abweichender Durchschnitt blinkt langsam; in der Regeltabelle steht der aktuelle Wert zwischen Ein und Aus.
- Seit 4.1.3-mod 1.5: Temperaturautomatik lernt bei großem Fehler (ab 0,5 K) bis 0,3 K je Intervall; Gelerntes steht in der Regeltabelle; Kompressor-Statistik (24 h: Laufzeitanteil, Zyklen, letzter Lauf, Pause) in der Übersicht und per MQTT; Feuchte bei „Kühlen“ als „nicht geregelt“ gekennzeichnet; MQTT zusätzlich Durchschnittswerte; Display zeigt wahlweise den Durchschnitt, blinkt bei Abweichung oder Störung rot, Helligkeit tags/nachts und Abschaltzeit einstellbar.
- Seit 4.1.3-mod 1.5.1: Versionsgeschichte (piager/CHANGELOG.md, englisch CHANGELOG.en.md) in der Software unter System → Update, auf „Über“ und über die Versionsnummer in der Fußzeile; Release-Hinweise formatiert.
  - Frisches Raspberry Pi OS: `i2c-dev` wird geladen, Einstellungen lassen sich nach der Installation speichern, ein fehlender Sensorbus legt die Regelung nicht mehr lahm, NFS erst Version 4.
- Seit 4.1.3-mod 1.3:
  - **Waagen-Wizard** (`/system/waage`) wie Original scale_wizzard.php: Waage wählen → leer messen → Gewicht eingeben → Ergebnis mit Anzeige und Referenzwert, Schrittanzeige, Seite aktualisiert sich selbst.
  - **Display-Firmware** mit eigenem Uploader (`piager/werkzeuge/nextion_flash.py`, Nextion-Upload-Protokoll v1.1, pyserial): Fortschritt in Prozent als Balken wie im Original, Typwahl direkt neben dem Knopf, Abbruch, wenn das Display ein anderes Modell meldet. Das pip-Paket „nextion“ 3.0.0 bricht beim Upload mit TypeError ab und meldet trotzdem Erfolg; es wird nicht mehr installiert.
  - **Bluetooth-Geräte suchen** (Einstellungen → Sensoren): Liste aller Geräte mit Namen, MiThermometer mit Werten, Xiaomi mit Werksfirmware markiert, „Übernehmen“ trägt den Sensor ein (neu, im Original nur Kommandozeile).
  - **Demo:** Sollwerte und Hysteresen aus den Demo-Einstellungen und dem Sollwert-Dialog gelten sofort für „Selbst simulieren“; Eingaben werden beim Tippen gerechnet und im Browser gemerkt.
- Seit 4.1.3-mod 1.2:
  - **Alle übrigen Anleitungen aus den Hilfetexten des Originals:** Telegram-Bot, Pushover und E-Mail einrichten, Ereignisse und Summer (Benachrichtigungen), Fleischfühler und Stromsensor LEM HO 6-P/SP33 mit 3 Windungen und Platinenversionen (Fleischfühler und Strom), MQTT-Themen (Anbindung), NFS-Freigabe vorbereiten (Sicherung).
- Seit 4.1.3-mod 1.1:
  - **Englische Oberfläche** (Einstellungen → System → Sprache: wie im Browser, Deutsch, English; zusätzlich unten auf jeder Seite nur für dieses Gerät). Übersetzt werden Seiten, Hilfetexte, Meldungen der Oberfläche und, wenn die Sprache fest auf English steht, die Benachrichtigungen. Die Sprache des Originals (`language`) wird übernommen.
  - **Anleitungen** auf den Seiten Waagen, Nextion-Display und Sensoren unter Einstellungen, wie die Hilfetexte des Originals: Waage kalibrieren, Nextion-Display anschließen und Firmware übertragen, Xiaomi MiThermometer flashen und einrichten.
  - **Display-Firmware des Originals** für alle sechs Typen im Paket (`piager/display/<Typ>.tft`, aus `var/www/nextion/<Typ>/pi-ager.tft`). „Firmware übertragen“ nimmt die zum eingestellten Typ. Eigene Firmware als .tft oder wie im Original als .zip mit pi-ager.tft. Die Regelung läuft währenddessen weiter.
  - **MiThermometer** zusätzlich mit BTHome v2 (unverschlüsselt, Service-Data 0xFCD2), das neuere pvvx-Firmware ab Werk sendet.
  - **Waage:** Nach dem Kalibrieren wird der Nullpunkt aus der Leermessung auf den neuen Referenzwert umgerechnet und die Waage misst sofort weiter. Vorher zeigte sie bis zum nächsten Tara falsch an und blieb nach „fertig“ stehen.
  - Hinweis **„Feuchte pendelt“**: Wechseln Befeuchter und Entfeuchtung beim Heizen 24-mal in 24 h, empfiehlt der Pi-Ager „Feuchte auf Solltemperatur beziehen: beim Heizen“.
