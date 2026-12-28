# Versionsgeschichte der Neufassung

Neueste Version zuerst. Die Versionsnummer beruht auf Pi-Ager 4.1.3 des Pi-Ager-Teams, „mod“ steht für diese Neufassung.

## 4.1.3-mod 1.8.15 (28.12.2026)
- Neu: Vorbereitung für ein fertiges SD-Karten-Image. Der Pi-Ager startet damit ohne Installation und öffnet sofort sein eigenes WLAN
- Neu: Das Image erkennt ein angeschlossenes Nextion-Display selbst, überträgt die passende Firmware und schaltet das Display ein. Ohne Display versucht es das bei jedem Einschalten erneut. Andere Displays werden nicht beschrieben
- Neu: Heimnetz, Kennwörter, Rechnername und SSH lassen sich vor dem ersten Start in der Datei `pi-ager.txt` auf der SD-Karte eintragen. Kennwörter löscht der Pi-Ager danach aus der Datei
- Bestehende Installationen ändern sich nicht

## 4.1.3-mod 1.8.14 (23.12.2026)
- Betrieb steuern: Läuft die Regelung, ist „Regelung starten“ ausgegraut. Ist sie aus, ist „Regelung stoppen“ ausgegraut. Bisher waren immer beide Knöpfe anklickbar. Meldet sich der Regeldienst nicht, bleiben beide bedienbar

## 4.1.3-mod 1.8.13 (23.12.2026)
- Regelung: Wechselt die Außentemperatur in einen Bereich, für den noch nichts gelernt ist, gelten die Werte des nächstgelegenen Bereichs. Bisher fing die Regelung dort bei null an, der Kompressor schaltete zu spät ein und aus, und die Temperatur schwankte stärker

## 4.1.3-mod 1.8.12 (23.12.2026)
- Schrank-Kalibrierung: Die Startwerte berücksichtigen jetzt den „Versatz nach Solltemperatur“ (Kennlinie). Er verschiebt die Schaltpunkte schon um einen festen Betrag, das wurde bisher nicht abgezogen. Nach einer Kalibrierung schaltete der Kompressor deshalb zunächst zu spät ein, bis die Regelung das wieder herausgelernt hatte
- Schrank-Kalibrierung: Der Befeuchtertest wartet, bis die Feuchte ruhig ist, und zieht einen restlichen Anstieg ab. Der Kompressor trocknet den Schrank stark, danach steigt die Feuchte von selbst wieder; das zählte bisher als Nachlauf des Befeuchters
- Schrank-Kalibrierung: Die Schwankung in der Tabelle zählt erst ab dem ersten gewerteten Takt, das Absinken nach dem Anfahren ist nicht mehr enthalten

## 4.1.3-mod 1.8.11 (22.12.2026)
- Sensoren: In der Liste der gefundenen Bluetooth-Geräte war der Knopf „Firmware und Einstellung“ seit 1.8.3 rechts abgeschnitten. Die Knöpfe stehen jetzt unter dem jeweiligen MiThermometer, auch am Handy
- MiThermometer: Ist die Firmware schon aktuell, bleibt der Knopf zum Flashen sichtbar, ausgegraut mit „Firmware ist aktuell“, statt zu verschwinden

## 4.1.3-mod 1.8.10 (22.12.2026)
- Schrank-Kalibrierung: Die Reihenfolge richtet sich nach der Außentemperatur. Ist es außen kälter als bei den meisten Temperaturen, wird von kalt nach warm gemessen. Die Temperaturen nahe am Betrieb kommen so zuerst, und was die Heizung nicht schafft, steht am Ende statt am Anfang. Ist es außen warm oder gibt es keinen Außensensor, bleibt es bei warm nach kalt
- Schrank-Kalibrierung: Von kalt nach warm entfällt der Heiztest am Schluss, wenn der Nachlauf der Heizung schon beim Halten gemessen wurde

## 4.1.3-mod 1.8.9 (22.12.2026)
- Schrank-Kalibrierung: Der Nachlauf vom Anfahren zählt nicht mehr für die Startwerte. Kompressor oder Heizung laufen dabei lange am Stück, der Nachlauf ist deshalb größer als im normalen Betrieb. Er steht weiter im Protokoll und in der Tabelle, dafür wird ein normaler Takt mehr gemessen. Sind bei der Höchstdauer noch keine zwei gewerteten Takte da, läuft die Stufe bis zu doppelt so lang
- Schrank-Kalibrierung: Kühlt der Kompressor auf eine Temperatur herunter, die danach die Heizung hält (oder umgekehrt), zählt der erste Takt nicht mehr, weil darin noch der Nachlauf des anderen Geräts steckt

