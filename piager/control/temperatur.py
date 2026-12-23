# -*- coding: utf-8 -*-
"""
Temperaturregelung (neu) - reine Rechenlogik ohne Hardware.

Warum neu: In der alten Automatik waren die Baender von Kuehlen und Heizen symmetrisch um
den Sollwert gelegt (Heizen aus erst bei Soll + Hysterese/2). Die Heizung schob die
Temperatur so ueber die Einschaltschwelle der Kuehlung, die Kuehlung danach unter die der
Heizung - beide wechselten sich ab ("Hochschaukeln"). Zusaetzlich liefen Kompressor und
Heizung nach dem Abschalten nach und verliessen das Band.

Prinzip jetzt:
1. Hauptrichtung (Kuehlen oder Heizen) aus der Aussentemperatur (mit 1 K Abstand, damit sie
   nicht flattert), ohne Aussensensor aus dem Temperaturverlauf in den Pausen.
2. Die Hauptrichtung regelt im Band Soll +/- primaere Hysterese/2.
3. Die Gegenrichtung greift erst bei Soll -/+ sekundaere Hysterese/2 ein und schaltet schon am
   Rand des Hauptbands wieder ab - nie ueber den Sollwert hinaus. Danach ist sie fuer die
   Wechselsperre blockiert.
4. Lernen: Nach jedem Ein- und Ausschalten wird der Nachlauf (wie weit die Temperatur danach
   noch weiterlief) gemessen. Alle lern_intervall Minuten werden die Schaltpunkte um hoechstens
   0,1 K (bei mittlerem Fehler ab 0,5 K: 0,3 K) so verschoben, dass die Temperatur das Band voll nutzt, ohne es zu verlassen - das
   ergibt die laengsten Zyklen. Gelernt wird je Aussentemperatur-Stufe (Abstand innen/aussen
   in 5-K-Schritten), weil der Nachlauf davon abhaengt.
5. Kompressorschutz: Mindestpause und Mindestlaufzeit.
6. Neustart des Regeldienstes (Update, Stromausfall): laufend()/fortsetzen() retten Schaltzeiten, offene
   Nachlaufmessungen und gesammelte Fehler. Lief der Kompressor beim Beenden, zaehlt das als Abschalten
   (Mindestpause gilt), und der unterbrochene Zyklus wird danach fortgesetzt statt bis zur Einschaltschwelle
   zu warten. Am echten Pi-Ager 18.12.2026: Kompressor nach einem Update 6 s spaeter wieder an, und jeder
   Neustart verwarf die laufende Lernmessung.
"""
from dataclasses import asdict, dataclass, field

KUEHLEN, HEIZEN = 'kuehlen', 'heizen'
LERN_SCHRITT = 0.1          # K je Intervall
LERN_SCHRITT_GROSS = 0.3    # K je Intervall, wenn der Fehler gross ist (ab LERN_GROSS_AB)
LERN_GROSS_AB = 0.5         # K mittlerer Fehler
LERN_VERSTAERKUNG = 0.5
RICHTUNG_ABSTAND = 1.0      # K Aussentemperatur um den Sollwert


@dataclass
class Beobachtung:
    """laufende Nachlaufmessung nach einem Schaltvorgang"""
    art: str            # 'ein' | 'aus'
    geraet: str         # KUEHLEN | HEIZEN
    ziel: float         # Bandgrenze, die die Temperatur gerade erreichen soll
    extrem: float
    stufe: str
    start: float


