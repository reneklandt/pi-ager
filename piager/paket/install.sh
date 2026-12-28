#!/bin/bash
# Pi-Ager Neufassung - Installation auf Raspberry Pi OS (Bookworm/Trixie), auch neben einem bestehenden Pi-Ager.
#
#   sudo ./install.sh                 Installation, Weboberflaeche auf Port 80 (ersetzt lighttpd des Originals)
#   sudo ./install.sh --port 8080     Weboberflaeche auf 8080, lighttpd/Original-Oberflaeche bleibt auf 80
#   Optionen: --sim (ohne Hardware, Schrankmodell)  --ohne-apt  --ohne-pip  --kein-systemd  --ohne-boot
#             --ohne-entschlacken (Betriebssystem unverändert lassen, siehe 1c)
#             --neustart (bei geaenderter Boot-Konfiguration am Ende neu starten)  --ja (ohne Rueckfrage)
#
# Geht auf einem frischen Raspberry Pi OS (Lite, Bookworm oder Trixie) ebenso wie neben einem Pi-Ager-Image.
#
# Was passiert (alles mit Datensicherung und Rueckweg ./deinstallieren.sh):
#   1. Pakete: python3-flask, gunicorn, smbus2, RPi.GPIO (lgpio), spidev, paho-mqtt, pyserial, bluez, bleak,
#      i2c-tools, fswebcam, nfs-common (optional von Hand: ffmpeg für RTSP-Kameras)
#   1b. Boot-Konfiguration wie das Pi-Ager-Image: Sensorbus 3 (GPIO 17/27), SPI1 fuer den MCP3204 (Fleischfuehler),
#      serielle Schnittstelle fuer das Nextion-Display (ohne Konsole) - vorher gesichert, wirkt nach Neustart
#   1c. Betriebssystem entschlacken (Pi Zero 2 W mit 512 MB): taegliches Laden der Paketlisten, Handbuch-Index,
#      e2scrub, pNFS-Blocklayout und Bluetooth-Mediensteuerung aus (nur, was ungenutzt ist); Ton aus, Grafikspeicher
#      (CMA) 64 MB statt 256 MB, Kamera-Erkennung aus wenn keine Kamera da ist; Systemprotokoll dauerhaft (20 MB);
#      cloud-init nach der Ersteinrichtung aus. Gemerkt in /opt/piager/entschlackt, Rueckweg deinstallieren.sh
#   2. Datensicherung: /etc/pi-ager, /var/lib/pi-ager, alte Datenbank /var/www/config/pi-ager.sqlite3
#   3. Programm nach /opt/piager/releases/<version>, Python-Umgebung /opt/piager/venv
#   4. Einstellungen aus der alten Datenbank uebernehmen (nur wenn noch keine settings.json existiert)
#   5. Original-Regeldienst pi-ager_main (und bei Port 80 lighttpd) stoppen und deaktivieren - gemerkt fuer den Rueckweg
#   6. Dienste piager-regelung, piager-web, piager-mi, piager-nextion, piager-wlan, piager-update.path,
#      piager-nfs-zeitplan.timer einrichten und starten
set -euo pipefail

QUELLE=$(cd "$(dirname "$0")" && pwd)
VERSION=$(cat "$QUELLE/piager/VERSION")
BASIS=/opt/piager
ALTE_DB=/var/www/config/pi-ager.sqlite3
PORT=""; SIM=0; APT=1; PIP=1; SYSTEMD=1; JA=0; BOOT=1; NEUSTART=0; BOOT_GEAENDERT=0; SCHLANK=1

while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="$2"; shift ;;
    --sim) SIM=1 ;;
    --ohne-apt) APT=0 ;;
    --ohne-pip) PIP=0 ;;
    --kein-systemd) SYSTEMD=0 ;;
    --ohne-boot) BOOT=0 ;;
    --ohne-entschlacken) SCHLANK=0 ;;
    --neustart) NEUSTART=1 ;;
    --ja|-y) JA=1 ;;
    -h|--help) sed -n '2,/^set -euo/p' "$0" | sed '$d'; exit 0 ;;
    *) echo "Unbekannte Option: $1"; exit 2 ;;
  esac
  shift