## 4.1.3-mod 1.8.8 (22.12.2026)
- Schrank-Kalibrierung: Hält der Schrank eine Temperatur von selbst, weil es außen fast gleich warm ist, endet diese Stufe vorzeitig (alles seit einer Stunde aus, und nach Außentemperatur oder Verlauf ist kein Schalten absehbar). Der Befeuchtertest wird vorher noch gemacht. In Meldungen, Protokoll und Tabelle steht „hält von selbst“. Bisher wartete der Pi-Ager dort bis zur Höchstdauer (4 Stunden) auf Kühltakte, die nicht kommen
- Schrank-Kalibrierung: Bei solchen Stufen wird ein einzelner Nachlauf vom Anfahren nicht mehr als Startwert übernommen, weil er größer ist als beim normalen Takten

## 4.1.3-mod 1.8.7 (22.12.2026)
- Schrank-Kalibrierung: Kommt der Schrank beim Anfahren einer Temperatur nicht mehr weiter (unter 0,5 °C Fortschritt in 30 Minuten, frühestens nach 45 Minuten), geht es von selbst mit der nächsten erreichbaren Temperatur weiter. Weitere Temperaturen, die mit demselben Gerät auch nicht zu schaffen sind, werden gleich ausgelassen. Das steht in den Meldungen, im Protokoll und als „nicht erreichbar“ in der Tabelle; auf die Startwerte hat es keinen Einfluss. Bisher wartete der Pi-Ager je Temperatur bis zur Höchstdauer (4 Stunden)

## 4.1.3-mod 1.8.6 (22.12.2026)
- Maximale Feuchte messen: Das letzte Ergebnis bleibt dauerhaft auf der Seite stehen, mit Datum und Uhrzeit, höchstem Wert, Mittelwert, Temperatur und übernommener Sättigung. Bisher war es nach einem Neustart weg

## 4.1.3-mod 1.8.5 (22.12.2026)
- Messung der maximalen Feuchte: Meldung und Seite nennen jetzt den höchsten gemessenen Wert und den Mittelwert der letzten 15 Minuten getrennt. Bisher stand der Mittelwert dort als „höchstens“

## 4.1.3-mod 1.8.4 (22.12.2026)
- Home Assistant: Knopf „Neues Webcam-Bild“. Er schickt per MQTT einen Befehl an `<Name>/webcam/neu`, der Pi-Ager schaltet kurz das Licht ein, nimmt ein Bild auf und sendet es zurück. Nur mit eingeschalteter Webcam und wenn Home Assistant automatisch eingerichtet wird
- Gesperrte Knöpfe sind sichtbar ausgegraut, in jedem Layout. Bisher waren „Kalibrierung starten“ und „Messung starten“ zwar gesperrt, sahen aber aus wie immer. Eine schon geöffnete Seite zieht jetzt innerhalb von 5 Sekunden mit

## 4.1.3-mod 1.8.3 (22.12.2026)
- MiThermometer auch innen: eigenes Feld für Name oder MAC direkt unter „Sensor im Schrank“ und unter „Außensensor“. Zwei MiThermometer (innen und außen) laufen gleichzeitig, die Gerätesuche hat dafür „Als Sensor außen“ und „Als Sensor innen“. Eine bestehende Einstellung wird übernommen
- MiThermometer flashen: Der Pi fragt vorher beim Hersteller (pvvx auf GitHub) nach der neuesten Firmware, prüft sie und überträgt diese. Ohne Internet nimmt er die mitgelieferte 5.9
- MiThermometer flashen: Die Meldung „ATT error: 0x0e“ erschien, obwohl die Firmware vollständig übertragen war, weil der Sensor beim Schlussbefehl sofort neu startet. Jetzt entscheidet die Versionsabfrage danach. Bricht die Verbindung mittendrin ab, folgt ein zweiter Versuch
- Fußleiste steht auf kurzen Seiten am unteren Rand des Fensters
- Englisch: fehlende Übersetzungen bei „Gelerntes zurücksetzen“ und „Kalibrierung läuft“

