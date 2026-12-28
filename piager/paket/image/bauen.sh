#!/bin/bash
# Fertiges SD-Karten-Image bauen: Raspberry Pi OS Lite (64 Bit, Trixie) mit installiertem Pi-Ager, eigenem WLAN
# und automatischer Display-Erkennung.   (neu 28.12.2026)
#
#   sudo ./bauen.sh RASPIOS.img[.xz] PI-AGER-PAKET.tar.gz ZIEL.img
#
# Braucht Linux mit losetup, e2fsprogs, fdisk, unshare und etwa 7 GB Platz neben ZIEL.img. Auf einem PC (x86) dazu
# qemu-aarch64 als binfmt mit Schalter F, z. B. Debian-Paket qemu-user-binfmt.
# Das Ergebnis ist ein einfaches .img für Win32 Disk Imager, balenaEtcher, Raspberry Pi Imager oder dd.
# Auf der Karte stehen keine Schlüssel und keine persönlichen Daten: SSH-Schlüssel, Rechnerkennung und der
# Sitzungsschlüssel der Weboberfläche entstehen erst beim ersten Start.
set -euo pipefail
[ $# = 3 ] && [ "$(id -u)" = 0 ] || { sed -n 2,13p "$0"; exit 1; }
HIER=$(cd "$(dirname "$0")" && pwd); QUELLE=$(realpath "$1"); PAKET=$(realpath "$2"); ZIEL=$(realpath -m "$3")
PLUS_MB=${PLUS_MB:-1400}; RESERVE_MB=${RESERVE_MB:-250}
[ ! -e "$ZIEL" ] || { echo "$ZIEL gibt es schon"; exit 1; }
R=$(mktemp -d "$(dirname "$ZIEL")/wurzel-XXXXXX"); LOOP=""
aufraeumen() {
  mountpoint -q "$R/boot/firmware" && umount "$R/boot/firmware"
  mountpoint -q "$R" && umount "$R"
  [ -z "$LOOP" ] || losetup -d "$LOOP" 2>/dev/null || true
  LOOP=""; rmdir "$R" 2>/dev/null || true
}
trap aufraeumen EXIT
schritt() { echo; echo "=== $*"; }

schritt "Basis entpacken und vergrößern"
case "$QUELLE" in *.xz) xz -dc "$QUELLE" > "$ZIEL" ;; *) cp --sparse=always "$QUELLE" "$ZIEL" ;; esac
truncate -s +"${PLUS_MB}M" "$ZIEL"
echo ', +' | sfdisk -q -N 2 "$ZIEL"
LOOP=$(losetup -fP --show "$ZIEL")
e2fsck -fp "${LOOP}p2" || [ $? -le 1 ]
resize2fs "${LOOP}p2" >/dev/null
mount "${LOOP}p2" "$R"; mount "${LOOP}p1" "$R/boot/firmware"

# eigener PID- und Mount-Namensraum: die Installation sieht die Prozesse des Bau-Rechners nicht, und alles, was sie
# startet oder einhängt, ist danach weg. /dev nur mit dem Nötigsten.
im_image() {
  unshare --mount --pid --fork --propagation private bash -euc '
    R=$1; shift
    mount -t proc proc "$R/proc"; mount -t tmpfs tmpfs "$R/run"; mount -t tmpfs tmpfs "$R/tmp"; mount -t tmpfs tmpfs "$R/dev"
    for g in null zero full random urandom tty; do touch "$R/dev/$g"; mount --bind "/dev/$g" "$R/dev/$g"; done
    mkdir "$R/dev/pts" "$R/dev/shm"; mount -t devpts devpts "$R/dev/pts" -o newinstance,ptmxmode=0666; ln -s pts/ptmx "$R/dev/ptmx"
    ln -s /proc/self/fd "$R/dev/fd"
    mkdir "$R/run/paket"; [ -z "$PAKET" ] || tar xzf "$PAKET" -C "$R/run/paket"
    exec chroot "$R" /usr/bin/env -i HOME=/root PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin LC_ALL=C.UTF-8 \
      DEBIAN_FRONTEND=noninteractive SYSTEMD_OFFLINE=1 PIP_NO_CACHE_DIR=1 "$@"' _ "$R" "$@"
}
export PAKET

schritt "Pi-Ager installieren"
mv "$R/etc/resolv.conf" "$R/etc/resolv.conf.bau" 2>/dev/null || true
cp -L /etc/resolv.conf "$R/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$R/usr/sbin/policy-rc.d"; chmod 755 "$R/usr/sbin/policy-rc.d"
im_image bash -euc 'cd /run/paket/*/; ./install.sh --ja --port 80'

