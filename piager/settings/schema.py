# -*- coding: utf-8 -*-
"""
Einstellungsschema des Pi-Agers (neu).

Einzige Quelle fuer Standardwert, Grenzen, Einheit, Beschriftung und Hilfetext jeder
Einstellung. Daraus entstehen:
  - die Pruefung beim Speichern (store.py),
  - die Formulare der Weboberflaeche mit einheitlicher, aufklappbarer Hilfe,
  - die Uebernahme aus der alten SQLite-Datenbank (migrate_sqlite.py, Feld "legacy").

Die Einstellungen liegen in /etc/pi-ager/settings.json und ueberstehen damit jedes Update.
"""
from dataclasses import dataclass, field
from typing import Any, Optional

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Feld:
    name: str
    typ: str                      # 'float' | 'int' | 'bool' | 'choice' | 'str' | 'time' | 'secret'
    default: Any
    label: str
    hilfe: str = ''
    min: Optional[float] = None
    max: Optional[float] = None
    schritt: Optional[float] = None
    einheit: str = ''
    auswahl: tuple = ()           # ((wert, text), ...) bei typ 'choice'
    legacy: Optional[str] = None  # Schluessel in der alten Tabelle config
    legacy_faktor: float = 1.0    # alter Wert * Faktor = neuer Wert (z. B. Sekunden -> Minuten)
    experte: bool = False         # nur in der erweiterten Ansicht


@dataclass(frozen=True)
class Gruppe:
    name: str
    titel: str
    hilfe: str
    felder: tuple = field(default_factory=tuple)


from ..core.sensoren import TYPEN as SENSOREN   # noqa: E402  (nur Datentabelle, keine Hardware)

MODI = ((0, 'Kühlen'), (1, 'Kühlen mit Befeuchten'), (2, 'Heizen mit Befeuchten'),
        (3, 'Automatik mit Befeuchten'), (4, 'Automatik mit Be- und Entfeuchten'))

