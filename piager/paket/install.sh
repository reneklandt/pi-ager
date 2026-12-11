#!/bin/bash
# Pi-Ager Neufassung - Installation auf Raspberry Pi OS (Bookworm/Trixie), auch neben einem bestehenden Pi-Ager.
#
#   sudo ./install.sh                 Installation, Weboberflaeche auf Port 80 (ersetzt lighttpd des Originals)
#   sudo ./install.sh --port 8080     Weboberflaeche auf 8080, lighttpd/Original-Oberflaeche bleibt auf 80
#   Optionen: --sim (ohne Hardware, Schrankmodell)  --ohne-apt  --ohne-pip  --kein-systemd  --ja (ohne Rueckfrage)
#
# Was passiert (alles mit Datensicherung und Rueckweg ./deinstallieren.sh):
#   1. Pakete: python3-flask, gunicorn, smbus2, RPi.GPIO (lgpio), bluez, bleak, i2c-tools
#   2. Datensicherung: /etc/pi-ager, /var/lib/pi-ager, alte Datenbank /var/www/config/pi-ager.sqlite3
#   3. Programm nach /opt/piager/releases/<version>, Python-Umgebung /opt/piager/venv
#   4. Einstellungen aus der alten Datenbank uebernehmen (nur wenn noch keine settings.json existiert)
#   5. Original-Regeldienst pi-ager_main (und bei Port 80 lighttpd) stoppen und deaktivieren - gemerkt fuer den Rueckweg
#   6. Dienste piager-regelung, piager-web, piager-mi, piager-update.path einrichten und starten
set -euo pipefail

QUELLE=$(cd "$(dirname "$0")" && pwd)
VERSION=$(cat "$QUELLE/piager/VERSION")
BASIS=/opt/piager
ALTE_DB=/var/www/config/pi-ager.sqlite3
PORT=""; SIM=0; APT=1; PIP=1; SYSTEMD=1; JA=0

while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="$2"; shift ;;
    --sim) SIM=1 ;;
    --ohne-apt) APT=0 ;;
    --ohne-pip) PIP=0 ;;
    --kein-systemd) SYSTEMD=0 ;;
    --ja|-y) JA=1 ;;
    -h|--help) sed -n 2,16p "$0"; exit 0 ;;
    *) echo "Unbekannte Option: $1"; exit 2 ;;
  esac
  shift
done

schritt() { echo; echo "==> $*"; }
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

echo "Pi-Ager $VERSION"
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
  apt-get install -y -q python3-venv python3-flask python3-gunicorn python3-smbus2 i2c-tools
  # Bluetooth fuer MiThermometer, GPIO - je nach System verfuegbar
  for p in bluez python3-bleak; do apt-get install -y -q "$p" || warnung "$p nicht installierbar (MiThermometer geht dann nicht)"; done
  if [ $SIM = 0 ]; then
    if apt-cache show python3-rpi-lgpio >/dev/null 2>&1; then apt-get install -y -q python3-rpi-lgpio
    else apt-get install -y -q python3-rpi.gpio || warnung "RPi.GPIO nicht installierbar - ist das ein Raspberry Pi?"; fi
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
find /etc/pi-ager -type f -name '*.json' ! -name web.json -exec chmod g+rw {} + 2>/dev/null || true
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
      systemctl disable --now "$d" >/dev/null 2>&1 || true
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
  install -m 644 "$ZIEL"/piager/system/piager-*.service "$ZIEL"/piager/system/piager-*.path /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable piager-regelung.service piager-web.service piager-mi.service piager-update.path >/dev/null 2>&1
  systemctl restart piager-regelung.service piager-web.service piager-mi.service
  systemctl start piager-update.path
  for i in $(seq 1 30); do
    curl -fs -o /dev/null "http://127.0.0.1:$PORT/anmelden" 2>/dev/null && break
    python3 -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:$PORT/anmelden', timeout=2)" 2>/dev/null && break
    sleep 1
  done
  systemctl --no-pager --lines=0 status piager-regelung.service piager-web.service | grep -E '●|Active:' || true
fi

# ---------------------------------------------------------------- Hinweise
if [ $SIM = 0 ] && [ -f /boot/firmware/config.txt ] && ! grep -qE '^dtoverlay=i2c-gpio,bus=3' /boot/firmware/config.txt; then
  warnung "Der Sensorbus des Pi-Agers fehlt in /boot/firmware/config.txt. Für SHT/AHT-Sensoren am Stecker \"Sensor\" eintragen und neu starten:"
  echo "      dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27"
  echo "    (Nicht I2C über raspi-config einschalten: GPIO 3 schaltet das Heizungsrelais.)"
fi
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "Fertig: Pi-Ager $VERSION"
echo "  Weboberfläche: http://${IP:-<IP des Pi>}$([ "$PORT" = 80 ] || echo ":$PORT")/  - beim ersten Aufruf Passwort festlegen"
echo "  Datensicherung: $SICHERUNG"
echo "  Update später: Weboberfläche → System, oder: sudo piager-update installieren PAKET.tar.gz"
echo "  Rückweg zum Original: sudo $ZIEL/deinstallieren.sh"
