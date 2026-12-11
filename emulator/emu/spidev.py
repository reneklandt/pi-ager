"""Nachbildung von spidev für den MCP3204 (NTC-Fühler): liefert 0 = kein Fühler."""
class SpiDev:
    def __init__(self, bus=None, device=None): self.max_speed_hz = 0; self.mode = 0
    def open(self, bus, device): pass
    def close(self): pass
    def xfer2(self, daten): return [0] * len(daten)
    def xfer(self, daten): return [0] * len(daten)
