"""Nachbildung von smbus2 mit SHT3x/SHT85 (0x44/0x45) und AHT2x/AHT30 (0x38/0x39)."""
import random
from emu_model import modell

def _crc(daten):
    crc = 0xFF
    for b in daten:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) if crc & 0x80 else (crc << 1)
        crc &= 0xFF
    return crc

class i2c_msg:
    def __init__(self, adresse, flags, daten):
        self.addr, self.flags, self.buf = adresse, flags, list(daten)
    @classmethod
    def write(cls, adresse, daten): return cls(adresse, 0, daten)
    @classmethod
    def read(cls, adresse, laenge): return cls(adresse, 1, [0] * laenge)
    def __iter__(self): return iter(self.buf)
    def __len__(self): return len(self.buf)
    def __bytes__(self): return bytes(self.buf)

class SMBus:
    def __init__(self, bus=None, force=False):
        self.bus = bus
        self.letzter = {}
    def close(self): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def _werte(self):
        with modell.lock:
            return modell.t + random.uniform(-0.05, 0.05), modell.rh + random.uniform(-0.2, 0.2)
    def i2c_rdwr(self, *msgs):
        for m in msgs:
            if m.addr not in (0x44, 0x45, 0x38, 0x39):
                raise OSError(121, "Remote I/O error")
            if m.flags == 0:
                self.letzter[m.addr] = m.buf
                continue
            t, rh = self._werte()
            if m.addr in (0x44, 0x45):
                if self.letzter.get(m.addr) == [0xf3, 0x2d]:
                    d = [0x00, 0x00]; m.buf[:3] = d + [_crc(d)]
                else:
                    rt = max(0, min(65535, int((t + 45) / 175 * 65535)))
                    rr = max(0, min(65535, int(rh / 100 * 65535)))
                    a, b = [rt >> 8, rt & 0xFF], [rr >> 8, rr & 0xFF]
                    m.buf[:6] = a + [_crc(a)] + b + [_crc(b)]
            else:
                if len(m.buf) == 1:
                    m.buf[0] = 0x18          # kalibriert, nicht beschäftigt
                else:
                    h = int(rh / 100 * (1 << 20)) & 0xFFFFF
                    tt = int((t + 50) / 200 * (1 << 20)) & 0xFFFFF
                    d = [0x18, (h >> 12) & 0xFF, (h >> 4) & 0xFF, ((h & 0xF) << 4) | ((tt >> 16) & 0xF), (tt >> 8) & 0xFF, tt & 0xFF]
                    m.buf[:7] = d + [_crc(d)]
    # Einfache SMBus-Aufrufe (werden vom Pi-Ager kaum genutzt)
    def write_byte(self, a, v, force=None): pass
    def read_byte(self, a, force=None): return 0
    def write_i2c_block_data(self, a, r, d, force=None): self.letzter[a] = [r] + list(d)
    def read_i2c_block_data(self, a, r, n, force=None): return [0] * n
