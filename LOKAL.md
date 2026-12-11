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