## 4.1.3-mod 1.8.2 (22.12.2026)
- Messung der maximalen Feuchte: Kompressor und Heizung ruhen währenddessen, weil Kühlen entfeuchtet und den Befeuchter sperrt. Sie greifen nur ein, wenn die Temperatur mehr als 2 °C vom Soll abweicht. Bisher lief die Temperaturregelung normal weiter und verfälschte den Messwert nach unten
- Startseite: Während einer Kalibrierung steht bei Temperatur und Feuchte „Soll –“, die Überschrift der Regelung zeigt „Kalibrierung läuft“
- Kalibrierung: „Kalibrierung starten“ und „Messung starten“ sind ausgegraut, solange eine Messung oder Kalibrierung läuft, und nach dem Klick bis zum Neuladen gesperrt. Der Regeldienst lehnt einen gleichzeitigen oder doppelten Start zusätzlich ab
- „Gelerntes zurücksetzen“ erst nach zwei Rückfragen
- Waagen: Nullpunkt und Referenzwert lassen sich mit beliebig vielen Nachkommastellen speichern. Bisher bemängelte der Browser die drei Stellen, die Tara einträgt
- Meldungen zeigen jetzt auch Bedienschritte und Abläufe: Regelung gestartet/gestoppt, Reifetabelle, Start, Ende und Ergebnis der Feuchtemessung, Relaistest je Gerät, Licht/UV von Hand, Waage tariert, Betriebsstunden und Gelerntes zurückgesetzt sowie geänderte Einstellungen (Kennwörter nur als „geändert“)
- Webcam: „Neues Bild“ gibt es nur noch angemeldet, ohne Anmeldung zeigt die Startseite das letzte Bild
- MQTT: Home Assistant richtet den Pi-Ager von selbst als Gerät ein (Autodiscovery), mit allen vorhandenen Werten und dem Webcam-Bild. Wer die Werte schon von Hand angelegt hat, stellt unter Einstellungen → MQTT auf „nur Webcam-Bild“ oder „aus“
- MQTT: Jedes neue Webcam-Bild geht nach `<Name>/webcam/bild`

## 4.1.3-mod 1.8.1 (21.12.2026)
- Einstellungen: Das „i“ für die Hilfe steht immer direkt hinter dem Namen des Felds, auch wenn der Name umbricht. Bisher rutschte es bei langen Namen allein in die nächste Zeile oder an den rechten Rand

## 4.1.3-mod 1.8.0 (21.12.2026)
- Einstellungen übersichtlicher:
  - Neue Startseite mit Kacheln je Bereich (Regelung, Ausstattung, Meldungen und Daten, System). Bei Zubehör steht auf der Kachel, ob es an oder aus ist
  - Suche über alle Einstellungen und Bedienelemente (z. B. „Hysterese“, „Tara“). Ein Treffer springt direkt zum Feld und hebt es hervor
  - MQTT, Webcam und Nextion-Display sind eigene Seiten statt einer gemeinsamen. Die Einstellungsdatei bleibt gleich
  - Jedes Werkzeug steht bei seinen Einstellungen: Kalibrierung (Schrank kalibrieren, maximale Feuchte, Gelerntes zurücksetzen) unter Regelung, Kamerasuche bei der Webcam, Firmware bei Nextion-Display, Bluetooth-Suche bei Sensoren, Tara und Wizard bei Waagen
  - Hilfe zu einem Feld über ein kleines „i“ neben der Bezeichnung statt eines Links unter jedem Feld
- System in eigenen Seiten: Gerät, Systemlast, Wartung (Betriebsstunden, Relaistest), Update und Sicherung, Protokoll, Datenbank, Zugang (Passwort). „Zubehör“ und doppelte Karten sind weggefallen, „Über“ steht im Fuß jeder Seite
- Alte Lesezeichen funktionieren weiter: `/system#update`, `#kalibrierung` usw. und `/einstellungen/anbindung` leiten auf die neuen Seiten
- Am Handy holen Reiter und Seitennavigation den aktiven Eintrag ins Bild

## 4.1.3-mod 1.7.4 (21.12.2026)
- Dienste abgeschottet (systemd): Die Weboberfläche darf nur noch in ihre eigenen Verzeichnisse schreiben (`/var/lib/pi-ager`, `/etc/pi-ager`, `/run/pi-ager`), der Rest des Systems ist für sie schreibgeschützt, dazu eigenes `/tmp`, kein Zugriff auf Benutzerverzeichnisse, Kernel-Einstellungen, Module, Uhr und Hostname. Bewertung von `systemd-analyze security`: 9,1 („unsicher“) → 3,6 („OK“)
- Der Regeldienst bleibt root (GPIO, I²C, SPI, Herunterfahren bei leerem USV-Akku), bekommt aber ebenfalls eigenes `/tmp` und keinen Zugriff auf Benutzerverzeichnisse, Kernel-Module, Uhr und Hostname: 9,6 → 6,7