done

schritt() { echo; echo "==> $*"; }
# getrennt statt „disable --now“: das verweigert systemctl beim Bau des SD-Karten-Images (chroot)
abschalten() { systemctl disable "$1" >/dev/null 2>&1 && systemctl stop "$1" >/dev/null 2>&1; }
warnung() { echo "    ACHTUNG: $*"; }
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten: sudo $0 $*"; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "Python 3.9 oder neuer noetig."; exit 1; }

# Port: angegeben > bisher eingestellt > 80
if [ -z "$PORT" ]; then
  PORT=$(sed -n 's/^PIAGER_PORT=//p' "$BASIS/umgebung" 2>/dev/null || true)
  PORT=${PORT:-80}
fi
case "$PORT" in ''|*[!0-9]*) echo "Ungueltiger Port: $PORT"; exit 2 ;; esac

ORIGINAL=0
[ -f /etc/systemd/system/pi-ager_main.service ] || [ -d /opt/pi-ager ] && ORIGINAL=1

echo "Pi-Ager $(echo "$VERSION" | sed 's/-mod-/-mod /')"
echo "  Ziel:          $BASIS/releases/$VERSION"
echo "  Weboberfläche: Port $PORT"
[ $SIM = 1 ] && echo "  Betrieb:       SIMULATION (keine Relais, Schrankmodell)"
[ $ORIGINAL = 1 ] && echo "  Original-Pi-Ager gefunden: Regeldienst wird gestoppt$([ "$PORT" = 80 ] && echo ', lighttpd (Port 80) ebenfalls'). Rückweg: ./deinstallieren.sh"
if [ $JA = 0 ]; then
  read -r -p "Fortfahren? [j/N] " a
  case "$a" in j|J|ja|Ja|y|Y) ;; *) echo "Abgebrochen."; exit 1 ;; esac
fi

# ---------------------------------------------------------------- 1. Pakete
if [ $APT = 1 ]; then
  schritt "Pakete installieren"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q python3-venv python3-pip python3-flask python3-gunicorn python3-smbus2 i2c-tools curl
  # Bluetooth fuer MiThermometer, Zubehoer - je nach System verfuegbar, fehlt eins, geht nur dieses Zubehoer nicht
  for p in bluez:MiThermometer python3-bleak:MiThermometer python3-spidev:Fleischfühler python3-paho-mqtt:MQTT \
           python3-serial:Nextion-Display fswebcam:Webcam nfs-common:NFS-Sicherung python3-cryptography:Mail-Übernahme+verschlüsselte_NAS-Sicherung; do
    apt-get install -y -q "${p%%:*}" || warnung "${p%%:*} nicht installierbar (${p#*:} geht dann nicht)"
  done
  if [ $SIM = 0 ]; then
    # Vorhandenes python3-rpi.gpio behalten: python3-rpi-lgpio steht dazu in Konflikt und wuerde es entfernen -
    # das Original braucht es, der Rueckweg (deinstallieren.sh) waere dann nicht sauber. Beide bieten RPi.GPIO.
    if dpkg-query -W -f='${Status}' python3-rpi.gpio 2>/dev/null | grep -q 'install ok installed'; then
      echo "  python3-rpi.gpio vorhanden (Original) - bleibt"
    elif apt-cache show python3-rpi-lgpio >/dev/null 2>&1; then apt-get install -y -q python3-rpi-lgpio
    else apt-get install -y -q python3-rpi.gpio || warnung "RPi.GPIO nicht installierbar - ist das ein Raspberry Pi?"; fi
  fi
fi

# ---------------------------------------------------------------- 1b. Boot-Konfiguration (wie Pi-Ager-Image)
BOOTDIR=${PIAGER_BOOTDIR:-/boot/firmware}; [ -f $BOOTDIR/config.txt ] || BOOTDIR=/boot
if [ $BOOT = 1 ] && [ $SIM = 0 ] && [ -f $BOOTDIR/config.txt ]; then
  schritt "Boot-Konfiguration ($BOOTDIR/config.txt)"
  STEMPEL=$(date +%Y%m%d%H%M%S)
  ZEILEN=""
  grep -qE '^dtoverlay=i2c-gpio,bus=3' $BOOTDIR/config.txt || ZEILEN="$ZEILEN
