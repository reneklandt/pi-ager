#!/bin/sh
# Emulator: Pi-Ager-Backend (main.py) mit nachgebildeter Hardware, danach Apache
/var/sudowebscript.sh startmain
exec apache2-foreground