## 4.1.3-mod 1.7.3 (21.12.2026)
- Watchdog für den Regeldienst: Er meldet sich in jedem Regelzyklus bei systemd. Hängt er, ohne abzustürzen (z. B. blockierter I²C- oder SPI-Bus), startet systemd ihn nach 90 Sekunden neu, und beim Start gehen alle Relais aus. Bisher blieben die Relais dann im letzten Zustand, also womöglich Heizung oder Kühlung dauerhaft an
- Hardware-Watchdog (install.sh): Hängt der ganze Pi, startet er nach 15 Sekunden von selbst neu. Die Deinstallation nimmt das zurück
- Speicherschutz: Der Regeldienst hat Vorrang, wenn der Speicher knapp wird. Weboberfläche (höchstens 200 MB), MiThermometer-Empfang (120 MB) und Display-Dienst (100 MB) sind begrenzt, damit ein Speicherleck nie die Regelung verdrängt

## 4.1.3-mod 1.7.2 (21.12.2026)
- Weniger Schreibzugriffe auf die SD-Karte (im Leerlauf bisher rund 2 GB am Tag):
  - Die Weboberfläche schreibt nicht mehr jeden Seitenabruf ins Systemprotokoll, nur noch Fehler. Bei offener Übersicht waren das über 200 Zeilen pro Stunde
  - Der Regeldienst hält die Verbindung zur Messwert-Datenbank offen und schreibt mit `synchronous=NORMAL` (WAL). Bisher erzwang jede Speicherung beim Schließen einen Abgleich mit der Karte. Bei einem Stromausfall geht höchstens die letzte Messung verloren, die Datenbank bleibt heil
  - Scheitert die Monitor64-Meldung immer gleich, steht der Fehler nur einmal im Protokoll statt jede Minute. Wieder erreichbar wird ebenfalls einmal vermerkt
- Ausgehende Anfragen (Monitor64, Gotify, Pushover, Telegram, Webcam) melden sich als `Pi-Ager/<Version>`. Cloudflare wies die bisherige Standardkennung „Python-urllib“ mit 403 ab
- Übersicht und Live-Anzeigen fragen nicht mehr ab, solange der Tab verdeckt ist, und aktualisieren sofort beim Zurückkehren
- Osterei: ein kleines Spiel in der Weboberfläche. Wie man es findet, bleibt hier ungesagt

## 4.1.3-mod 1.7.1 (21.12.2026)
- Webcam groß wie die Bilder im Handbuch: Das vergrößerte Bild liegt über der abgedunkelten Seite. Ein Klick irgendwohin (daneben oder aufs Bild), ✕ oben rechts, Esc oder die Zurück-Taste schließen es, die Seite bleibt an derselben Stelle. Bisher füllte das Bild den schwarzen Bildschirm fast ganz, und ein Klick aufs Bild tat nichts
- Datenbank: bei einer Ergebniszeile „1 Zeile“

## 4.1.3-mod 1.7.0 (21.12.2026)
- Neu: System → Datenbank – wie „database administration“ (phpLiteAdmin) im Original die gespeicherten Daten direkt ansehen und ändern:
  - Messwerte (`verlauf.sqlite3`): seitenweise blättern, nach Zeitraum filtern, einzelne Zeilen ändern (Werte und Relais) oder löschen, Zeilen eines Zeitraums löschen (z. B. Fehlmessungen bei offener Tür). Vor der ersten Änderung am Tag entsteht eine Kopie `verlauf.sqlite3.vor-bearbeitung`
  - Einstellungen (`settings.json`, im Original die Tabelle config): jeder Wert einzeln, auch Experten-Werte, mit derselben Prüfung wie auf den Einstellungsseiten; Kennwörter werden nicht angezeigt, ein leeres Feld lässt sie unverändert
  - Laufzeitdaten (Betrieb, Betriebsstunden, Gelerntes, aktive Meldungen) zum Lesen
  - SQL-Abfrage auf die Messwerte, nur lesend (höchstens 500 Zeilen, Abbruch nach 5 Sekunden)
- Die Messwert-Datenbank ist jetzt für die Gruppe www-data beschreibbar (bisher nur lesbar), damit die Weboberfläche Zeilen ändern kann. Wird beim Neustart des Regeldienstes gesetzt

## 4.1.3-mod 1.6.9 (21.12.2026)
- Sicherungen auf dem Pi lassen sich nur noch mit dem Passwort der Weboberfläche herunterladen und kommen damit verschlüsselt (`.tar.gz.enc`, wie auf dem NAS; Entschlüsseln unter Einstellungen → Sicherung auf NAS oder per Befehl). Bisher genügte die Anmeldung, und die Datei war unverschlüsselt, obwohl sie Zugangsdaten enthält
- Der ZIP-Export der Einstellungen braucht ebenfalls das Passwort (bleibt unverschlüsselt, damit er sich auf einem anderen Pi direkt einspielen lässt)
- Der Sitzungsschlüssel der Weboberfläche ist in keiner Sicherung mehr enthalten, auch nicht in denen auf dem Pi (bisher nur auf dem NAS weggelassen). Mit ihm ließe sich eine Anmeldung fälschen. Nach dem Zurückspielen einer Sicherung einmal neu anmelden