# Sensorbus des Pi-Agers: Stecker Sensor (SDA GPIO 17, SCL GPIO 27)
dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27"
  grep -qE '^dtoverlay=spi1-1cs' $BOOTDIR/config.txt || ZEILEN="$ZEILEN
# MCP3204 fuer Fleischfuehler und Stromsensor (SPI1, CS GPIO 16)
dtoverlay=spi1-1cs,cs0_pin=16"
  grep -qE '^enable_uart=1' $BOOTDIR/config.txt || ZEILEN="$ZEILEN
# Nextion-Display an GPIO 14/15
enable_uart=1"
  if ! grep -qE '^dtoverlay=(miniuart-bt|disable-bt)' $BOOTDIR/config.txt && ! grep -q 'Raspberry Pi 5' /proc/device-tree/model 2>/dev/null; then
    ZEILEN="$ZEILEN
dtoverlay=miniuart-bt"
  fi
  if [ -n "$ZEILEN" ]; then
    cp -p $BOOTDIR/config.txt "$BOOTDIR/config.txt.vor-piager-$STEMPEL"
    # [all] nur ergaenzen, wenn der letzte Abschnitt nicht schon [all] ist (frisches Raspberry Pi OS endet so)
    ABSCHNITT=$(grep -E '^\[' $BOOTDIR/config.txt | tail -1)
    [ "$ABSCHNITT" = "[all]" ] && KOPF="" || KOPF='\n[all]'
    printf "$KOPF"'\n# --- Pi-Ager (install.sh %s) ---%s\n# --- Ende Pi-Ager ---\n' "$VERSION" "$ZEILEN" >> $BOOTDIR/config.txt
    echo "    ergänzt, Sicherung: $BOOTDIR/config.txt.vor-piager-$STEMPEL"
    BOOT_GEAENDERT=1
  else
    echo "    schon eingerichtet"
  fi
  # serielle Konsole aus: sonst stoert sie das Display (wie raspi-config „Login-Shell über seriell: nein“)
  if [ -f $BOOTDIR/cmdline.txt ] && grep -qE 'console=(serial0|ttyAMA0|ttyS0)' $BOOTDIR/cmdline.txt; then
    cp -p $BOOTDIR/cmdline.txt "$BOOTDIR/cmdline.txt.vor-piager-$STEMPEL"
    sed -i -E 's/ ?console=(serial0|ttyAMA0|ttyS0),[0-9]+//g; s/^ +//' $BOOTDIR/cmdline.txt
    echo "    serielle Konsole aus cmdline.txt entfernt, Sicherung: $BOOTDIR/cmdline.txt.vor-piager-$STEMPEL"
    BOOT_GEAENDERT=1
  fi
  # /dev/i2c-3 entsteht nur mit dem Modul i2c-dev. Das Pi-Ager-Image laedt es ueber raspi-config, ein frisches
  # Raspberry Pi OS nicht (am echten Schrank 18.12.2026 gefunden: Overlay da, /dev/i2c-3 fehlte).
  if [ ! -f /etc/modules-load.d/piager.conf ] && ! grep -qsx 'i2c-dev' /etc/modules /etc/modules-load.d/*.conf; then
    echo 'i2c-dev' > /etc/modules-load.d/piager.conf
    echo "    Modul i2c-dev wird beim Start geladen (/etc/modules-load.d/piager.conf)"
  fi
  modprobe i2c-dev 2>/dev/null || true
  for g in serial-getty@ttyAMA0.service serial-getty@ttyS0.service serial-getty@serial0.service; do
    abschalten "$g" || true
  done
  # Webcam (video) und Display (dialout) fuer die Dienste unter www-data
  for gr in video dialout; do getent group $gr >/dev/null && usermod -aG $gr www-data 2>/dev/null || true; done
fi

# ---------------------------------------------------------------- 1c. Betriebssystem entschlacken
if [ $SCHLANK = 1 ] && [ $SIM = 0 ] && [ $SYSTEMD = 1 ]; then
  schritt "Betriebssystem entschlacken (--ohne-entschlacken lässt es)"
  mkdir -p /opt/piager
  MERKER=/opt/piager/entschlackt; touch $MERKER
  merken() { grep -qx "$1" $MERKER || echo "$1" >> $MERKER; }
  aus() {   # Timer/Dienst abschalten, nur wenn er eingeschaltet ist
    if systemctl is-enabled "$1" >/dev/null 2>&1; then
      if abschalten "$1"; then merken "$1"; echo "    aus: $1"; fi
    fi
  }
  # apt-daily laedt jeden Tag ~150 MB Paketlisten (minutenlang Volllast) - nur sinnvoll mit unattended-upgrades
  if ! dpkg -s unattended-upgrades >/dev/null 2>&1; then aus apt-daily.timer; aus apt-daily-upgrade.timer; fi
  aus man-db.timer
  aus e2scrub_all.timer                       # prueft nur LVM-Volumes
  aus nfs-blkmap.service                      # pNFS-Blocklayout, die NFS-Sicherung braucht es nicht
  if [ -f /etc/cron.d/e2scrub_all ]; then     # cron ignoriert Dateien mit Punkt im Namen
    mv /etc/cron.d/e2scrub_all /etc/cron.d/e2scrub_all.vor-piager && merken cron:e2scrub_all && echo "    aus: cron e2scrub_all"
  fi
  if [ -f /usr/lib/systemd/user/mpris-proxy.service ] && systemctl --global is-enabled mpris-proxy.service >/dev/null 2>&1; then
    systemctl --global disable mpris-proxy.service >/dev/null 2>&1 && merken user:mpris-proxy.service && echo "    aus: mpris-proxy (Bluetooth-Mediensteuerung)"
  fi
  # cloud-init hat seine Arbeit (Benutzer, WLAN, SSH aus dem Imager) beim ersten Start erledigt
  if [ -d /etc/cloud ] && [ ! -e /etc/cloud/cloud-init.disabled ]; then
    touch /etc/cloud/cloud-init.disabled && merken cloud-init && echo "    aus: cloud-init (nach der Ersteinrichtung)"
  fi
  # Systemprotokoll dauerhaft, damit nach einem Absturz etwas zu sehen ist (Raspberry Pi OS: nur im RAM)
  if [ ! -f /etc/systemd/journald.conf.d/90-piager.conf ]; then
    mkdir -p /etc/systemd/journald.conf.d /var/log/journal
    printf '# Pi-Ager (install.sh): Protokoll dauerhaft, hoechstens 20 MB auf der SD-Karte\n[Journal]\nStorage=persistent\nSystemMaxUse=20M\n' \
      > /etc/systemd/journald.conf.d/90-piager.conf
    systemd-tmpfiles --create --prefix /var/log/journal >/dev/null 2>&1 || true
    systemctl restart systemd-journald && merken journald && echo "    Systemprotokoll dauerhaft (höchstens 20 MB)"
  fi
  # Hardware-Watchdog: haengt der Kernel, startet der Pi nach 15 s von selbst neu (Relais gehen beim Start aus)
  if [ -e /dev/watchdog ] && [ ! -f /etc/systemd/system.conf.d/90-piager-watchdog.conf ]; then
    mkdir -p /etc/systemd/system.conf.d
    printf '# Pi-Ager (install.sh): Hardware-Watchdog\n[Manager]\nRuntimeWatchdogSec=15s\nRebootWatchdogSec=2min\n' \
      > /etc/systemd/system.conf.d/90-piager-watchdog.conf
    systemctl daemon-reexec && merken watchdog && echo "    Hardware-Watchdog an (Neustart nach 15 s Stillstand)"
  fi
  # Boot: Ton aus (der Summer haengt an GPIO), Grafikspeicher 64 MB (kein Bildschirm am Schrank), Kamera-Erkennung
  # nur aus, wenn keine Kamera da ist (Webcam „picam“ braucht sie)
  if [ $BOOT = 1 ] && [ -f $BOOTDIR/config.txt ]; then
    VORHER=$(md5sum < $BOOTDIR/config.txt)
    cp -p $BOOTDIR/config.txt "$BOOTDIR/config.txt.vor-entschlacken-$(date +%Y%m%d%H%M%S)"
    sed -i -E 's/^dtparam=audio=on$/dtparam=audio=off/; s/^dtoverlay=vc4-kms-v3d$/dtoverlay=vc4-kms-v3d,cma-64/' $BOOTDIR/config.txt
    KAMERAS=$(command -v rpicam-hello >/dev/null && timeout 20 rpicam-hello --list-cameras 2>&1 || true)
    if grep -q '^camera_auto_detect=1' $BOOTDIR/config.txt && [[ "$KAMERAS" == *"No cameras available"* ]]; then
      sed -i 's/^camera_auto_detect=1$/camera_auto_detect=0/' $BOOTDIR/config.txt
    fi
    if [ "$(md5sum < $BOOTDIR/config.txt)" != "$VORHER" ]; then
      merken boot && BOOT_GEAENDERT=1
      echo "    config.txt: Ton aus, Grafikspeicher 64 MB, Kamera-Erkennung aus (falls keine Kamera) - wirkt nach Neustart"
    else
      rm -f "$(ls -t $BOOTDIR/config.txt.vor-entschlacken-* | head -1)"
    fi
  fi
fi

# ---------------------------------------------------------------- 2. Datensicherung
schritt "Datensicherung"
mkdir -p /etc/pi-ager /var/lib/pi-ager
getent group www-data >/dev/null || groupadd -r www-data
SICHERUNG=$(cd "$QUELLE" && PIAGER_BASIS=$BASIS python3 -m piager.werkzeuge.update sichern vor-installation-$VERSION)
echo "    $SICHERUNG"

# ---------------------------------------------------------------- 3. Programm
schritt "Programm nach $BASIS/releases/$VERSION"
mkdir -p "$BASIS/releases"
ZIEL="$BASIS/releases/$VERSION"
TMP=$(mktemp -d "$BASIS/releases/.neu-XXXXXX")
cp -a "$QUELLE/." "$TMP/"
find "$TMP" -name __pycache__ -prune -exec rm -rf {} +
if [ -e "$ZIEL" ]; then
  if [ "$(readlink -f "$BASIS/aktuell" 2>/dev/null)" = "$(readlink -f "$ZIEL")" ]; then
    ZIEL="$ZIEL-$(date +%Y%m%d%H%M%S)"
  else
    rm -rf "$ZIEL"
  fi
fi
mv "$TMP" "$ZIEL"
chmod -R u=rwX,go=rX "$ZIEL"

if [ ! -x "$BASIS/venv/bin/python" ]; then
  python3 -m venv --system-site-packages "$BASIS/venv"
fi
if [ $PIP = 1 ] && [ $SIM = 0 ]; then
  # nur fuer DHT11/22 und SHT75 noetig - ohne Internet nicht schlimm
  "$BASIS/venv/bin/pip" install -q --disable-pip-version-check adafruit-circuitpython-dht pi-sht1x \
    || warnung "DHT-/SHT75-Bibliotheken nicht installiert (nur für diese Sensoren nötig)"
  # Bringt die DHT-Bibliothek das alte RPi.GPIO mit, würde es python3-rpi-lgpio verdecken
  if dpkg-query -W -f='${Status}' python3-rpi-lgpio 2>/dev/null | grep -q 'install ok installed' \
      && [ -d "$BASIS"/venv/lib/python3*/site-packages/RPi ]; then
    "$BASIS/venv/bin/pip" uninstall -q -y RPi.GPIO || true
  fi
  # Display-Firmware: eigener Uploader (piager/werkzeuge/nextion_flash.py) mit python3-serial, kein pip-Paket
