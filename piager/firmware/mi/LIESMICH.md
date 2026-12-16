# Firmware für das Xiaomi MiThermometer (LYWSD03MMC)

`ATC_v59.bin` ist die pvvx-Firmware 5.9 für den LYWSD03MMC in allen Platinenversionen (B1.4 bis B2.0, 2025).
Quelle: https://github.com/pvvx/ATC_MiThermometer, Datei `bin/ATC_v59.bin`, geladen am 16.12.2026.
Lizenz: siehe `LICENSE-pvvx.txt` (frei, auch zur Weitergabe).

SHA-256: `f8cc1a68fe71da55cbde2b8ffccad3c3e9be8848b95cf05566b75c6d9fe9b5ba`

Der Pi-Ager überträgt sie unter Einstellungen → Sensoren auf Sensoren, die schon eine pvvx- oder ATC-Firmware mit
Telink-OTA haben (`piager/core/mi_flash.py`). Für Sensoren mit Xiaomi-Werksfirmware bleibt der Browser-Flasher.
Neue Version: Datei ersetzen, `FIRMWARE_VERSION` und `FIRMWARE_DATEI` in `mi_flash.py` anpassen.