## 4.1.3-mod 1.6.8 (21.12.2026)
- Sicherung auf NAS an einer Stelle: Einstellungen → Sicherung auf NAS enthält jetzt neben den Einstellungen auch den letzten Stand, die Verschlüsselung, „Jetzt auf NAS sichern“ und das Entschlüsseln. Unter System → Update und Sicherung bleiben die Sicherungen auf dem Pi („Jetzt sichern“ sichert nur noch auf dem Pi) mit einem Verweis auf die NAS-Seite

## 4.1.3-mod 1.6.7 (21.12.2026)
- Übersicht: Ist der Betrieb aus, zeigt die Startseite keine Sensorwerte mehr (Innen, Außen, Fleischfühler, Strom, Waagen stehen auf „–“), nur Sollwerte und Einstellungen – wie im Original. Während einer Kalibrierung bleiben die Werte sichtbar
- System → Protokoll → „Relais (Schaltvorgänge)“: jeder Schaltvorgang mit Soll- und Istwerten, Taupunkt, absoluter Feuchte, Außenwerten und dem Stand aller Relais, die geschalteten rot – wie die logfile.txt des Original-Pi-Agers. Der Download hat deren Textaufbau (Blöcke mit `****************`, geänderte Relais mit `*`)

## 4.1.3-mod 1.6.6 (21.12.2026)
- System → Gerät: Die Karte „Raspberry Pi“ geht über die ganze Breite, die Werte stehen nebeneinander, Neustart, Herunterfahren und Protokoll oben rechts
- Systemlast: Verlauf und Prozessliste lassen sich einklappen (wird im Browser gemerkt); die aktuellen Werte bleiben sichtbar. Eingeklappt fragt die Seite nichts ab, was sie nicht anzeigt

## 4.1.3-mod 1.6.5 (21.12.2026)
- Die Sicherung auf dem NAS wird mit dem Passwort der Weboberfläche verschlüsselt (AES-256-GCM, Schlüssel per scrypt abgeleitet). Sie enthält eingetragene Zugangsdaten (E-Mail, Telegram, MQTT, Hotspot), und eine NFS-Freigabe ist oft für das ganze Heimnetz lesbar. Der Schlüssel entsteht bei der Anmeldung und beim Setzen des Passworts und liegt nur auf dem Pi (`/etc/pi-ager/sicherung.key`, nie in einer Sicherung). Nach dem Update daher einmal ab- und wieder anmelden; bis dahin ist die NAS-Sicherung unverschlüsselt, aber nur für den Eigentümer lesbar
- Entschlüsseln unter System → Update und Sicherung → Datensicherung (Datei hochladen, Passwort eingeben) oder mit `python3 -m piager.werkzeuge.verschluesselung entschluesseln`. Ältere Sicherungen brauchen nach einer Passwortänderung das alte Passwort; ohne Passwort lässt sich die Sicherung nicht öffnen
- Sicherungen auf dem NAS (auch das SD-Abbild) sind nur noch für den Eigentümer lesbar (bisher für alle); verschlüsselte und alte unverschlüsselte Stände werden gemeinsam rotiert
- Die NAS-Sicherung enthält den Sitzungsschlüssel der Weboberfläche nicht mehr
- Hinweis beim ZIP-Export: Das Archiv enthält eingetragene Zugangsdaten

## 4.1.3-mod 1.6.4 (21.12.2026)
- System → Gerät → „Systemlast“: CPU, Arbeitsspeicher und Last als Verlauf (1, 6 oder 24 Stunden, gemessen alle 30 Sekunden), dazu die aktuellen Werte mit Auslagerung und die Prozesse mit der meisten Last (Programm, Dienst, Nutzer, CPU und Arbeitsspeicher, sortierbar). Misst die Weboberfläche selbst nur aus /proc, ohne Zusatzpakete; der Verlauf übersteht einen Neustart der Weboberfläche, nicht aber einen des Pi
- Hilfe zu Gotify: Beispieladresse aus dem Dokumentationsbereich (192.0.2.10)

## 4.1.3-mod 1.6.3 (20.12.2026)
- Die Weboberfläche zeigt das Pi-Ager-Logo als Symbol im Browser-Tab, in Lesezeichen und auf dem Startbildschirm von Handy und Tablet (bisher kein Symbol). `/favicon.ico` ist ohne Anmeldung abrufbar

