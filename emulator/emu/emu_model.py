"""Pi-Ager-Emulator: einfaches Schrankmodell (nur Testumgebung piager-dev).
Relais sind aktiv LOW wie beim Original-Relaisboard (Pin 0 = Relais an)."""
import json, os, threading, time

RAUM_T = float(os.environ.get("EMU_RAUM_T", "20"))       # Umgebung °C
RAUM_RH = float(os.environ.get("EMU_RAUM_RH", "55"))     # Umgebung %
TEMPO = float(os.environ.get("EMU_TEMPO", "1"))          # Zeitraffer
RH_MAX = float(os.environ.get("EMU_RH_MAX", "95"))       # mehr schafft der Befeuchter im Schrank nicht
STATUS = os.environ.get("EMU_STATUS", "/var/www/emu/status.json")

# Eingänge im Normalzustand: USV-Akku ok (11), Netz da (26), Türkontakt geschlossen = Tür zu (22, aktiv LOW).
# Für Tests überschreibbar in /var/www/emu/eingaenge.json, z. B. {"26": 0} = Stromausfall.
EINGAENGE = {11: 1, 26: 1, 22: 0}
EINGAENGE_DATEI = os.path.join(os.path.dirname(STATUS), "eingaenge.json")

RELAIS = {3: "heizung", 4: "kompressor", 18: "befeuchter", 23: "abluft",
          24: "umluft", 25: "uv", 8: "licht", 7: "entfeuchter", 13: "summer"}

class Modell:
    def __init__(self):
        self.lock = threading.Lock()
        self.pins = {}          # gpio -> Pegel
        self.modus = {}         # gpio -> "in"/"out"
        self.t = 4.0            # Schranktemperatur
        self.rh = 80.0          # Schrankfeuchte
        self.schaltungen = []   # letzte Relaisschaltungen
        self._zuletzt = time.time()
        threading.Thread(target=self._lauf, daemon=True).start()

    def eingang(self, gpio):
        try:
            with open(EINGAENGE_DATEI) as f:
                ueber = {int(k): int(v) for k, v in json.load(f).items()}
        except (OSError, ValueError):
            ueber = {}
        return ueber.get(gpio, EINGAENGE.get(gpio, self.pins.get(gpio, 0)))

    def relais_an(self, gpio):
        if self.modus.get(gpio) != "out":
            return False
        if gpio == 13:                      # Summer: aktiv HIGH
            return self.pins.get(gpio, 0) == 1
        return self.pins.get(gpio, 1) == 0

    def setze(self, gpio, wert):
        with self.lock:
            alt = self.pins.get(gpio)
            self.pins[gpio] = 1 if wert else 0
            if gpio in RELAIS and alt is not None and alt != self.pins[gpio]:
                self.schaltungen.append([time.strftime("%H:%M:%S"), RELAIS[gpio], "an" if self.relais_an(gpio) else "aus"])
                self.schaltungen = self.schaltungen[-30:]

    def _schritt(self, dt_min):
        an = lambda name: any(self.relais_an(g) for g, n in RELAIS.items() if n == name)
        dT = 0.03 * (RAUM_T - self.t)                     # Wärmeeintrag durch die Wand
        if an("kompressor"): dT -= 0.35
        if an("heizung"):    dT += 0.45
        if an("abluft"):     dT += 0.05 * (RAUM_T - self.t)
        drh = 0.4 * (82 - self.rh) / 10                    # Fleisch gibt Feuchte ab
        if an("befeuchter"): drh += 2.5 * max(0.0, min(1.0, (RH_MAX - self.rh) / 4.0))   # flacht vor RH_MAX ab
        if an("kompressor"): drh -= 1.2                    # Verdampfer entfeuchtet
        if an("entfeuchter"): drh -= 1.5
        if an("abluft"):     drh += 0.15 * (RAUM_RH - self.rh)
        self.t += dT * dt_min
        self.rh = min(99.0, max(20.0, self.rh + drh * dt_min))

    def _lauf(self):
        while True:
            time.sleep(1)
            jetzt = time.time()
            with self.lock:
                self._schritt((jetzt - self._zuletzt) / 60.0 * TEMPO)
                self._zuletzt = jetzt
                zustand = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "temperatur": round(self.t, 2),
                           "feuchte": round(self.rh, 1), "tempo": TEMPO,
                           "relais": {n: self.relais_an(g) for g, n in RELAIS.items()},
                           "schaltungen": self.schaltungen[-15:],
                           "pins": {str(g): (self.pins.get(g, 1) if self.modus.get(g) == "out" else self.eingang(g))
                                    for g in set(self.pins) | set(EINGAENGE)}}
            try:
                os.makedirs(os.path.dirname(STATUS), exist_ok=True)
                tmp = STATUS + ".tmp"
                with open(tmp, "w") as f: json.dump(zustand, f)
                os.replace(tmp, STATUS)
            except OSError:
                pass

modell = Modell()
