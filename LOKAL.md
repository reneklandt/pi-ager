# Lokale Weiterentwicklung

Basis ist [Tronje-the-Falconer/Pi-Ager](https://github.com/Tronje-the-Falconer/Pi-Ager) 4.1.3 (Commit 9caf2931, GPL). Dieses Repository ist privat. Änderungen gegenüber dem Original:

- **Korrekturen:**
  - Tippfehler korrigiert.
  - Der Hysterese-Hilfetext nennt jetzt 0,5–7 °C, passend zu den Eingabefeldern.
  - PHP-Warnungen auf Admin und Nachrichten behoben.
  - Tabellen sind besser lesbar.
- **Relaistest:** Auf der Admin-Seite lässt sich jedes Relais 10 s lang einschalten. Das geht nur bei gestopptem Pi-Ager. Der Kompressor ist danach 5 min gesperrt. Siehe `opt/pi-ager/pi_ager_relay_test.py` und `var/www/modules/relay_test.php`.
- **Emulator** (`emulator/`): Weboberfläche und originales `main.py` laufen ohne Raspberry Pi. GPIO, I²C-Sensor, SPI und `gpio -g read` sind nachgebildet, dazu ein einfaches Schrankmodell.
- **Einstellungen sichern und einspielen:** Abschnitt auf der Admin-Seite, Modul `var/www/modules/settings_transfer.php`.
  - **Export:** JSON-Datei mit `config`, `debug`, den Waagen-Einstellungen, allen `config_*`-Tabellen (ohne Mail-Passwort), Regelparametern, Fühlertypen und allen Reifetabellen.
  - **Einspielen:** Zuerst die Datei prüfen, das zeigt eine Vorschau ohne Änderung. Danach einspielen, nur bei gestopptem Pi-Ager. Das Einspielen läuft in einer Transaktion, danach wird main.py neu gestartet.
  - **Neue Versionen:** Schlüssel, Zeilen und Spalten, die die Zielversion nicht kennt, werden übersprungen und gemeldet. Neue Schlüssel behalten ihren Standardwert.
- **Moderne Oberfläche:** Datei `var/www/css/modern.css`. Sie liegt über dem alten Artisteer-Theme und ändert nur die Optik.
  - Dunkler Kopf mit Reitern, die auf dem Handy waagerecht scrollen.
  - Karten statt Rahmen, einheitliche Knöpfe, Eingabefelder und Tabellen.
  - Keine externen Schriften, damit funktioniert sie auch im AP-Modus.
- **Überarbeitet:**
  - `header.php`:
    - Das Menü kommt aus einer Liste.
    - PHP-Fehler gehen ins Log statt auf die Seite (`PIAGER_DEBUG=1` zeigt sie wieder an).
    - Gültige Meta-Tags.
    - Kein Skript mehr von googlecode.
  - `modules/read_gpio.php`: Hilfsfunktionen statt 16 kopierter if-Blöcke.
  - Toter, auskommentierter Formularcode in Admin und Nachrichten entfernt. Er erzeugte trotzdem PHP-Warnungen.
  - `edit_agingtable.php`:
    - Tippfehler `$POST` korrigiert.
    - Nur vorhandene Reifetabellen werden zugelassen. Vorher landete der Name aus dem Formular ungeprüft im SQL.
    - Ein Aufruf ohne Auswahl bricht nicht mehr ab.
  - `modules/database.php`: Variablen initialisiert, Tabellennamen geprüft.
  - `messenger/pi_ager_cl_crypt.py`: Der Systemschlüssel für das Mail-Passwort wird nicht mehr ins Debug-Log geschrieben.
- **Offen (Sicherheit):**
  - lighttpd schützt nur `settings.php`, `admin.php`, `webcam.php` und `notification.php` mit Passwort. Die Module unter `modules/` und andere Seiten sind ohne Anmeldung erreichbar.
  - Viele SQL-Befehle setzen Formularwerte noch direkt zusammen.