fi
"$BASIS/venv/bin/python" -m compileall -q "$ZIEL/piager" >/dev/null || true
(cd "$ZIEL" && PIAGER_HARDWARE=sim "$BASIS/venv/bin/python" -c 'import piager.core.dienst, piager.web.app, piager.werkzeuge.update') \
  || { echo "Probeimport fehlgeschlagen - Installation abgebrochen, nichts umgeschaltet."; exit 1; }

{
  echo "# von install.sh geschrieben - Aenderungen bleiben bei Updates erhalten"
  echo "PIAGER_PORT=$PORT"
  [ $SIM = 1 ] && echo "PIAGER_HARDWARE=sim"
  grep -vE '^(#|PIAGER_PORT=|PIAGER_HARDWARE=)' "$BASIS/umgebung" 2>/dev/null || true
} > "$BASIS/umgebung.neu"
mv "$BASIS/umgebung.neu" "$BASIS/umgebung"

# ---------------------------------------------------------------- 4. Einstellungen uebernehmen
if [ ! -f /etc/pi-ager/settings.json ] && [ -f "$ALTE_DB" ]; then
  schritt "Einstellungen aus $ALTE_DB übernehmen"
  (cd "$ZIEL" && "$BASIS/venv/bin/python" -m piager.settings.migrate_sqlite "$ALTE_DB") || warnung "Übernahme fehlgeschlagen - Standardwerte gelten"