@dataclass
class TemperaturRegler:
    kuehlen: bool = False
    heizen: bool = False
    richtung: str = KUEHLEN
    gelernt: dict = field(default_factory=dict)       # {stufe: {'kuehlen_ein': x, 'kuehlen_aus': y, ...}}
    _seit: dict = field(default_factory=lambda: {KUEHLEN: -1e9, HEIZEN: -1e9})   # letzte Umschaltung
    _aus_seit: dict = field(default_factory=lambda: {KUEHLEN: -1e9, HEIZEN: -1e9})
    _beob: list = field(default_factory=list)
    _fehler: dict = field(default_factory=dict)       # {(stufe, schluessel): [fehler, ...]}
    _naechste_anpassung: float = None
    _drift: float = 0.0                                # gleitende Steigung in Pausen (K/h)
    _letzt: tuple = None
    _fortsetzen: dict = field(default_factory=dict)   # geraet -> True: Zyklus vor dem Neustart unterbrochen
    info: dict = field(default_factory=dict)

    # ---------------------------------------------------------------- Neustart
    def laufend(self):
        """Zustand fuer einen Neustart (JSON-faehig)"""
        return {'kuehlen': self.kuehlen, 'heizen': self.heizen, 'seit': dict(self._seit),
                'aus_seit': dict(self._aus_seit), 'beob': [asdict(b) for b in self._beob],
                'fehler': [[st, schl, liste] for (st, schl), liste in self._fehler.items()],
                'naechste_anpassung': self._naechste_anpassung}

    def fortsetzen(self, d, jetzt, gespeichert, max_alter=6 * 3600):
        """d = laufend() vom letzten Lauf, gespeichert = Zeitpunkt der Speicherung"""
        if not isinstance(d, dict) or gespeichert is None:
            return
        alter = jetzt - gespeichert
        if alter < 0 or alter > max_alter:
            return
        for g in (KUEHLEN, HEIZEN):
            aus = float((d.get('aus_seit') or {}).get(g, -1e9))
            if d.get(g):                       # lief beim Beenden: das Beenden war das Abschalten
                aus = max(aus, gespeichert)
                if alter <= 1800:
                    self._fortsetzen[g] = True
            self._aus_seit[g] = max(self._aus_seit[g], aus)
            self._seit[g] = max(self._seit[g], float((d.get('seit') or {}).get(g, -1e9)), aus)
        try:
            for st, schl, liste in d.get('fehler') or []:
                self._fehler.setdefault((str(st), str(schl)), []).extend(float(x) for x in liste)
            if alter <= 1800:
                # offene Messungen nur nach dem Abschalten; die eines unterbrochenen Laufs sind verfaelscht
                self._beob = [Beobachtung(**b) for b in d.get('beob') or []
                              if b.get('art') == 'aus' and not d.get(b.get('geraet'))]
            if d.get('naechste_anpassung'):
                self._naechste_anpassung = float(d['naechste_anpassung'])
        except (TypeError, ValueError):
            self._fehler, self._beob = {}, []

    # ---------------------------------------------------------------- Hilfen
    @staticmethod
    def stufe(t_aussen, soll):
        if t_aussen is None:
            return 'ohne'
        return str(int(round((t_aussen - soll) / 5.0)) * 5)

    def _lern(self, stufe, schluessel):
        """Gelerntes der Stufe; fehlt es noch, das der naechstgelegenen. Der Nachlauf aendert sich mit der Aussentemperatur
        nur wenig, ohne Wert schaltete der Kompressor an einer Stufengrenze ploetzlich viel zu spaet (23.12.2026)."""
        wert = self.gelernt.get(stufe, {}).get(schluessel)
        if wert is not None or stufe == 'ohne':
            return wert or 0.0
        nachbarn = [(abs(int(s) - int(stufe)), int(s), w[schluessel]) for s, w in self.gelernt.items()
                    if s != 'ohne' and schluessel in w]
        return min(nachbarn)[2] if nachbarn else 0.0

    def _richtung_bestimmen(self, jetzt, t, t_aussen, soll, p):
        if p['richtung'] in (KUEHLEN, HEIZEN):
            self.richtung = p['richtung']
            return
        if t_aussen is not None:
            if t_aussen > soll + RICHTUNG_ABSTAND:
                self.richtung = KUEHLEN
            elif t_aussen < soll - RICHTUNG_ABSTAND:
                self.richtung = HEIZEN
            return
        # ohne Aussensensor: Steigung in Pausen (beide aus) als gleitender Mittelwert
        if not self.kuehlen and not self.heizen and self._letzt is not None:
            t0, temp0 = self._letzt
            dt_h = (jetzt - t0) / 3600.0
            if 0 < dt_h < 0.1 and jetzt - max(self._aus_seit.values()) > 600:
                steigung = (t - temp0) / dt_h
                self._drift += (steigung - self._drift) * min(1.0, dt_h / 0.5)
                if self._drift > 0.05:
                    self.richtung = KUEHLEN
                elif self._drift < -0.05:
                    self.richtung = HEIZEN

    def schwellen(self, soll, t_aussen, p, modus):
        """Schaltpunkte {kuehlen_ein, kuehlen_aus, heizen_ein, heizen_aus} (None = Geraet nicht aktiv)"""
        h1, h2 = p['hysterese_primaer'], max(p['hysterese_sekundaer'], p['hysterese_primaer'])
        st = self.stufe(t_aussen, soll)
        oben, unten = soll + h1 / 2.0, soll - h1 / 2.0
        mindest = max(0.3, 0.3 * h1)
        s = {'kuehlen_ein': None, 'kuehlen_aus': None, 'heizen_ein': None, 'heizen_aus': None}

        # Versatz aus der Kennlinie (wie im Original: verschiebt Ein- und Ausschaltpunkt gemeinsam)
        vk, vh = p.get('offset_kuehlen', 0.0), p.get('offset_heizen', 0.0)

        def haupt_kuehlen():
            ein = oben - self._lern(st, 'kuehlen_ein') + vk
            aus = unten + self._lern(st, 'kuehlen_aus') + vk
            return ein, min(aus, ein - mindest)

        def haupt_heizen():
            ein = unten + self._lern(st, 'heizen_ein') + vh
            aus = oben - self._lern(st, 'heizen_aus') + vh
            return ein, max(aus, ein + mindest)

        if modus in (0, 1):
            s['kuehlen_ein'], s['kuehlen_aus'] = haupt_kuehlen()
        elif modus == 2:
            s['heizen_ein'], s['heizen_aus'] = haupt_heizen()
        else:
            if self.richtung == KUEHLEN:
                s['kuehlen_ein'], s['kuehlen_aus'] = haupt_kuehlen()
                s['heizen_ein'] = soll - h2 / 2.0 + vh
                s['heizen_aus'] = max(unten + vh, s['heizen_ein'] + mindest)
            else:
                s['heizen_ein'], s['heizen_aus'] = haupt_heizen()
                s['kuehlen_ein'] = soll + h2 / 2.0 + vk
                s['kuehlen_aus'] = min(oben + vk, s['kuehlen_ein'] - mindest)
        return s

    # ---------------------------------------------------------------- Lernen
    def _beobachten(self, jetzt, t):
        rest = []
        for b in self._beob:
            if b.art == 'aus':          # nach dem Abschalten laeuft die Temperatur weiter in Wirkrichtung
                weiter = t < b.extrem if b.geraet == KUEHLEN else t > b.extrem
                if weiter:
                    b.extrem = t
                umkehr = (t > b.extrem + 0.1) if b.geraet == KUEHLEN else (t < b.extrem - 0.1)
            else:                       # nach dem Einschalten laeuft sie noch entgegen
                weiter = t > b.extrem if b.geraet == KUEHLEN else t < b.extrem
                if weiter:
                    b.extrem = t
                umkehr = (t < b.extrem - 0.1) if b.geraet == KUEHLEN else (t > b.extrem + 0.1)
            if umkehr or jetzt - b.start > 3 * 3600:
                # Fehler > 0: Band verlassen -> Schaltpunkt frueher; < 0: Band nicht genutzt -> spaeter
                if b.geraet == KUEHLEN:
                    fehler = (b.ziel - b.extrem) if b.art == 'aus' else (b.extrem - b.ziel)
                else:
                    fehler = (b.extrem - b.ziel) if b.art == 'aus' else (b.ziel - b.extrem)
                self._fehler.setdefault((b.stufe, f'{b.geraet}_{b.art}'), []).append(fehler)
            else:
                rest.append(b)
        self._beob = rest

    def _anpassen(self, h1):
        grenze = 0.8 * h1
        for (st, schl), liste in self._fehler.items():
            if not liste:
                continue
            mittel = sum(liste) / len(liste)
            # Grosser Fehler (Schrank 18.12.2026: 1,3 K Nachlauf nach dem Kuehlen) -> bis 0,3 K je Intervall,
            # sonst haette das Ausgleichen rund 12 Zyklen gedauert. Kleine Fehler weiter fein in 0,1-K-Schritten.
            hoechstens = LERN_SCHRITT_GROSS if abs(mittel) >= LERN_GROSS_AB else LERN_SCHRITT
            schritt = max(-hoechstens, min(hoechstens, LERN_VERSTAERKUNG * mittel))
            wert = self._lern(st, schl)          # neue Stufe: beim Wert der Nachbarstufe anfangen
            self.gelernt.setdefault(st, {})
            # negativ = Schaltpunkt nach aussen (wenn der Versatz der Kennlinie mehr ausgleicht als noetig)
            self.gelernt[st][schl] = round(max(-grenze, min(grenze, wert + schritt)), 3)
        self._fehler = {}

    def _geschaltet(self, jetzt, geraet, an, t, soll, t_aussen, p, haupt):
        self._seit[geraet] = jetzt
        if not an:
            self._aus_seit[geraet] = jetzt
        if not p['lernen'] or not haupt:
            return
        h1 = p['hysterese_primaer']
        st = self.stufe(t_aussen, soll)
        if geraet == KUEHLEN:
            ziel = soll - h1 / 2.0 if not an else soll + h1 / 2.0
        else:
            ziel = soll + h1 / 2.0 if not an else soll - h1 / 2.0
        self._beob = [b for b in self._beob if b.geraet != geraet]
        self._beob.append(Beobachtung('ein' if an else 'aus', geraet, ziel, t, st, jetzt))

    # ---------------------------------------------------------------- Zyklus
    def schritt(self, jetzt, t, t_aussen, soll, p, modus, gesperrt=False):
        """
        jetzt: Sekunden (monoton), t: Innentemperatur, t_aussen: Aussentemperatur oder None,
        p: Gruppe 'temperatur' der Einstellungen, modus 0..4. Liefert (kuehlen, heizen).
        gesperrt: beide Geraete aus und nichts lernen (Abtauen, Tuer offen) - Pausen/Sperren laufen weiter.
        """
        if gesperrt:
            p = dict(p, lernen=False)
            self._beob = []
            if self.kuehlen:
                self._geschaltet(jetzt, KUEHLEN, False, t, soll, t_aussen, p, False)
            if self.heizen:
                self._geschaltet(jetzt, HEIZEN, False, t, soll, t_aussen, p, False)
            self.kuehlen = self.heizen = False
            self._letzt = None
            self.info = {'richtung': self.richtung, 'schwellen': self.schwellen(soll, t_aussen, p, modus),
                         'stufe': self.stufe(t_aussen, soll), 'gesperrt': True}
            return False, False
        if self._naechste_anpassung is None:
            self._naechste_anpassung = jetzt + p['lern_intervall'] * 60
        if modus in (3, 4):
            self._richtung_bestimmen(jetzt, t, t_aussen, soll, p)
        self._letzt = (jetzt, t)
        s = self.schwellen(soll, t_aussen, p, modus)
        haupt = KUEHLEN if modus in (0, 1) else HEIZEN if modus == 2 else self.richtung
        h2 = max(p['hysterese_sekundaer'], p['hysterese_primaer'])
        notfall = 1.0 + h2 / 2.0        # ausserhalb davon gelten Sperren nicht

        kuehlen, heizen = self.kuehlen, self.heizen
        fortgesetzt = set()
        # Kuehlen
        if s['kuehlen_ein'] is None:
            kuehlen = False
            self._fortsetzen.pop(KUEHLEN, None)
        elif kuehlen:
            lauf = jetzt - self._seit[KUEHLEN]
            if t <= s['kuehlen_aus'] and (lauf >= p['kompressor_mindestlauf'] or t < soll - notfall):
                kuehlen = False
        elif t <= s['kuehlen_aus']:
            self._fortsetzen.pop(KUEHLEN, None)
        elif t >= s['kuehlen_ein'] or self._fortsetzen.get(KUEHLEN):
            pause_ok = jetzt - self._aus_seit[KUEHLEN] >= p['kompressor_pause']
            sperre = (haupt == HEIZEN and jetzt - self._aus_seit[HEIZEN] < p['wechselsperre'] * 60
                      and t < soll + notfall)
            if pause_ok and not sperre and not heizen:
                kuehlen = True
                if t < s['kuehlen_ein']:
                    fortgesetzt.add(KUEHLEN)
                self._fortsetzen.pop(KUEHLEN, None)
        # Heizen
        if s['heizen_ein'] is None:
            heizen = False
            self._fortsetzen.pop(HEIZEN, None)
        elif heizen:
            if t >= s['heizen_aus']:
                heizen = False
        elif t >= s['heizen_aus']:
            self._fortsetzen.pop(HEIZEN, None)
        elif (t <= s['heizen_ein'] or self._fortsetzen.get(HEIZEN)) and not kuehlen:
            sperre = (haupt == KUEHLEN and jetzt - self._aus_seit[KUEHLEN] < p['wechselsperre'] * 60
                      and t > soll - notfall)
            if not sperre:
                heizen = True
                if t > s['heizen_ein']:
                    fortgesetzt.add(HEIZEN)
                self._fortsetzen.pop(HEIZEN, None)

        if kuehlen != self.kuehlen:
            self._geschaltet(jetzt, KUEHLEN, kuehlen, t, soll, t_aussen, p,
                             haupt == KUEHLEN and KUEHLEN not in fortgesetzt)
        if heizen != self.heizen:
            self._geschaltet(jetzt, HEIZEN, heizen, t, soll, t_aussen, p,
                             haupt == HEIZEN and HEIZEN not in fortgesetzt)
        self.kuehlen, self.heizen = kuehlen, heizen

        if p['lernen']:
            self._beobachten(jetzt, t)
            if jetzt >= self._naechste_anpassung:
                self._anpassen(p['hysterese_primaer'])
                self._naechste_anpassung = jetzt + p['lern_intervall'] * 60
        self.info = {'richtung': self.richtung, 'schwellen': s, 'stufe': self.stufe(t_aussen, soll)}
        return kuehlen, heizen
