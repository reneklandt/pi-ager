"""Nachbildung von RPi.GPIO für den Pi-Ager-Emulator."""
from emu_model import modell
BCM, BOARD = 11, 10
OUT, IN = 0, 1
LOW, HIGH = 0, 1
PUD_OFF, PUD_DOWN, PUD_UP = 20, 21, 22
RISING, FALLING, BOTH = 31, 32, 33
RPI_INFO = {"P1_REVISION": 3, "TYPE": "Emulator", "MANUFACTURER": "Emulator", "PROCESSOR": "Emulator", "RAM": "4G", "REVISION": "c03112"}
RPI_REVISION = 3
VERSION = "0.7.1-emu"
_modus = None
def setmode(m):
    global _modus; _modus = m
def getmode(): return _modus
def setwarnings(flag): pass
def setup(kanal, richtung, pull_up_down=PUD_OFF, initial=None):
    for k in (kanal if isinstance(kanal, (list, tuple)) else [kanal]):
        modell.modus[k] = "out" if richtung == OUT else "in"
        if richtung == OUT:
            modell.setze(k, modell.pins.get(k, 1) if initial is None else (1 if initial else 0))
        else:
            # Eingänge: Schalter/USV/Strom mit Pull-up = HIGH (nicht betätigt)
            modell.pins.setdefault(k, 1 if pull_up_down == PUD_UP else 0)
def output(kanal, wert):
    ks = kanal if isinstance(kanal, (list, tuple)) else [kanal]
    ws = wert if isinstance(wert, (list, tuple)) else [wert] * len(ks)
    for k, w in zip(ks, ws): modell.setze(k, 1 if w else 0)
def input(kanal):
    if modell.modus.get(kanal) == "out":
        return modell.pins.get(kanal, 1)
    return modell.eingang(kanal)
def cleanup(kanal=None): pass
def gpio_function(kanal): return OUT if modell.modus.get(kanal) == "out" else IN
def add_event_detect(*a, **k): pass
def remove_event_detect(*a, **k): pass
def add_event_callback(*a, **k): pass
def event_detected(*a, **k): return False
def wait_for_edge(*a, **k): return None
class PWM:
    def __init__(self, kanal, frequenz): self.kanal = kanal
    def start(self, dc): pass
    def ChangeDutyCycle(self, dc): pass
    def ChangeFrequency(self, f): pass
    def stop(self): pass