schritt "Nicht benötigte Pakete entfernen"
# Übersetzer (oben für DHT-/SHT75-Bibliotheken gebraucht), Kernel und Bootloader-Werkzeug nur für Pi 4/5, Firmware für
# WLAN-Sticks, Fernzugriff, Dateisystem- und Entwicklerwerkzeuge, cloud-init (dafür gibt es pi-ager.txt)
# initramfs von Raspberry Pi OS behalten: es vergrößert die Karte beim ersten Start und passt sich sonst dem Bau-Rechner an
sed -i 's/^update_initramfs=.*/update_initramfs=no/' "$R/etc/initramfs-tools/update-initramfs.conf"
im_image bash -euc '
  weg=$(dpkg-query -W -f="\${Package}\n" | grep -E "^(rpi-connect-lite|mkvtoolnix|gdb|rpi-eeprom|rpieepromab|flashrom|rpi-usb-gadget|rpi-update|raspinfo|linux-(image|headers|base|kbuild)-.*|linux-libc-dev|gcc.*|g\+\+.*|cpp.*|build-essential|binutils.*|make|patch|pahole|libc6-dev|libc-dev-bin|libstdc\+\+-.*-dev|libgcc-.*-dev|libpython3.*-dev|python3.*-dev|manpages.*|man-db|python3-typeshed|firmware-(atheros|mediatek|libertas|realtek)|strace|ncdu|vim-common|vim-tiny|ntfs-3g|cifs-utils|7zip|p7zip-full|apt-listchanges|pastebinit|ssh-import-id|sq|udisks2|usb-modeswitch.*|libmtp-runtime|network-manager-l10n|python3-gpiozero|dpkg-dev|zlib1g-dev|libexpat1-dev|pkgconf.*|pkg-config|luajit|lua5.1|eject|read-edid|kms\+\+-utils|dmidecode|cloud-init|cloud-guest-utils)$" \
    | grep -vE "^(linux-(image|base)-(rpi-v8|.*\+rpt-rpi-v8)|gcc-14-base)$")
  apt-mark manual linux-image-rpi-v8 >/dev/null
  apt-get -y -q purge --autoremove $weg; apt-get clean
  for p in linux-image-rpi-v8 raspi-firmware firmware-brcm80211 bluez-firmware network-manager dnsmasq-base wpasupplicant iw wireless-tools rfkill \
           wireless-regdb raspi-config raspberrypi-sys-mods raspberrypi-net-mods rpi-swap openssh-server sudo parted fswebcam bluez nfs-common rpicam-apps-lite \
           python3-rpi-lgpio python3-spidev python3-serial python3-bleak python3-paho-mqtt python3-smbus2 python3-cryptography python3-flask python3-gunicorn; do
    dpkg -s $p >/dev/null || { echo "Paket $p fehlt nach dem Aufräumen"; exit 1; }; done
  cd /opt/piager/aktuell; PIAGER_HARDWARE=sim /opt/piager/venv/bin/python -c "
import piager.core.dienst, piager.core.nextion, piager.web.app, piager.werkzeuge.update, piager.werkzeuge.erststart, piager.werkzeuge.hotspot
import bleak, serial, spidev, smbus2, cryptography, paho.mqtt.client, sysv_ipc, lgpio"
  rm -rf /etc/pi-ager/web.json /run/pi-ager'
sed -i 's/^update_initramfs=.*/update_initramfs=yes/' "$R/etc/initramfs-tools/update-initramfs.conf"
[ -s "$R/boot/firmware/initramfs8" ] && [ -s "$R/boot/firmware/kernel8.img" ]
rm -rf "$R/etc/cloud" "$R/var/lib/cloud"
rm -f "$R/usr/sbin/policy-rc.d" "$R/etc/resolv.conf"
mv "$R/etc/resolv.conf.bau" "$R/etc/resolv.conf" 2>/dev/null || true

schritt "Erster Start, WLAN und Display vorbereiten"
B="$R/boot/firmware"
touch "$R/var/lib/pi-ager/erststart-offen" "$R/var/lib/pi-ager/display-offen"
sed 's/$/\r/' "$HIER/pi-ager.txt" > "$B/pi-ager.txt"           # Zeilenenden für den Windows-Editor
im_image systemctl enable piager-erststart.service piager-display.service
# Grundeinstellung des Images: Accesspoint immer an (install.sh: nur als Ersatz)
im_image bash -euc 'cd /opt/piager/aktuell; umask 002
  /opt/piager/venv/bin/python -c "from piager.settings import store; store.aendern({\"wlan\": {\"hotspot\": \"dauerhaft\"}})"
  chgrp -R www-data /etc/pi-ager; chmod 660 /etc/pi-ager/settings.json; chmod 664 /etc/pi-ager/.lock'
# Raspberry Pi OS sperrt das WLAN, bis ein Land gewählt ist
sed -i '1 s/$/ cfg80211.ieee80211_regdom=DE/' "$B/cmdline.txt"
echo 'options rfkill default_state=1' > "$R/etc/modprobe.d/rfkill_default.conf"
rm -f "$R"/var/lib/systemd/rfkill/*:wlan
sed -i 's/^WirelessEnabled=.*/WirelessEnabled=true/' "$R/var/lib/NetworkManager/NetworkManager.state"
# Der Benutzerdialog wartet sonst am Bildschirm auf eine Eingabe und der Start wird nie fertig
mkdir -p "$R/etc/systemd/system/userconfig.service.d"
printf '[Unit]\nConditionPathExists=|/boot/firmware/userconf\nConditionPathExists=|/boot/firmware/userconf.txt\n' \
  > "$R/etc/systemd/system/userconfig.service.d/pi-ager.conf"
