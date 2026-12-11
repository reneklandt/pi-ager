#!/bin/bash
# Ersatz für /var/sudowebscript.sh im Emulator: nur main.py starten/stoppen, alles andere protokollieren
LOG=/var/log/piager-emu.log
# EMU_*-Variablen des Containers übernehmen (sudo setzt die Umgebung zurück)
while IFS= read -r zeile; do export "$zeile"; done < <(tr "\0" "\n" </proc/1/environ | grep "^EMU_")
export EMU_TEMPO=${EMU_TEMPO:-1}
export PIAGER_KALIB_TEMPO=${PIAGER_KALIB_TEMPO:-$EMU_TEMPO}   # Feuchtemessung im selben Zeitraffer
case "$1" in
  startmain)
    pgrep -f "python3 /opt/pi-ager/main.py" >/dev/null || \
      (cd /opt/pi-ager && PYTHONPATH=/emu setsid python3 /opt/pi-ager/main.py >>/var/log/piager-main.log 2>&1 </dev/null &) ;;
  pkillmain)
    pkill -f "python3 /opt/pi-ager/main.py"
    for i in $(seq 1 30); do pgrep -f "python3 /opt/pi-ager/main.py" >/dev/null || break; sleep 1; done ;;
  grepmain)  ps ax | grep -v grep | grep main.py ;;
  *) echo "$(date '+%F %T') nicht emuliert: $*" >> $LOG ;;
esac
