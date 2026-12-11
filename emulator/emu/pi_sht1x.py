"""Platzhalter für pi_sht1x (SHT75 wird im Emulator nicht nachgebildet)."""
class SHT1x:
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def read_temperature(self): raise OSError("SHT75 im Emulator nicht verfügbar")
    def read_humidity(self, *a): raise OSError("SHT75 im Emulator nicht verfügbar")
