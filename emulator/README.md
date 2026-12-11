# piager-dev – Pi-Ager ohne Hardware (nur lokal)

Läuft als Docker-Container, zum Beispiel in `/opt/piager-dev` mit Port 8081. Die Ordner `www/` und `opt/` sind Kopien von `var/www` und `opt/pi-ager` aus diesem Repo.

## Was läuft
- **Weboberfläche:** PHP 8.4 und Apache, aus `www/`, einer Kopie von `var/www` des Branches `lokal`.
- **Steuerung:** das originale `main.py` aus `opt/`, einer Kopie von `opt/pi-ager`. Es läuft als root im selben Container, weil die Weboberfläche `pgrep main.py` prüft.
- **Nachgebildete Hardware** in `emu/` (über `PYTHONPATH=/emu`):
  - `RPi/GPIO.py`: Relais aktiv LOW wie beim Relaisboard. Eingänge: USV ok, Netz da, Tür zu (Türkontakt 22 = 0).
  - `smbus2.py`: SHT3x/SHT85 (0x44/0x45) und AHT2x/AHT30 (0x38/0x39) mit CRC.
  - `spidev.py`: MCP3204 liefert 0, also keine NTC-Fühler.
  - `pi_sht1x.py`, `lgpio.py`: Platzhalter.
  - `gpio`: Nachbildung des WiringPi-Befehls `gpio -g read` für die Weboberfläche.
  - `emu_model.py`: Schrankmodell. Der Kompressor kühlt, die Heizung wärmt, der Befeuchter erhöht die Feuchte, die Abluft zieht Richtung Raumluft. `EMU_TEMPO` ist der Zeitraffer (Standard 10).
  - `EMU_RH_MAX`: höchste Feuchte, die der Befeuchter im Modellschrank erreicht (Standard 95, Compose 91). Damit lässt sich die Messung der maximalen Feuchte testen. `PIAGER_KALIB_TEMPO` übernimmt den Zeitraffer für diese Messung.
- **Zustand des Emulators:** `www/emu/status.json` mit Temperatur, Feuchte, Relais und den letzten Schaltungen.
- **Eingänge für Tests umschalten:** `www/emu/eingaenge.json`, zum Beispiel `{"26": 0}` für Stromausfall oder `{"22": 1}` für Tür offen.
- **`sudowebscript-emu.sh`:** ersetzt `/var/sudowebscript.sh`. Es kann nur main.py starten, stoppen und suchen, alles andere wird nur protokolliert.
- **Logs:** `/var/log/piager-main.log` (stdout/stderr von main.py) und `/var/www/logs/pi-ager.log`.

## Code aktualisieren
```
tar czf - -C ~/homelab/pi-ager/opt/pi-ager . | ssh <dockerhost> 'sudo tar xzf - -C <zielordner>/opt'
tar czf - -C ~/homelab/pi-ager/var/www --exclude=config --exclude=logs . | ssh <dockerhost> 'sudo tar xzf - -C <zielordner>/www && sudo chown -R 33:33 <zielordner>/www'
ssh <dockerhost> 'sudo docker restart piager-dev'   # Apache wegen gettext-Cache, main.py startet mit
```

## Nicht nachgebildet
Nextion-Display (Fehler im Log ist normal), Waagen (HX711), NTC-Fühler, Mi-Thermometer, Webcam, Mail/Telegram/Pushover, MQTT-Broker, Backup/NFS, Neustart/Herunterfahren.
