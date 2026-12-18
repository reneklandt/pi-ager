# -*- coding: utf-8 -*-
"""
Firmware (.tft) auf ein Nextion-Display uebertragen, wie im Original (piager_upload_firmware.py, Admin →
„Nextion Display Firmware“ mit Fortschrittsbalken).

Eigene Umsetzung des Nextion-Upload-Protokolls v1.1 mit pyserial, ohne das pip-Paket „nextion“: dessen
Version 3.0.0 bricht beim Upload mit einem TypeError ab und meldet trotzdem Erfolg (Exit-Code 0).

Ablauf (https://nextion.tech/2017/12/08/nextion-hmi-upload-protocol-v1-1/):
  1. Baudraten durchprobieren: Leerbefehl, dann „connect“ -> Antwort „comok …,<Modell>,…“
  2. sleep=0, usup=1, ussp=0 (Display wach halten)
  3. „whmi-wri <Groesse>,<Upload-Baud>,0“, Schnittstelle auf die Upload-Baudrate, Display antwortet 0x05
  4. in Bloecken zu 4096 Byte senden, nach jedem Block 0x05 abwarten
Danach startet das Display mit der neuen Firmware neu.

Am echten Pi-Ager (18.12.2026): Ein Block wurde erst nach mehr als 1,4 s bestaetigt (Flash-Sektor schreiben),
der Upload brach bei 94 % ab. Seitdem wartet der Uploader je Block bis zu QUITTUNG_FRIST s. Vor „connect“
wird das Display geweckt (thsp: nach 60 s ohne Beruehrung schlaeft es und ignoriert „connect“).
Bricht ein Upload ab, steckt das Display im Update-Modus; dann darf nichts anderes auf die Schnittstelle
schreiben (Fehler.im_upload), sonst landen die Bytes in der Firmware.
"""
import os
import time

EOL = b'\xff\xff\xff'
BAUDRATEN = (9600, 115200, 19200, 38400, 57600, 2400, 4800, 230400)
BLOCK = 4096
QUITTUNG_FRIST = 10.0      # s zusaetzlich zur Sendezeit je Block


class Fehler(Exception):
    def __init__(self, text, im_upload=False):
        super().__init__(text)
        self.im_upload = im_upload


def _serial(port, baud):
    import serial
    return serial.Serial(port, baud, timeout=0.05)


def _lesen_bis(s, ende, frist):
    """liest, bis 'ende' im Puffer steht oder die Frist (s) abgelaufen ist"""
    puffer, schluss = b'', time.monotonic() + frist
    while time.monotonic() < schluss:
        teil = s.read(64)
        if teil:
            puffer += teil
            if ende in puffer:
                break
    return puffer


def verbinden(port, baudraten=BAUDRATEN, serial_fabrik=_serial):
    """-> (Schnittstelle, Baudrate, Modell) oder Fehler"""
    for baud in baudraten:
        try:
            s = serial_fabrik(port, baud)
        except OSError as e:
            raise Fehler(f'Serielle Schnittstelle {port} nicht nutzbar: {e}')
        pause = (1000000 / baud + 30) / 1000
        try:
            s.write(b'DRAKJHSUYDGBNCJHGJKSHBDN' + EOL)    # aktives Protokoll verlassen
            time.sleep(pause)
            s.write(b'sleep=0' + EOL)                      # schlafendes Display wecken
            time.sleep(max(0.1, pause))
            s.reset_input_buffer()
            for nachricht in (b'connect', b'\xff\xffconnect'):
                s.write(nachricht + EOL)
                antwort = _lesen_bis(s, EOL, max(0.5, pause * 4))
                i = antwort.find(b'comok')
                if i >= 0:
                    teile = antwort[i:].split(EOL)[0].decode('ascii', 'replace').split(',')
                    modell = teile[2] if len(teile) > 2 else ''
                    return s, baud, modell
                time.sleep(pause)
        except OSError:
            pass
        s.close()
    raise Fehler('Das Display antwortet nicht. Kabel, Stromversorgung und Einstellung „serielle Schnittstelle“ '
                 'prüfen (RX/TX gekreuzt?).')


def flashen(datei, port='/dev/serial0', upload_baud=115200, typ=None, fortschritt=None, serial_fabrik=_serial,
            baudraten=BAUDRATEN, quittung_frist=QUITTUNG_FRIST):
    """datei = .tft; typ z. B. 'NX3224T024' (wird mit dem gemeldeten Modell verglichen);
    fortschritt(prozent) wird bei jedem ganzen Prozent aufgerufen"""
    groesse = os.path.getsize(datei)
    if groesse < 1024:
        raise Fehler('Die Firmware-Datei ist zu klein, keine gültige .tft-Datei.')
    s, baud, modell = verbinden(port, baudraten, serial_fabrik)
    try:
        if typ and modell and not modell.upper().startswith(typ.upper()):
            raise Fehler(f'Das Display meldet {modell}, die Firmware ist für {typ}. Display-Typ unter '
                         'Einstellungen → MQTT, Webcam, Display prüfen.')
        for befehl in (b'sleep=0', b'usup=1', b'ussp=0'):
            s.write(befehl + EOL)
            time.sleep(0.15)
        s.reset_input_buffer()
        s.write(b'whmi-wri %d,%d,0' % (groesse, upload_baud) + EOL)
        time.sleep(0.05)
        if upload_baud != baud:
            s.baudrate = upload_baud
        if b'\x05' not in _lesen_bis(s, b'\x05', 2.0):
            raise Fehler('Das Display hat den Upload nicht angenommen (keine Bereitschaftsmeldung).')
        gesendet, zuletzt = 0, -1
        with open(datei, 'rb') as f:
            while True:
                block = f.read(BLOCK)
                if not block:
                    break
                s.write(block)
                frist = len(block) * 12 / upload_baud + quittung_frist
                if b'\x05' not in _lesen_bis(s, b'\x05', frist):
                    raise Fehler(f'Übertragung bei {gesendet * 100 // groesse} % abgebrochen: keine Bestätigung '
                                 'vom Display. Das Display steckt im Update-Modus: Pi-Ager kurz stromlos machen '
                                 '(Display aus und wieder an), dann die Übertragung erneut starten.', im_upload=True)
                gesendet += len(block)
                p = gesendet * 100 // groesse
                if fortschritt and p != zuletzt:
                    zuletzt = p
                    fortschritt(p)
        return {'modell': modell, 'bytes': gesendet, 'baud': baud}
    finally:
        s.close()