GRUPPEN = (
    Gruppe('betrieb', 'Betrieb',
           'Sollwerte und Betriebsart. Läuft eine Reifetabelle, setzt sie diese Werte Schritt für Schritt selbst.',
           (
               Feld('modus', 'choice', 4, 'Betriebsart', auswahl=MODI, legacy='modus',
                    hilfe='Kühlen: nur der Kompressor regelt. Heizen: nur die Heizung. Automatik: Der Pi-Ager kühlt '
                          'oder heizt, je nachdem was nötig ist, und entscheidet anhand der Außentemperatur, welche '
                          'Richtung überwiegt. Mit Befeuchten regelt zusätzlich der Befeuchter, mit Entfeuchten '
                          'auch Abluft und/oder Entfeuchter.'),
               Feld('soll_temperatur', 'float', 12.0, 'Solltemperatur', min=-2, max=30, schritt=0.1, einheit='°C',
                    legacy='setpoint_temperature',
                    hilfe='Gewünschte Temperatur im Schrank. Die Regelung hält sie innerhalb der Hysterese.'),
               Feld('soll_feuchte', 'float', 80.0, 'Sollfeuchte', min=20, max=95, schritt=1, einheit='%',
                    legacy='setpoint_humidity',
                    hilfe='Gewünschte relative Luftfeuchte im Schrank.'),
           )),
    Gruppe('temperatur', 'Temperaturregelung',
           'Zwei-Punkt-Regelung mit lernenden Schaltpunkten: Der Pi-Ager beobachtet, wie weit die Temperatur nach '
           'dem Abschalten noch nachläuft, und verschiebt die Schaltpunkte so, dass die Temperatur das Band der '
           'Hysterese voll nutzt, ohne es zu verlassen. So werden die Laufzeiten lang und die Schaltvorgänge selten.',
           (
               Feld('hysterese_primaer', 'float', 1.6, 'Hysterese der Hauptrichtung', min=0.5, max=7, schritt=0.1,
                    einheit='K', legacy='cooling_hysteresis',
                    hilfe='Breite des Temperaturbands für die überwiegende Richtung (meist Kühlen). Die Temperatur '
                          'pendelt zwischen Soll − Hälfte und Soll + Hälfte. Größer = seltener schalten, '
                          'kleiner = genauer. Empfehlung 1,5 bis 2 K.'),
               Feld('hysterese_sekundaer', 'float', 5.0, 'Hysterese der Gegenrichtung', min=0.5, max=10, schritt=0.1,
                    einheit='K', legacy='heating_hysteresis',
                    hilfe='Nur im Automatikbetrieb: Ab welcher Abweichung die Gegenrichtung eingreift (meist Heizen). '
                          'Die Gegenrichtung schaltet bei Soll − Hälfte ein und schon am unteren Rand des '
                          'Hauptbands wieder aus, nie über den Sollwert hinaus. Dadurch wechseln sich Kühlen und '
                          'Heizen nicht ab. Muss größer als die Hysterese der Hauptrichtung sein.'),
               Feld('richtung', 'choice', 'auto', 'Hauptrichtung im Automatikbetrieb',
                    auswahl=(('auto', 'automatisch (Außentemperatur bzw. Temperaturverlauf)'),
                             ('kuehlen', 'Kühlen'), ('heizen', 'Heizen')),
                    hilfe='Automatisch: Liegt die Außentemperatur über dem Sollwert, ist Kühlen die Hauptrichtung, '
                          'sonst Heizen (mit 1 K Abstand, damit kein ständiger Wechsel entsteht). Ohne Außensensor '
                          'zeigt der Temperaturverlauf in den Pausen die Richtung.'),
               Feld('lernen', 'bool', True, 'Schaltpunkte anpassen (lernend)',
                    hilfe='Verschiebt die Schaltpunkte anhand des beobachteten Nachlaufs. Das Gelernte wird nach '
                          'Außentemperatur getrennt gespeichert (Abstand innen/außen in 5-K-Stufen).'),
               Feld('lern_intervall', 'int', 30, 'Anpassung alle', min=10, max=240, einheit='min', experte=True,
                    hilfe='Zeitraum, über den Nachlauf und Zykluslängen gemittelt werden, bevor die Schaltpunkte '
                          'um höchstens 0,1 K verschoben werden.'),
               Feld('offset_kuehlen', 'float', 0.0, 'Fester Versatz Kühlen', min=-3, max=3, schritt=0.1, einheit='K',
                    legacy='cooling_hysteresis_offset', experte=True,
                    hilfe='Verschiebt die Abschaltung der Kühlung zusätzlich zum Gelernten. Normalerweise 0 lassen.'),
               Feld('offset_heizen', 'float', 0.0, 'Fester Versatz Heizen', min=-3, max=3, schritt=0.1, einheit='K',
                    legacy='heating_hysteresis_offset', experte=True,
                    hilfe='Verschiebt die Abschaltung der Heizung zusätzlich zum Gelernten. Normalerweise 0 lassen.'),
               Feld('kompressor_pause', 'int', 300, 'Mindestpause Kompressor', min=60, max=1800, einheit='s',
                    legacy='delay_cooler',
                    hilfe='So lange bleibt der Kompressor nach dem Abschalten mindestens aus. Schützt den '
                          'Kompressor (Druckausgleich). Empfehlung 300 s.'),
               Feld('kompressor_mindestlauf', 'int', 120, 'Mindestlaufzeit Kompressor', min=0, max=900, einheit='s',
                    experte=True,
                    hilfe='So lange läuft der Kompressor nach dem Einschalten mindestens, außer die Temperatur '
                          'unterschreitet die Sicherheitsgrenze.'),
               Feld('wechselsperre', 'int', 15, 'Sperre zwischen Kühlen und Heizen', min=0, max=120, einheit='min',
                    experte=True,
                    hilfe='Nach dem Kühlen darf so lange nicht geheizt werden (und umgekehrt), solange die '
                          'Temperatur innerhalb der Hysterese der Gegenrichtung bleibt.'),
               Feld('abtauen_nach', 'int', 0, 'Abtauen nach Dauerlauf', min=0, max=720, einheit='min', experte=True,
                    hilfe='Läuft der Kompressor länger als diese Zeit ohne Pause, macht er eine Abtaupause, damit der '
                          'Verdampfer nicht vereist. 0 = aus.'),
               Feld('abtauen_dauer', 'int', 15, 'Dauer der Abtaupause', min=5, max=60, einheit='min', experte=True,
                    hilfe='So lange bleibt der Kompressor beim Abtauen aus. Steigt die Temperatur dabei weit über '
                          'den Sollwert, wird die Pause vorzeitig beendet.'),
           )),
    Gruppe('feuchte', 'Feuchteregelung',
           'Befeuchter und Entfeuchter arbeiten in getrennten Bändern mit einer Totzone dazwischen, sodass sie '
           'sich nie abwechseln. Auch hier werden die Schaltpunkte anhand des Nachlaufs angepasst.',
           (
               Feld('hysterese_befeuchten', 'float', 3.0, 'Hysterese Befeuchten', min=1, max=30, schritt=0.5,
                    einheit='%', legacy='humidifier_hysteresis',
                    hilfe='Breite des Bands für den Befeuchter. Empfehlung 3 %.'),
               Feld('hysterese_entfeuchten', 'float', 5.0, 'Hysterese Entfeuchten', min=1, max=30, schritt=0.5,
                    einheit='%', legacy='dehumidifier_hysteresis',
                    hilfe='Breite des Bands für Abluft/Entfeuchter. Empfehlung 5 %.'),
               Feld('saettigung', 'int', 95, 'Maximal erreichbare Feuchte', min=50, max=100, einheit='%',
                    legacy='saturation_point',
                    hilfe='Mehr Feuchte schafft der Befeuchter in diesem Schrank nicht. Der Befeuchter schaltet '
                          'spätestens 1 % darunter ab. Mit „Maximale Feuchte messen“ wird der Wert automatisch '
                          'ermittelt.'),
               Feld('befeuchter_verzoegerung', 'int', 5, 'Befeuchter-Sperre nach Kühlen', min=0, max=60, einheit='min',
                    legacy='delay_humidify',
                    hilfe='Während der Kompressor läuft und so lange danach bleibt der Befeuchter aus. Beim Kühlen '
                          'fällt die Feuchte kurz ab und steigt danach von selbst wieder – ohne Sperre käme zu '
                          'viel Wasser in den Schrank. Empfehlung 5 bis 10 min.'),
               Feld('entfeuchter_nachlauf', 'int', 0, 'Nachlauf Entfeuchter', min=0, max=60, einheit='min',
                    legacy='dehumidifier_turn_off_delay', experte=True,
                    hilfe='Der Entfeuchter läuft so lange nach, damit er beim kurzen Feuchteabfall durch das '
                          'Kühlen nicht abschaltet.'),
               Feld('entfeuchten_mit', 'choice', 'abluft_entfeuchter', 'Entfeuchten mit',
                    auswahl=(('abluft', 'nur Abluft'), ('abluft_entfeuchter', 'Abluft und Entfeuchter'),
                             ('entfeuchter', 'nur Entfeuchter'), ('keins', 'nichts davon vorhanden')),
                    hilfe='Welche Geräte zum Entfeuchten angeschlossen sind. Abluft entfeuchtet nur, wenn die '
                          'Außenluft trockener ist. Ein Entfeuchter muss für niedrige Temperaturen geeignet sein. '
                          'Ist nichts davon vorhanden, entfeuchtet nur der Kompressor beim Kühlen nebenbei; die '
                          'Betriebsart „mit Be- und Entfeuchten“ regelt dann wie „mit Befeuchten“ und meldet nur, '
                          'wenn die Feuchte länger zu hoch bleibt. Nicht vorhandene Geräte werden nie geschaltet.'),
               Feld('abs_feuchte_pruefen', 'bool', True, 'Abluft nur bei trockenerer Außenluft',
                    hilfe='Mit Außensensor: Ist die absolute Feuchte draußen höher als drinnen, bleibt die Abluft '
                          'beim Entfeuchten aus.'),
               Feld('auf_solltemperatur', 'bool', False, 'Feuchte auf Solltemperatur beziehen',
                    hilfe='Wenn die Temperatur im Band pendelt, schwankt die relative Feuchte mit (etwa 6 % je Kelvin), '
                          'obwohl die Wassermenge in der Luft gleich bleibt. Mit dieser Option regelt der Pi-Ager die '
                          'Feuchte, die bei Solltemperatur herrschen würde. So reagieren Befeuchter und Entfeuchter '
                          'nicht auf jeden Kühl- oder Heizzyklus.'),
               Feld('lernen', 'bool', True, 'Schaltpunkte anpassen (lernend)',
                    hilfe='Verschiebt die Abschaltpunkte anhand des beobachteten Nachlaufs von Befeuchter und '
                          'Entfeuchtung.'),
           )),
    Gruppe('luft', 'Umluft und Abluft',
           'Zeitsteuerung der Lüfter. Die Umluft läuft außerdem immer mit, wenn gekühlt, geheizt oder befeuchtet '
           'wird; die Abluft zusätzlich beim Entfeuchten.',
           (
               Feld('umluft_ein', 'int', 0, 'Umluft ein', min=0, max=1440, einheit='min',
                    legacy='circulation_air_duration', legacy_faktor=1 / 60,
                    hilfe='Laufzeit des Umluftlüfters je Zyklus. 0 = Zeitsteuerung aus.'),
               Feld('umluft_aus', 'int', 0, 'Umluft Pause', min=0, max=1440, einheit='min',
                    legacy='circulation_air_period', legacy_faktor=1 / 60,
                    hilfe='Pause zwischen zwei Läufen. 0 bei Laufzeit > 0 = Umluft dauernd ein.'),
               Feld('abluft_ein', 'int', 0, 'Abluft ein', min=0, max=1440, einheit='min',
                    legacy='exhaust_air_duration', legacy_faktor=1 / 60,
                    hilfe='Laufzeit des Abluftlüfters je Zyklus. 0 = Zeitsteuerung aus.'),
               Feld('abluft_aus', 'int', 0, 'Abluft Pause', min=0, max=1440, einheit='min',
                    legacy='exhaust_air_period', legacy_faktor=1 / 60,
                    hilfe='Pause zwischen zwei Läufen. 0 bei Laufzeit > 0 = Abluft dauernd ein.'),
           )),
    Gruppe('licht', 'Licht und UV',
           'Zeitsteuerung von Licht und UV-Lampe. UV schaltet bei offener Tür automatisch ab.',
           (
               Feld('licht_modus', 'choice', 'aus', 'Licht', auswahl=(('aus', 'aus'), ('zyklus', 'im Zyklus'),
                                                                      ('uhrzeit', 'ab Uhrzeit')),
                    hilfe='Im Zyklus: Laufzeit und Pause wechseln sich ab. Ab Uhrzeit: täglich zur Startzeit '
                          'für die Laufzeit.'),
               Feld('licht_ein', 'int', 0, 'Licht Laufzeit', min=0, max=1440, einheit='min',
                    legacy='light_duration', legacy_faktor=1 / 60),
               Feld('licht_aus', 'int', 1440, 'Licht Pause', min=0, max=1440, einheit='min',
                    legacy='light_period', legacy_faktor=1 / 60),
               Feld('licht_start', 'time', '12:30', 'Licht Startzeit'),
               Feld('uv_modus', 'choice', 'aus', 'UV-Licht', auswahl=(('aus', 'aus'), ('zyklus', 'im Zyklus'),
                                                                      ('uhrzeit', 'ab Uhrzeit')),
                    hilfe='Wie beim Licht. UV schadet Augen und Haut – bei offener Tür bleibt es aus.'),
               Feld('uv_ein', 'int', 0, 'UV Laufzeit', min=0, max=1440, einheit='min',
                    legacy='uv_duration', legacy_faktor=1 / 60),
               Feld('uv_aus', 'int', 1440, 'UV Pause', min=0, max=1440, einheit='min',
                    legacy='uv_period', legacy_faktor=1 / 60),
               Feld('uv_start', 'time', '11:30', 'UV Startzeit'),
           )),
    Gruppe('grenzen', 'Grenzwerte und Überwachung',
           'Meldungen bei Grenzwertverletzungen und Geräteausfällen.',
           (
               Feld('temp_min', 'float', 0.0, 'Untere Temperaturgrenze', min=-10, max=30, schritt=0.5, einheit='°C',
                    legacy='internal_temperature_low_limit', hilfe='Darunter wird eine Meldung verschickt.'),
               Feld('temp_max', 'float', 25.0, 'Obere Temperaturgrenze', min=0, max=50, schritt=0.5, einheit='°C',
                    legacy='internal_temperature_high_limit', hilfe='Darüber wird eine Meldung verschickt.'),
               Feld('befeuchter_ueberwachung', 'bool', False, 'Befeuchter überwachen',
                    legacy='check_monitoring_humidifier',
                    hilfe='Meldet, wenn die Feuchte trotz laufendem Befeuchter zu lange zu niedrig bleibt '
                          '(z. B. Wassertank leer).'),
               Feld('befeuchter_toleranz', 'int', 10, 'Toleranz', min=1, max=30, einheit='%',
                    legacy='tolerance_monitoring_humidifier'),
               Feld('befeuchter_wartezeit', 'int', 10, 'Wartezeit', min=1, max=120, einheit='min',
                    legacy='delay_monitoring_humidifier'),
               Feld('akku_abschalten', 'bool', False, 'Bei leerem USV-Akku herunterfahren',
                    legacy='shutdown_on_batlow'),
               Feld('verlauf_tage', 'int', 365, 'Messwerte aufbewahren', min=7, max=3650, einheit='Tage',
                    hilfe='Ältere Messwerte werden einmal am Tag aus dem Verlauf gelöscht.'),
           )),
    Gruppe('sensoren', 'Sensoren',
           'Klimasensor im Schrank und optionaler Außensensor. Der Außensensor verbessert die Regelung: '
           'Er bestimmt die Hauptrichtung (Kühlen/Heizen) und ob Abluft entfeuchten kann.',
           (
               Feld('innen', 'choice', 'sht3x', 'Sensor im Schrank', auswahl=SENSOREN,
                    hilfe='Bauart des Klimasensors im Schrank. I²C-Sensoren (SHT, AHT) sind am genauesten.'),
               Feld('aussen', 'choice', 'aus', 'Außensensor', auswahl=(('aus', 'kein Außensensor'),) + SENSOREN,
                    hilfe='Zweiter Sensor außerhalb des Schranks (anderer I²C-Adresse als der innere).'),
           )),
    Gruppe('system', 'System',
           'Allgemeine Einstellungen.',
           (
               Feld('sprache', 'choice', 'de', 'Sprache', auswahl=(('de', 'Deutsch'), ('en', 'English'))),
               Feld('messintervall', 'int', 5, 'Regelzyklus', min=2, max=30, einheit='s', experte=True,
                    hilfe='Abstand zwischen zwei Messungen und Regelentscheidungen.'),
               Feld('speichern_alle', 'int', 60, 'Messwerte speichern alle', min=10, max=600, einheit='s',
                    legacy='save_temperature_humidity_loops', legacy_faktor=5,
                    hilfe='Abstand der Messpunkte im Verlauf. Kürzer = genauere Diagramme, mehr Daten.'),
           )),
)


def alle_felder():
    for g in GRUPPEN:
        for f in g.felder:
            yield g, f


def standardwerte():
    return {g.name: {f.name: f.default for f in g.felder} for g in GRUPPEN}


def feld(gruppe, name):
    for g in GRUPPEN:
        if g.name == gruppe:
            for f in g.felder:
                if f.name == name:
                    return f
    raise KeyError(f'{gruppe}.{name}')
