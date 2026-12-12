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
         piager-nextion.service piager-mi.service piager-web.service piager-regelung.service; do
  systemctl disable --now "$u" >/dev/null 2>&1 || true
  rm -f "/etc/systemd/system/$u"
done
systemctl daemon-reload
rm -f /usr/local/sbin/piager-update /usr/local/bin/piager-mi-suchen

if [ -s "$BASIS/vorher-aktiv" ]; then
  while read -r d; do
    [ -n "$d" ] || continue
    systemctl enable --now "$d" >/dev/null 2>&1 && echo "  $d wieder aktiv" || echo "  $d konnte nicht gestartet werden"
  done < "$BASIS/vorher-aktiv"
  mv "$BASIS/vorher-aktiv" "$BASIS/vorher-aktiv.erledigt-$(date +%Y%m%d%H%M%S)"
fi
echo "Fertig. Daten und Programm liegen weiter in $BASIS, /etc/pi-ager und /var/lib/pi-ager."
echo "Die Boot-Konfiguration (Block „Pi-Ager“ in config.txt) bleibt – sie entspricht dem Pi-Ager-Image des Originals."