# Beim ersten Start schaltet systemd sonst alles ein, was nicht ausdrücklich gesperrt ist (Presets), auch SSH und die
# Dienste, die install.sh abgeschaltet hat. erststart.py entfernt die Datei danach.
mkdir -p "$R/etc/systemd/system-preset"; echo 'disable *' > "$R/etc/systemd/system-preset/00-pi-ager-erststart.preset"
echo pi-ager > "$R/etc/hostname"
sed -i '/^127\.0\.1\.1/d' "$R/etc/hosts"; printf '127.0.1.1\tpi-ager\n' >> "$R/etc/hosts"
ln -sf /usr/share/zoneinfo/Europe/Berlin "$R/etc/localtime"; echo Europe/Berlin > "$R/etc/timezone"
# install.sh richtet den Watchdog nur ein, wenn /dev/watchdog da ist
mkdir -p "$R/etc/systemd/system.conf.d"
printf '# Pi-Ager (install.sh): Hardware-Watchdog\n[Manager]\nRuntimeWatchdogSec=15s\nRebootWatchdogSec=2min\n' \
  > "$R/etc/systemd/system.conf.d/90-piager-watchdog.conf"
grep -qx watchdog "$R/opt/piager/entschlackt" || echo watchdog >> "$R/opt/piager/entschlackt"

schritt "Schreibvorgänge auf der SD-Karte verringern"
# Schon durch install.sh: Protokoll höchstens 20 MB, keine täglichen Paketlisten und Handbuch-Indizes
# Auslagern nur in den Arbeitsspeicher (zram), sonst legt Raspberry Pi OS zusätzlich /var/swap auf der Karte an
mkdir -p "$R/etc/rpi/swap.conf.d"; printf '[Main]\nMechanism=zram\n' > "$R/etc/rpi/swap.conf.d/90-pi-ager.conf"
# Änderungen gesammelt alle 60 s statt alle 5 s schreiben. Einstellungen speichert der Pi-Ager weiter sofort (fsync)
sed -i -E '/[[:space:]]\/[[:space:]]+ext4/ s/defaults,noatime/defaults,noatime,commit=60/' "$R/etc/fstab"
grep -q 'noatime,commit=60' "$R/etc/fstab"
im_image bash -euc 'for d in dpkg-db-backup.timer rpcbind.service rpcbind.socket; do systemctl disable $d; done'

schritt "Aufräumen"
: > "$R/opt/piager/vorher-aktiv"        # im chroot meldet systemctl jeden Dienst als aktiv, auch das Original
rm -f "$B"/user-data "$B"/meta-data "$B"/network-config "$B"/*.vor-piager-* "$B"/*.vor-entschlacken-*
rm -rf "$R"/var/lib/pi-ager/sicherungen/* "$R"/var/log/journal/* "$R"/var/lib/apt/lists/* "$R"/var/cache/apt/*.bin \
  "$R"/root/.cache "$R"/root/.bash_history "$R"/var/log/apt/* "$R"/var/log/dpkg.log
rm -f "$R"/etc/ssh/ssh_host_* "$R/etc/pi-ager/web.json" "$R/etc/pi-ager/sicherung.key" "$R/var/lib/systemd/random-seed"
# „uninitialized“ (nicht leer!) ist für systemd der erste Start: Karte vergrößern, SSH-Schlüssel erzeugen
rm -f "$R/etc/machine-id" "$R/var/lib/dbus/machine-id"; echo uninitialized > "$R/etc/machine-id"; chmod 444 "$R/etc/machine-id"
touch "$R/usr/lib/clock-epoch"                                 # ohne Internet startet die Uhr mit dem Baudatum

schritt "Verkleinern"
fstrim "$R"; umount "$B"; umount "$R"            # freie Blöcke leeren, dann lässt sich das Image gut packen
e2fsck -fp "${LOOP}p2" || [ $? -le 1 ]
BLOECKE=$(resize2fs -P "${LOOP}p2" 2>/dev/null | awk '{print $NF}')
BLOECKE=$((BLOECKE + RESERVE_MB * 256))
resize2fs "${LOOP}p2" "$BLOECKE" >/dev/null
START=$(sfdisk -J "$ZIEL" | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"])')
losetup -d "$LOOP"; LOOP=""
echo ", $((BLOECKE * 8))" | sfdisk -q -N 2 "$ZIEL"
truncate -s $(((START + BLOECKE * 8) * 512)) "$ZIEL"
sfdisk -l "$ZIEL"
echo "Fertig: $ZIEL"
