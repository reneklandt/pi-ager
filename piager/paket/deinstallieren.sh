#!/bin/bash
# Pi-Ager Neufassung abschalten und das Original wieder aktivieren.
#   sudo ./deinstallieren.sh            Dienste der Neufassung stoppen/entfernen, Original-Dienste wieder an
#   sudo ./deinstallieren.sh --ja       ohne Rueckfrage
# Es wird NICHTS geloescht: /opt/piager, /etc/pi-ager, /var/lib/pi-ager (mit Datensicherungen) bleiben.
# Wer auch das entfernen will, tut das danach selbst (z. B. sudo rm -r /opt/piager).
set -euo pipefail
BASIS=/opt/piager
JA=0; [ "${1:-}" = "--ja" ] && JA=1
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten."; exit 1; }

echo "Neufassung abschalten; wieder aktivieren: $(tr '\n' ' ' < "$BASIS/vorher-aktiv" 2>/dev/null || echo '-')"
if [ $JA = 0 ]; then
  read -r -p "Fortfahren? [j/N] " a
  case "$a" in j|J|ja|Ja|y|Y) ;; *) echo "Abgebrochen."; exit 1 ;; esac
fi

/usr/local/sbin/piager-update sichern vor-deinstallation 2>/dev/null || true
for u in piager-update.path piager-update.service piager-nfs-zeitplan.timer piager-nfs-zeitplan.service piager-nfs.service \
         piager-nextion.service piager-mi.service piager-web.service piager-regelung.service piager-wlan.service; do
  systemctl disable --now "$u" >/dev/null 2>&1 || true
  rm -f "/etc/systemd/system/$u"
done
# Hotspot der Neufassung (piager-wlan) abbauen
nmcli connection down pi-ager-hotspot >/dev/null 2>&1 || true
iw dev ap0 del >/dev/null 2>&1 || true
rm -f /etc/NetworkManager/system-connections/pi-ager-hotspot.nmconnection
nmcli connection reload >/dev/null 2>&1 || true
nmcli device connect wlan0 >/dev/null 2>&1 || true
systemctl daemon-reload
rm -f /usr/local/sbin/piager-update /usr/local/bin/piager-mi-suchen

if [ -s "$BASIS/vorher-aktiv" ]; then
  while read -r d; do
    [ -n "$d" ] || continue
    systemctl enable --now "$d" >/dev/null 2>&1 && echo "  $d wieder aktiv" || echo "  $d konnte nicht gestartet werden"
  done < "$BASIS/vorher-aktiv"
  mv "$BASIS/vorher-aktiv" "$BASIS/vorher-aktiv.erledigt-$(date +%Y%m%d%H%M%S)"
fi
# Entschlacken (install.sh 1c) zuruecknehmen - Boot-Konfiguration nur mit Hinweis
if [ -s "$BASIS/entschlackt" ]; then
  while read -r e; do
    case "$e" in
      user:*) systemctl --global enable "${e#user:}" >/dev/null 2>&1 || true ;;
      cron:*) [ -f "/etc/cron.d/${e#cron:}.vor-piager" ] && mv "/etc/cron.d/${e#cron:}.vor-piager" "/etc/cron.d/${e#cron:}" ;;
      cloud-init) rm -f /etc/cloud/cloud-init.disabled ;;
      journald) rm -f /etc/systemd/journald.conf.d/90-piager.conf; systemctl restart systemd-journald || true ;;
      watchdog) rm -f /etc/systemd/system.conf.d/90-piager-watchdog.conf; systemctl daemon-reexec || true ;;
      boot) echo "  config.txt: Ton/Grafikspeicher/Kamera wurden geändert, Sicherung $(ls -t /boot/firmware/config.txt.vor-entschlacken-* 2>/dev/null | tail -1)" ;;
      *) systemctl enable --now "$e" >/dev/null 2>&1 || true ;;
    esac
  done < "$BASIS/entschlackt"
  mv "$BASIS/entschlackt" "$BASIS/entschlackt.erledigt-$(date +%Y%m%d%H%M%S)"
  echo "  Systemdienste, die install.sh abgeschaltet hatte, sind wieder an."
fi
echo "Fertig. Daten und Programm liegen weiter in $BASIS, /etc/pi-ager und /var/lib/pi-ager."
echo "Die Boot-Konfiguration (Block „Pi-Ager“ in config.txt) bleibt – sie entspricht dem Pi-Ager-Image des Originals."
