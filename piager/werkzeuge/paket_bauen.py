# -*- coding: utf-8 -*-
"""
Installationspaket bauen:  python3 -m piager.werkzeuge.paket_bauen [zielordner]   (Standard: dist/)

Ergebnis: pi-ager-<version>.tar.gz und SHA256SUMS
  pi-ager-<version>/install.sh, deinstallieren.sh, INSTALLATION.md, LICENSE
  pi-ager-<version>/piager/...   (ohne __pycache__, ohne paket/)
"""
import hashlib
import io
import os
import sys
import tarfile
import time

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAKET = os.path.join(WURZEL, 'piager')


def bauen(ziel):
    version = open(os.path.join(PAKET, 'VERSION')).read().strip()
    oben = f'pi-ager-{version}'
    os.makedirs(ziel, exist_ok=True)
    datei = os.path.join(ziel, oben + '.tar.gz')
    zeit = int(time.time())

    def info(name, groesse, ausfuehrbar=False):
        i = tarfile.TarInfo(f'{oben}/{name}')
        i.size, i.mtime, i.mode, i.uname, i.gname = groesse, zeit, 0o755 if ausfuehrbar else 0o644, 'root', 'root'
        return i

    def hinzu(tar, quelle, name):
        daten = open(quelle, 'rb').read()
        tar.addfile(info(name, len(daten), os.access(quelle, os.X_OK)), io.BytesIO(daten))

    with tarfile.open(datei, 'w:gz') as tar:
        for n in ('install.sh', 'deinstallieren.sh', 'INSTALLATION.md'):
            hinzu(tar, os.path.join(PAKET, 'paket', n), n)
        hinzu(tar, os.path.join(WURZEL, 'LICENSE'), 'LICENSE')
        for wurzel, ordner, dateien in os.walk(PAKET):
            rel = os.path.relpath(wurzel, WURZEL)
            ordner[:] = sorted(o for o in ordner if o not in ('__pycache__', 'paket'))
            for d in sorted(dateien):
                if d.endswith(('.pyc', '.pyo')):
                    continue
                hinzu(tar, os.path.join(wurzel, d), os.path.join(rel, d))
        # Display-Firmware des Originals je Typ (var/www/nextion/<Typ>/pi-ager.tft) wie im Original mitliefern
        from .update import DISPLAY_TYPEN
        for typ in DISPLAY_TYPEN.values():
            quelle = os.path.join(WURZEL, 'var', 'www', 'nextion', typ, 'pi-ager.tft')
            if os.path.isfile(quelle):
                hinzu(tar, quelle, f'piager/display/{typ}.tft')
    summe = hashlib.sha256(open(datei, 'rb').read()).hexdigest()
    with open(os.path.join(ziel, 'SHA256SUMS'), 'w') as f:
        f.write(f'{summe}  {os.path.basename(datei)}\n')
    return datei, summe


if __name__ == '__main__':
    d, s = bauen(sys.argv[1] if len(sys.argv) > 1 else os.path.join(WURZEL, 'dist'))
    print(d)
    print('sha256', s)