fi
chgrp -R www-data /etc/pi-ager /var/lib/pi-ager
chmod 2775 /etc/pi-ager /var/lib/pi-ager
find /etc/pi-ager /var/lib/pi-ager -type d -exec chmod g+rwxs {} + 2>/dev/null || true
find /etc/pi-ager -type f -name '*.json' ! -name web.json -exec chmod g+rw,o-rwx {} + 2>/dev/null || true
# Sperrdatei der Einstellungen: von root (Uebernahme) angelegt, muss fuer www-data beschreibbar sein
[ -f /etc/pi-ager/.lock ] && chmod 664 /etc/pi-ager/.lock
[ -f /etc/pi-ager/web.json ] && chown www-data:www-data /etc/pi-ager/web.json && chmod 660 /etc/pi-ager/web.json
# Passwort der Weboberflaeche (nur wenn noch keins gesetzt und interaktiv)
if [ $JA = 0 ] && ! (cd "$ZIEL" && "$BASIS/venv/bin/python" -c 'import sys; from piager.web import auth; sys.exit(0 if auth.eingerichtet() else 1)'); then
  schritt "Passwort für die Weboberfläche festlegen (mindestens 8 Zeichen, leer = später im Browser)"
  while true; do
    read -r -s -p "    Passwort: " PW1; echo
    [ -z "$PW1" ] && { warnung "Kein Passwort gesetzt - beim ersten Aufruf im Browser sofort festlegen!"; break; }
    read -r -s -p "    Wiederholen: " PW2; echo
    if [ "$PW1" != "$PW2" ]; then echo "    Stimmt nicht überein."; continue; fi
    if (cd "$ZIEL" && PIAGER_PW="$PW1" "$BASIS/venv/bin/python" -c 'import os; from piager.web import auth; auth.passwort_setzen(os.environ["PIAGER_PW"])'); then
      chown www-data:www-data /etc/pi-ager/web.json; chmod 660 /etc/pi-ager/web.json; echo "    gesetzt."; break
    fi
  done
  unset PW1 PW2