## 4.1.3-mod 1.6.2 (20.12.2026)
- install.sh entschlackt das Betriebssystem für den Pi Zero 2 W (abschaltbar mit `--ohne-entschlacken`):
  - Aus: tägliches Laden der Paketlisten (ca. 150 MB, minutenlang Volllast; nur wenn keine automatischen Updates eingerichtet sind), Handbuch-Index, e2scrub, pNFS-Blocklayout, Bluetooth-Mediensteuerung, cloud-init nach der Ersteinrichtung
  - Ton aus, Grafikspeicher 64 statt 256 MB, Kamera-Erkennung aus, wenn keine Kamera da ist
  - Systemprotokoll dauerhaft (höchstens 20 MB), damit Fehler auch nach einem Neustart nachvollziehbar sind
- deinstallieren.sh nimmt das zurück und baut auch den Hotspot-Dienst piager-wlan (1.6.0) ab, den es bisher vergaß

## 4.1.3-mod 1.6.1 (20.12.2026)
- Bluetooth (MiThermometer): Der Dienst ließ bei jeder Suche, also jede Minute, eine Verbindung zum System-D-Bus offen. dbus-daemon staute dafür alle Bluetooth-Meldungen aus der Umgebung und belegte nach knapp zwei Tagen über 250 MB, mehr als den halben Arbeitsspeicher des Pi Zero. Jetzt bleibt es bei einer Verbindung
- Die Suche läuft ununterbrochen statt jede Minute neu zu starten. Sie startet nur neu, wenn der Sensor 5 Minuten nichts sendet, ein anderer Sensor eingestellt oder eine Gerätesuche angefordert wird. Das ständige Starten und Stoppen brachte den Bluetooth-Chip des Pi zum Hängen („Unable to disable scanning“); danach kamen gar keine Werte mehr an
- Hängt der Bluetooth-Chip trotzdem, setzt der Dienst ihn nach drei Fehlversuchen in Folge selbst zurück (bisher half nur ein Neustart)
- WLAN-Hotspot-Dienst: prüft bei stabilem WLAN alle 30 statt alle 10 Sekunden und braucht damit rund zwei Drittel weniger Rechenzeit

## 4.1.3-mod 1.6.0 (20.12.2026)
- WLAN-Hotspot wie im Original, aber einstellbar (Einstellungen → WLAN → „Hotspot“): „nur ohne WLAN“ (Standard) spannt das Funknetz „pi-ager“ auf, wenn kein WLAN eingerichtet ist oder das bekannte WLAN 2 Minuten weg ist. Die Weboberfläche ist dann unter http://10.0.0.1 erreichbar. Alle 5 Minuten versucht der Pi-Ager, zurück ins WLAN zu kommen, aber nicht, solange jemand am Hotspot hängt und das WLAN außer Reichweite ist. „Dauerhaft“ hält den Hotspot zusätzlich zum WLAN offen; er läuft dann auf dem Kanal des Heimnetzes, weil der WLAN-Chip des Pi nur einen Kanal gleichzeitig kann. Das Original blieb fest auf Kanal 6 und störte so die WLAN-Verbindung
- Name, Kennwort (Standard 1234567890 wie im Original, die Seite mahnt eine Änderung an) und „Heimnetz und Internet weitergeben“ (Standard aus: Geräte am Hotspot erreichen nur den Pi-Ager) sind einstellbar. Der Zustand des Hotspots steht in Einstellungen → WLAN
- WLAN-Stromsparmodus aus: Der Pi Zero antwortet damit schneller und verliert seltener die Verbindung
- Neuer Dienst piager-wlan (wird beim Update eingerichtet)