fi
mkdir -p /var/lib/pi-ager/update/eingang
chown root:www-data /var/lib/pi-ager/update /var/lib/pi-ager/update/eingang
chmod 2770 /var/lib/pi-ager/update /var/lib/pi-ager/update/eingang

# ---------------------------------------------------------------- 5. Original anhalten
if [ $SYSTEMD = 1 ]; then
  schritt "Original-Dienste anhalten"
  [ -f "$BASIS/vorher-aktiv" ] || : > "$BASIS/vorher-aktiv"
  DIENSTE="pi-ager_main.service"
  [ "$PORT" = 80 ] && DIENSTE="$DIENSTE lighttpd.service"
  for d in $DIENSTE; do
    if systemctl is-enabled "$d" >/dev/null 2>&1 || systemctl is-active "$d" >/dev/null 2>&1; then
      grep -qx "$d" "$BASIS/vorher-aktiv" || echo "$d" >> "$BASIS/vorher-aktiv"
      abschalten "$d" || true
      echo "    $d gestoppt und deaktiviert"
    fi
  done
  # Reste des Originals (main.py, MiThermometer-Skript) - gleiche Relais bzw. Bluetooth
  for muster in '/opt/pi-ager/main.py' '/opt/ATC_MiThermometer/'; do
    for pid in $(pgrep -f "$muster" || true); do [ "$pid" != "$$" ] && kill "$pid" 2>/dev/null || true; done
  done