## 4.1.3-mod 1.5.9 (20.12.2026)
- Display: Der QR-Code auf der Info-Seite zeigt auf eine einstellbare Adresse statt fest auf pi-ager.org (Einstellungen → MQTT, Webcam, Display → „Display: QR-Code“, Standard https://piager.kloudt.de, höchstens 30 Zeichen)

## 4.1.3-mod 1.5.8 (19.12.2026)
- Licht und andere Befehle vom Display oder aus der Weboberfläche wirken sofort: Der Regeldienst sieht zwischen zwei Regelzyklen alle 0,15 s nach neuen Befehlen und führt sie gleich aus. Bisher kamen sie erst mit dem nächsten Zyklus an, also bis zu 5 s später

## 4.1.3-mod 1.5.7 (19.12.2026)
- USV: Hinweis in der Hilfe zu „Bei leerem USV-Akku herunterfahren“ und in der Installationsanleitung: Beim Adafruit PowerBoost 1000C müssen vor dem Einbau R16 (1 kΩ → 10 kΩ, Ladestrom 100 mA) und R2 (→ 300 kΩ, „Akku schwach“ bei ca. 3,6 V) getauscht werden. Sonst kann der Laderegler bei Netzwiederkehr mit leerem Akku überhitzen, und der Pi-Ager fällt aus

## 4.1.3-mod 1.5.6 (19.12.2026)
- USV: Bei einem Netzausfall schalten alle Relais ab (neue Einstellung „Bei Netzausfall alle Geräte ausschalten“, Standard an). Das schont den USV-Akku, denn die Relaisspulen hängen am PowerBoost mit höchstens 1 A. Bei Netzwiederkehr laufen Kompressor und Geräte nicht mehr alle gleichzeitig an; die Kompressorpause zählt ab Netzwiederkehr. Bisher blieb das Relais angezogen, und der Kompressor lief nach kurzen Ausfällen sofort wieder an
- Schutz gegen Fehlsignale: Das Abschalten greift nur, wenn das Netzsignal seit dem Start schon einmal „Netz ok“ gemeldet hat (nicht bei unbeschaltetem Eingang), und höchstens 6 Stunden am Stück
- Während des Netzausfalls ruhen Lernen, Abtauerkennung und Kalibrierung; eine Schrank-Kalibrierung geht danach von selbst weiter

## 4.1.3-mod 1.5.5 (19.12.2026)
- Übersicht, Luftfeuchte in der Betriebsart „Kühlen“: Der Hinweis „nicht geregelt“ steht nur noch einmal in der Beschriftung. Darunter steht jetzt „Befeuchter bleibt aus“

## 4.1.3-mod 1.5.4 (19.12.2026)
- Der Durchschnitt blinkt nicht mehr, wenn er auf dem Sollwert liegt: Verglichen wird jetzt mit den Schaltpunkten ohne das Gelernte. Die gelernte Verschiebung soll gerade den Nachlauf ausgleichen; mit den verschobenen Punkten galt etwa ein Mittel von 3,0 °C bei Soll 3 °C als Abweichung. Gilt auch für das Display
- Regeltabelle auf dem Handy: Der aktuelle Wert steht jetzt auch dort zwischen Ein und Aus. Vorher fehlte die Spalte, und die Überschriften waren verschoben. Die Einheiten entfallen in den Zellen, damit die Tabelle ohne Scrollen passt

## 4.1.3-mod 1.5.3 (18.12.2026)
- Weniger Arbeitsspeicher: Die Weboberfläche läuft in einem Prozess mit 8 Threads statt in zwei Prozessen. Das spart auf dem Pi Zero 2 W rund 40 MB RAM

## 4.1.3-mod 1.5.2 (18.12.2026)
- Versionsgeschichte: Hinweis „Neueste Version zuerst“ nicht mehr doppelt und in der englischen Ansicht übersetzt
- Am Gerät getestet: Update über die Oberfläche während des Kühlens (Kompressorpause eingehalten, Zyklus fortgesetzt) und Rückkehr zur vorherigen Version

## 4.1.3-mod 1.5.1 (18.12.2026)
- Versionsgeschichte in der Software: System → Update („Versionsgeschichte“), Seite „Über“ und die Versionsnummer unten auf jeder Seite
- Hinweise zu einer neuen Version werden beim Update formatiert angezeigt statt als Rohtext

## 4.1.3-mod 1.5 (18.12.2026)
- Die Temperaturautomatik lernt bei großem Nachlauf schneller: ab 0,5 K Fehler bis 0,3 K je Lernintervall, kleine Fehler weiter in 0,1-K-Schritten
- Regeltabelle: unter jedem Gerät steht, wie weit die Schaltpunkte schon gelernt verschoben sind
- Kompressor-Statistik der letzten 24 Stunden in der Übersicht: Laufzeitanteil, Zyklen, letzter Lauf und Pause
- In der Betriebsart „Kühlen“ ist die Feuchte als „nicht geregelt“ gekennzeichnet
- MQTT zusätzlich mit Durchschnittswerten und Kompressor-Statistik (`temperature_mean`, `humidity_mean`, `humidity_abs_mean`, `mean_hours`, `compressor_duty`, `compressor_cycles`, `compressor_last_run`)
- Nextion-Display: zeigt wahlweise den Durchschnitt wie die Übersicht, blinkt bei Abweichung oder Störung langsam rot, Helligkeit tagsüber und nachts sowie die Abschaltzeit sind einstellbar

## 4.1.3-mod 1.4.3 (18.12.2026)
- Die großen Werte der Übersicht sind der Durchschnitt über 3 Stunden statt einer Stunde (einstellbar 1–12 h). Am Schrank dauert ein Kühlzyklus 2–2,5 Stunden; das Stundenmittel schwankte deshalb um rund 2 K mit
- Nach einem Neustart wird der Durchschnitt sofort aus dem Verlauf gebildet
- Weicht der Durchschnitt aus dem Regelbereich ab, blinkt er langsam
- Regeltabelle: der aktuelle Wert steht zwischen Ein- und Ausschaltpunkt

## 4.1.3-mod 1.4.2 (18.12.2026)
- Ein Neustart des Regeldienstes mitten im Kühlen (etwa durch ein Update) schaltet den Kompressor nicht mehr aus und Sekunden später wieder ein; die Mindestpause gilt, danach läuft der Zyklus weiter
- Die laufende Lernmessung geht bei einem Neustart nicht mehr verloren

## 4.1.3-mod 1.4.1 (18.12.2026)
- Sicherungen auf dem Pi einzeln löschen, es bleiben die letzten fünf
- Eine Karte „Datensicherung“ statt mehrerer Knöpfe; vor jedem Update werden die Einstellungen gesichert
- Webcam: das letzte Bild bleibt stehen, Antippen vergrößert es
- Bestehende Störungen werden nach einem Neustart nicht erneut gemeldet
- Display-Firmware: längere Wartezeit je Block, das Display wird vor dem Übertragen geweckt

## 4.1.3-mod 1.4 (18.12.2026)
- Erste Installation am echten Schrank (Raspberry Pi Zero 2 W, Raspberry Pi OS Lite 64 Bit) mit Übernahme der alten Einstellungen; Sensoren, alle Relais, Kühlung, Webcam, MQTT, Display und Update dort geprüft
- Batterie des Xiaomi MiThermometers in der Übersicht, Meldung bei schwacher Knopfzelle
- System → Protokoll mit Zeitspannen wie im Original, Meldungen dauerhaft gespeichert, Übersicht mit den letzten 10 Meldungen
- Behoben nach dem Test am Gerät: Sensorbus auf frischem Raspberry Pi OS, Speichern der Einstellungen direkt nach der Installation, NAS-Sicherung versucht zuerst NFS 4

## 4.1.3-mod 1.3 (Dezember 2026)
- Werkzeuge direkt in den Einstellungen: Bluetooth-Sensoren suchen und übernehmen, Waagen, Display-Firmware mit Fortschritt, Kamera suchen
- WLAN-Seite: Netze suchen, hinzufügen, vergessen, mit automatischer Rückkehr zum bisherigen Netz
- Licht „Automatik“: an bei offener Tür und für das Webcam-Bild
- Webcam: USB, Raspberry-Pi-Kamera, Bildadresse oder RTSP
- Diagramme: Temperatur und Feuchte in einem Diagramm mit zwei Achsen, Zeiträume 1 Stunde bis 3 Monate, benutzerdefinierter Zeitpunkt
- Waagen-Assistent Schritt für Schritt, Display-Firmware mit eigenem Uploader und Fortschritt in Prozent
- Einstellungen in Abschnitten, abhängige Felder werden nur gezeigt, wenn sie wirken

## 4.1.3-mod 1.2 (Dezember 2026)
- Anleitungen direkt in den Einstellungen: Telegram-Bot, Pushover, E-Mail, Ereignisse und Summer, Fleischfühler und Stromsensor, MQTT-Themen, NFS-Freigabe

## 4.1.3-mod 1.1 (Dezember 2026)
- Oberfläche auf Englisch, auch für Benachrichtigungen
- Anleitungen zu Waage, Nextion-Display und MiThermometer, Display-Firmware für alle sechs Typen im Paket
- MiThermometer auch mit BTHome
- Waage misst nach dem Kalibrieren sofort richtig

## 4.1.3-mod 1.0 (Dezember 2026)
- Zubehör vollständig: Fleischfühler, Stromsensor, Waagen, Nextion-Display, NAS-Sicherung, Webcam, MQTT
- Online-Update mit Prüfsumme, Datensicherung vorher und automatischem Rückweg
- Installation auf einem frischen Raspberry Pi OS mit Boot-Einstellungen
- Seite „Über“ mit Original, Erstellern und Lizenz

## Entwicklungsstände 2026.12.0 bis 2026.12.6 (Dezember 2026)
- Neue Regelung: Hauptrichtung nach Außentemperatur, lernende Schaltpunkte, Kompressorschutz, getrennte Feuchtebänder mit Wechselsperre
- Abtauen bei nachlassender Kühlleistung oder Dauerlauf, Abtautemperatur halten, Abtropfzeit
- Notbetrieb bei Ausfall des Schranksensors
- Schrank kalibrieren mit Protokoll, Bericht und Unterbrechen/Fortsetzen
- Benachrichtigungen per E-Mail, Pushover, Telegram, Gotify und Monitor64, Summer bis quittiert
- Einstellungen als Dateien, Übernahme aus der Datenbank von Pi-Ager 4.x
- Neue Weboberfläche für Handy und PC, Layouts, Diagramme mit Schaltspuren