fi

# ---------------------------------------------------------------- 6. Dienste
ln -sfn "releases/$(basename "$ZIEL")" "$BASIS/aktuell.neu" && mv -T "$BASIS/aktuell.neu" "$BASIS/aktuell"
cat > /usr/local/sbin/piager-update <<EOT
#!/bin/sh
# Update, Datensicherung, Rueckweg der Pi-Ager-Neufassung (siehe piager-update hilfe)
cd $BASIS/aktuell && exec $BASIS/venv/bin/python -m piager.werkzeuge.update "\$@"
EOT
cat > /usr/local/bin/piager-mi-suchen <<EOT
#!/bin/sh
# MiThermometer (ATC/pvvx-Firmware) in Reichweite anzeigen
cd $BASIS/aktuell && exec $BASIS/venv/bin/python -m piager.core.mithermometer --suchen
EOT
chmod 755 /usr/local/sbin/piager-update /usr/local/bin/piager-mi-suchen
if [ $SYSTEMD = 1 ]; then
  schritt "Dienste einrichten"
  install -m 644 "$ZIEL"/piager/system/piager-*.service "$ZIEL"/piager/system/piager-*.path \
    "$ZIEL"/piager/system/piager-*.timer /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable piager-regelung.service piager-web.service piager-mi.service piager-nextion.service \
    piager-wlan.service piager-update.path piager-nfs-zeitplan.timer >/dev/null 2>&1
  systemctl restart piager-regelung.service piager-web.service piager-mi.service piager-nextion.service \
    piager-wlan.service
  systemctl start piager-update.path piager-nfs-zeitplan.timer
  for i in $(seq 1 30); do
    curl -fs -o /dev/null "http://127.0.0.1:$PORT/anmelden" 2>/dev/null && break
    python3 -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:$PORT/anmelden', timeout=2)" 2>/dev/null && break
    sleep 1
  done
  systemctl --no-pager --lines=0 status piager-regelung.service piager-web.service | grep -E '●|Active:' || true
fi

# ---------------------------------------------------------------- Hinweise
if [ $SIM = 0 ] && [ $BOOT = 0 ] && [ -f $BOOTDIR/config.txt ] && ! grep -qE '^dtoverlay=i2c-gpio,bus=3' $BOOTDIR/config.txt; then
  warnung "Der Sensorbus des Pi-Agers fehlt in $BOOTDIR/config.txt (--ohne-boot). Für SHT/AHT-Sensoren eintragen und neu starten:"
  echo "      dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27"
  echo "    (Nicht I2C über raspi-config einschalten: GPIO 3 schaltet das Heizungsrelais.)"
fi
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "Fertig: Pi-Ager $(echo "$VERSION" | sed 's/-mod-/-mod /')"
echo "  Weboberfläche: http://${IP:-<IP des Pi>}$([ "$PORT" = 80 ] || echo ":$PORT")/  - beim ersten Aufruf Passwort festlegen"
echo "  Datensicherung: $SICHERUNG"
echo "  Update später: Weboberfläche → System, oder: sudo piager-update installieren PAKET.tar.gz"
echo "  Rückweg zum Original: sudo $ZIEL/deinstallieren.sh"
if [ $BOOT_GEAENDERT = 1 ]; then
  echo
  echo "  Die Boot-Konfiguration wurde ergänzt (Sensorbus, SPI1, serielle Schnittstelle). Sie wirkt nach einem Neustart."
  if [ $NEUSTART = 1 ]; then echo "  Neustart in 5 s …"; sleep 5; systemctl reboot
  elif [ $JA = 0 ]; then
    read -r -p "  Jetzt neu starten? [j/N] " a
    case "$a" in j|J|ja|Ja|y|Y) systemctl reboot ;; *) echo "  Bitte später neu starten: sudo reboot" ;; esac
  else echo "  Bitte neu starten: sudo reboot"; fi
fi
