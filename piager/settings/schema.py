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
    typ: str                      # 'float' | 'int' | 'bool' | 'choice' | 'str' | 'time' | 'secret' | 'ereignisse'
                                  # | 'temperaturliste'
    default: Any
    label: str
    hilfe: str = ''
    min: Optional[float] = None
    max: Optional[float] = None
    schritt: Optional[object] = None    # Zahl oder 'any' (beliebig viele Nachkommastellen, z. B. Waage)
    einheit: str = ''
    auswahl: tuple = ()           # ((wert, text), ...) bei typ 'choice'
    legacy: Optional[str] = None  # Schluessel in der alten Tabelle config
    legacy_faktor: float = 1.0    # alter Wert * Faktor = neuer Wert (z. B. Sekunden -> Minuten)
    experte: bool = False         # nur in der erweiterten Ansicht
    spalten: tuple = ()           # typ 'kennlinie': ((name, beschriftung, einheit, min, max), ...)
    wenn: str = ''                # nur sichtbar, wenn erfuellt (siehe bedingung_erfuellt), Wert bleibt erhalten


@dataclass(frozen=True)
class Gruppe:
    name: str
    titel: str
    hilfe: str
    felder: tuple = field(default_factory=tuple)
    abschnitte: tuple = ()        # ((titel, (feldnamen ...), einklappen, hinweis), ...) - Darstellung der Seite
    daten: str = ''               # nur Seiten der Oberflaeche: Felder dieser Gruppe in settings.json (sonst name)


from ..core.sensoren import TYPEN as SENSOREN   # noqa: E402  (nur Datentabelle, keine Hardware)
from ..core.fuehler import AUSWAHL as FUEHLER_ALLE, AUSWAHL_THERMO as FUEHLER_THERMO   # noqa: E402

from ..werkzeuge.wlan import LAENDER as _LAENDER   # noqa: E402  (nur Datentabelle)
WLAN_LAENDER = tuple((c, f'{n} ({c})') for c, n in _LAENDER)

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
                    einheit='°C', legacy='cooling_hysteresis',
                    hilfe='Breite des Temperaturbands für die überwiegende Richtung (meist Kühlen). Die Temperatur '
                          'pendelt zwischen Soll − Hälfte und Soll + Hälfte. Größer = seltener schalten, '
                          'kleiner = genauer. Empfehlung 1,5 bis 2 °C.'),
               Feld('hysterese_sekundaer', 'float', 5.0, 'Hysterese der Gegenrichtung', min=0.5, max=10, schritt=0.1,
                    einheit='°C', legacy='heating_hysteresis',
                    hilfe='Nur im Automatikbetrieb: Ab welcher Abweichung die Gegenrichtung eingreift (meist Heizen). '
                          'Die Gegenrichtung schaltet bei Soll − Hälfte ein und schon am unteren Rand des '
                          'Hauptbands wieder aus, nie über den Sollwert hinaus. Dadurch wechseln sich Kühlen und '
                          'Heizen nicht ab. Muss größer als die Hysterese der Hauptrichtung sein.'),
               Feld('richtung', 'choice', 'auto', 'Hauptrichtung im Automatikbetrieb',
                    auswahl=(('auto', 'automatisch (Außentemperatur bzw. Temperaturverlauf)'),
                             ('kuehlen', 'Kühlen'), ('heizen', 'Heizen')),
                    hilfe='Automatisch: Liegt die Außentemperatur über dem Sollwert, ist Kühlen die Hauptrichtung, '
                          'sonst Heizen (mit 1 °C Abstand, damit kein ständiger Wechsel entsteht). Ohne Außensensor '
                          'zeigt der Temperaturverlauf in den Pausen die Richtung.'),
               Feld('lernen', 'bool', True, 'Schaltpunkte anpassen (lernend)',
                    hilfe='Verschiebt die Schaltpunkte anhand des beobachteten Nachlaufs. Das Gelernte wird nach '
                          'Außentemperatur getrennt gespeichert (Abstand innen/außen in Stufen zu 5 °C).'),
               Feld('lern_intervall', 'int', 30, 'Anpassung alle', min=10, max=240, einheit='min', experte=True,
                    hilfe='Zeitraum, über den Nachlauf und Zykluslängen gemittelt werden, bevor die Schaltpunkte '
                          'um höchstens 0,1 °C verschoben werden.'),
               Feld('kennlinie', 'kennlinie', [{'soll': t, 'kuehlen': 0.5, 'heizen': -0.5} for t in (2, 6, 10, 14, 18, 22)], 'Versatz nach Solltemperatur',
                    spalten=(('soll', 'Solltemperatur', '°C', -2, 30), ('kuehlen', 'Versatz Kühlen', '°C', -3, 3), ('heizen', 'Versatz Heizen', '°C', -3, 3)),
                    legacy='@temperature_control_params', experte=True,
                    hilfe='Wie im Original: Je nach Solltemperatur werden Ein- und Ausschaltpunkt von Kühlung und '
                          'Heizung gemeinsam verschoben (zwischen den Stützpunkten linear gemittelt). Der lernende '
                          'Teil arbeitet zusätzlich und gleicht ab, was der Versatz nicht trifft. Standard sind die im Betrieb '
                          'erprobten Werte des Originals (Kühlen +0,5 °C, Heizen −0,5 °C); übernommene Werte aus der alten '
                          'Datenbank bleiben erhalten.'),
               Feld('kompressor_pause', 'int', 300, 'Mindestpause Kompressor', min=30, max=1800, einheit='s',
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
           )),
    Gruppe('feuchte', 'Feuchteregelung',
           'Befeuchter und Entfeuchter arbeiten in getrennten Bändern mit einer Totzone dazwischen, sodass sie '
           'sich nie abwechseln. Auch hier werden die Schaltpunkte anhand des Nachlaufs angepasst.',
           (
               Feld('hysterese_befeuchten', 'float', 3.0, 'Hysterese Befeuchten', min=1, max=30, schritt=0.5,
                    einheit='%', legacy='humidifier_hysteresis',
                    hilfe='Breite des Bands für den Befeuchter. Empfehlung 3 %.'),
               Feld('hysterese_entfeuchten', 'float', 2.0, 'Hysterese Entfeuchten', min=1, max=30, schritt=0.5,
                    einheit='%', legacy='dehumidifier_hysteresis',
                    hilfe='Breite des Bands für Abluft/Entfeuchter. Standard wie im Original 2 %.'),
               Feld('saettigung', 'int', 93, 'Maximal erreichbare Feuchte', min=50, max=100, einheit='%',
                    legacy='saturation_point',
                    hilfe='Mehr Feuchte schafft der Befeuchter in diesem Schrank nicht. Der Befeuchter schaltet '
                          'spätestens 1 % darunter ab. Mit „Maximale Feuchte messen“ wird der Wert automatisch '
                          'ermittelt.'),
               Feld('kennlinie_befeuchter', 'kennlinie', [{'soll': t, 'verzoegerung': v, 'versatz': o} for t, v, o in ((2, 0, 9.0), (6, 0, 6.0), (10, 0, 2.0), (14, 3, -2.0), (18, 4, -2.0), (22, 5, -2.0))], 'Befeuchter nach Solltemperatur',
                    spalten=(('soll', 'Solltemperatur', '°C', -2, 30), ('verzoegerung', 'Sperre nach Kühlen', 'min', 0, 60),
                             ('versatz', 'Versatz', '%', -20, 20)),
                    legacy='@humidifier_params',
                    hilfe='Wie im Original: Sperre und Versatz des Befeuchters je nach Solltemperatur. Während der '
                          'Kompressor läuft und so lange danach bleibt der Befeuchter aus – beim Kühlen fällt die '
                          'Feuchte kurz ab und steigt danach von selbst wieder. Der Versatz verschiebt Ein- und '
                          'Ausschaltpunkt gemeinsam. Standard sind die erprobten Werte des Originals. Unabhängig von der '
                          'Sperre läuft der Befeuchter nie gleichzeitig mit dem Kompressor.'),
               Feld('kennlinie_entfeuchter', 'kennlinie', [{'soll': t, 'verzoegerung': 0, 'versatz': 0.0} for t in (2, 6, 10, 14, 18, 22)], 'Entfeuchtung nach Solltemperatur',
                    spalten=(('soll', 'Solltemperatur', '°C', -2, 30), ('verzoegerung', 'Sperre nach Kühlen', 'min', 0, 60),
                             ('versatz', 'Versatz', '%', -20, 20)), experte=True,
                    legacy='@dehumidifier_params',
                    hilfe='Wie beim Befeuchter: Abluft und Entfeuchter warten nach dem Kühlen so lange (der '
                          'Kompressor entfeuchtet selbst), der Versatz verschiebt beide Schaltpunkte.'),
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
                    legacy='dewpoint_check',
                    hilfe='Taupunktprüfung wie im Original: Mit Außensensor bleibt die Abluft aus, sobald die '
                          'absolute Feuchte draußen mindestens so hoch ist wie drinnen. Erst wenn sie um die '
                          'Hysterese darunter liegt, darf die Abluft wieder laufen.'),
               Feld('abs_feuchte_hysterese', 'float', 0.2, 'Hysterese Taupunktprüfung', min=0, max=5, schritt=0.1,
                    einheit='g/m³', legacy='humidity_check_hysteresis', experte=True),
               Feld('auf_solltemperatur', 'choice', 'aus', 'Feuchte auf Solltemperatur beziehen',
                    auswahl=(('aus', 'nie (wie im Original)'), ('heizen', 'beim Heizen, wenn es draußen mind. 3 °C kälter ist'),
                             ('immer', 'immer')),
                    hilfe='Neu, Standard aus wie im Original. Heizt der Pi-Ager (Winter), kühlt der Schrank nach jedem '
                          'Heizen von selbst ab. Dabei steigt die relative Feuchte, obwohl die Wassermenge gleich bleibt '
                          '(etwa 6 % je Grad), und Befeuchter und Entfeuchtung schalten gegeneinander. Mit „beim Heizen“ '
                          'regelt der Pi-Ager in dieser Lage die Feuchte, die bei Solltemperatur herrschen würde (im Modell '
                          'bei 3 °C außen / 16 °C Soll 12 statt rund 100 Wechsel in 3 Tagen; die gemessene Feuchte '
                          'schwankt dafür stärker, weil sie nach jedem Heizen ansteigt). Bei ähnlicher Außen- und '
                          'Solltemperatur bringt es nichts. Beim Kühlen gilt immer die gemessene Feuchte: Der Verdampfer '
                          'schlägt Wasser nieder und entfeuchtet wirklich. „Immer“ ist nur für Sonderfälle gedacht.'),
               Feld('lernen', 'bool', True, 'Schaltpunkte anpassen (lernend)',
                    hilfe='Verschiebt die Abschaltpunkte anhand des beobachteten Nachlaufs von Befeuchter und '
                          'Entfeuchtung.'),
           )),
    Gruppe('luft', 'Umluft und Abluft',
           'Zeitsteuerung der Lüfter. Die Umluft läuft außerdem immer mit, wenn gekühlt, geheizt oder befeuchtet '
           'wird; die Abluft zusätzlich beim Entfeuchten.',
           (
               Feld('umluft_modus', 'choice', 'zeit', 'Umluft', auswahl=(('zeit', 'nach Zeit (Laufzeit und Pause)'),
                                                                        ('dauernd', 'dauerhaft an')),
                    hilfe='Dauerhaft an: Der Umluftlüfter läuft ununterbrochen, solange die Regelung läuft, auch beim '
                          'Abtauen und ohne Verzögerung beim Kühlen; Laufzeit und Pause unten und in Reifetabellen '
                          'werden dann nicht beachtet. Nach Zeit: wie im Original, die Umluft läuft zusätzlich immer '
                          'mit, wenn gekühlt, geheizt oder befeuchtet wird.'),
               Feld('umluft_ein', 'int', 1440, 'Umluft ein', min=0, max=1440, einheit='min',
                    legacy='circulation_air_duration', legacy_faktor=1 / 60,
                    hilfe='Laufzeit des Umluftlüfters je Zyklus. 0 = Zeitsteuerung aus. Standard wie im Original: dauernd ein.'),
               Feld('umluft_aus', 'int', 0, 'Umluft Pause', min=0, max=1440, einheit='min',
                    legacy='circulation_air_period', legacy_faktor=1 / 60,
                    hilfe='Pause zwischen zwei Läufen. 0 bei Laufzeit > 0 = Umluft dauernd ein.'),
               Feld('abluft_ein', 'int', 0, 'Abluft ein', min=0, max=1440, einheit='min',
                    legacy='exhaust_air_duration', legacy_faktor=1 / 60,
                    hilfe='Laufzeit des Abluftlüfters je Zyklus. 0 = Zeitsteuerung aus.'),
               Feld('abluft_aus', 'int', 0, 'Abluft Pause', min=0, max=1440, einheit='min',
                    legacy='exhaust_air_period', legacy_faktor=1 / 60,
                    hilfe='Pause zwischen zwei Läufen. 0 bei Laufzeit > 0 = Abluft dauernd ein.'),
               Feld('abluft_zeit_pruefen', 'bool', True, 'Abluft nach Zeit nur, wenn sie hilft',
                    hilfe='Neu. Im Original läuft die Abluft nach Zeit immer. Mit dieser Option pausiert sie, solange der '
                          'Befeuchter läuft und – bei eingeschalteter Taupunktprüfung – solange die Außenluft absolut '
                          'feuchter ist als die Luft im Schrank. Aus = wie im Original.'),
               Feld('uv_umluft', 'bool', False, 'Umluft während UV', legacy='uv_check',
                    hilfe='Wie im Original: Solange die UV-Lampe leuchtet, läuft die Umluft mit.'),
               Feld('umluft_verzoegerung_kuehlen', 'int', 0, 'Umluft beim Kühlen verzögern', min=0, max=30,
                    einheit='min', experte=True,
                    hilfe='Neu (Wunsch aus dem Forum): Bei Kühlschränken mit Lüfter am Verdampfer verteilt die Umluft '
                          'zu Beginn des Kühlens das Kondensat, die Feuchte springt hoch. Dann läuft die Umluft erst '
                          'nach dieser Zeit mit. 0 = wie im Original sofort. Auch die Zeitsteuerung der Umluft '
                          'pausiert so lange.'),
           )),
    Gruppe('licht', 'Licht und UV',
           'Zeitsteuerung von Licht und UV-Lampe, Licht per Hand für 10 min, und wie im Original die Kopplung an den '
           'Schalter an GPIO 22 (meist ein Türkontakt).',
           (
               Feld('licht_modus', 'choice', 'aus', 'Licht', auswahl=(('aus', 'aus'), ('an', 'dauerhaft an'),
                                                                      ('zyklus', 'Automatik im Zyklus'),
                                                                      ('uhrzeit', 'Automatik ab Uhrzeit'),
                                                                      ('automatik', 'Automatik: bei Schalter und Webcam-Bild')),
                    hilfe='Aus und dauerhaft an gelten, bis hier etwas anderes eingestellt wird. Automatik im Zyklus: '
                          'Laufzeit und Pause wechseln sich ab. Automatik ab Uhrzeit: täglich zur Startzeit für die '
                          'Laufzeit. Automatik bei Schalter und Webcam-Bild (neu): Das Licht ist aus und geht nur an, '
                          'solange der Schalter (meist die Tür) es verlangt – wie unter „Licht und Schalter“ eingestellt, bei '
                          '„unabhängig vom Schalter“ an, wenn der Schalter offen ist – '
                          'und für jedes Bild der Webcam einige Sekunden. Oben auf dieser Seite lässt sich das Licht '
                          'außerdem für eine Zeit von Hand schalten.'),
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
               Feld('schalter_uv', 'choice', 0, 'UV und Schalter', legacy='switch_control_uv_light',
                    auswahl=((0, 'unabhängig vom Schalter'), (1, 'UV aus, wenn Schalter offen'),
                             (2, 'UV aus, wenn Schalter geschlossen')),
                    hilfe='Wie im Original: Ist der Schalter ein Türkontakt, geht UV beim Öffnen der Tür aus. '
                          'Neu: Solange dieser Zustand („Tür offen“) anliegt, pausieren Kühlen und Heizen nicht, '
                          'aber Kühlvorgänge zählen weder fürs Lernen noch für die Abtauerkennung.'),
               Feld('schalter_licht', 'choice', 0, 'Licht und Schalter', legacy='switch_control_light',
                    auswahl=((0, 'unabhängig vom Schalter'), (1, 'Licht an, wenn Schalter offen'),
                             (2, 'Licht an, wenn Schalter geschlossen')),
                    hilfe='Wie im Original: Licht an, solange die Tür offen ist.'),
           )),
    Gruppe('abtauen', 'Abtauen',
           'Am kalten Verdampfer friert Kondenswasser an. Das Eis isoliert, die Kühlleistung sinkt, der Kompressor '
           'läuft immer länger. Beim Abtauen bleibt der Kompressor aus, die Heizung wärmt den Schrank etwas an und '
           'die Umluft taut das Eis ab. Wie im Original nach festen Zeitabständen – neu zusätzlich automatisch, '
           'sobald die Kühlleistung messbar nachlässt.',
           (
               Feld('zyklus', 'bool', False, 'Abtauen nach Zeit', legacy='@config_defrost.active',
                    hilfe='Wie im Original: Abtauen in festen Abständen. Optional und zunächst aus, weil bei '
                          'nachlassender Kühlleistung ohnehin automatisch abgetaut wird. Wer beides möchte, schaltet es zu.'),
               Feld('zyklus_stunden', 'int', 6, 'Abstand', min=1, max=72, einheit='h',
                    legacy='@config_defrost.cycle_hours'),
               Feld('automatisch', 'bool', True, 'Abtauen bei nachlassender Kühlleistung',
                    hilfe='Neu: Der Pi-Ager misst bei jedem Kühlvorgang, wie schnell die Temperatur fällt (°C/min), '
                          'und vergleicht das mit den ersten Kühlvorgängen nach dem letzten Abtauen bei ähnlicher '
                          'Außentemperatur. Fällt die Kühlleistung über mehrere Vorgänge um mehr als den '
                          'eingestellten Anteil, wird abgetaut. Kühlvorgänge mit offener Tür, laufender Abluft '
                          'oder Heizung zählen nicht mit.'),
               Feld('leistungsabfall', 'int', 20, 'Abtauen ab Leistungsabfall', min=10, max=70, einheit='%',
                    hilfe='Um so viel muss die Kühlleistung gegenüber dem sauberen Verdampfer gesunken sein. Ohne Eis '
                          'schwankt die Kennzahl um bis zu 10 %. 20 % lässt dazu genug Abstand und taut ab, bevor der '
                          'Verdampfer deutlich an Leistung verliert. Höhere Werte bedeuten seltener abtauen, aber mehr '
                          'Eis. Unter 15 % kann ein Wetterumschwung schon ein Abtauen auslösen.'),
               Feld('mindestabstand', 'int', 4, 'Frühestens wieder nach', min=1, max=48, einheit='h', experte=True,
                    hilfe='Schützt vor zu häufigem Abtauen, wenn sich die Kühlleistung aus anderen Gründen ändert.'),
               Feld('temperatur', 'float', 4.0, 'Abtautemperatur über Soll', min=1, max=10, schritt=0.5, einheit='°C',
                    legacy='@config_defrost.temperature',
                    hilfe='Die Heizung wärmt den Schrank bis Solltemperatur + diesen Wert.'),
               Feld('halten', 'int', 15, 'Temperatur halten', min=0, max=60, einheit='min',
                    hilfe='Neu: So lange wird die Abtautemperatur gehalten, damit das Eis wirklich schmilzt. 0 = wie '
                          'im Original sofort beenden, sobald die Abtautemperatur erreicht ist (taut bei dickem Eis '
                          'oft nicht vollständig ab).'),
               Feld('grenze', 'float', 8.0, 'Nur bei Solltemperatur unter', min=0, max=30, schritt=0.5, einheit='°C',
                    legacy='@config_defrost.temp_limit',
                    hilfe='Darüber vereist der Verdampfer kaum, es wird nicht abgetaut.'),
               Feld('umluft', 'bool', True, 'Umluft beim Abtauen', legacy='@config_defrost.circulate_air'),
               Feld('hoechstdauer', 'int', 90, 'Höchstdauer', min=10, max=240, einheit='min', experte=True,
                    hilfe='Sicherheitsgrenze: Danach endet das Abtauen in jedem Fall.'),
               Feld('abtropfen', 'int', 3, 'Abtropfzeit', min=0, max=30, einheit='min', experte=True,
                    hilfe='Nach dem Abtauen bleibt der Kompressor so lange aus, damit das Schmelzwasser abläuft und '
                          'nicht sofort wieder anfriert.'),
           )),
    Gruppe('grenzen', 'Grenzwerte und Überwachung',
           'Meldungen bei Grenzwertverletzungen und Geräteausfällen.',
           (
               Feld('temp_min', 'float', 0.0, 'Untere Temperaturgrenze', min=-10, max=30, schritt=0.5, einheit='°C',
                    legacy='internal_temperature_low_limit', hilfe='Darunter wird eine Meldung verschickt.'),
               Feld('temp_max', 'float', 25.0, 'Obere Temperaturgrenze', min=0, max=50, schritt=0.5, einheit='°C',
                    legacy='internal_temperature_high_limit', hilfe='Darüber wird eine Meldung verschickt.'),
               Feld('grenzen_hysterese', 'float', 3.0, 'Hysterese Grenzwertmeldung', min=0.5, max=10, schritt=0.5,
                    einheit='°C', legacy='internal_temperature_hysteresis', experte=True,
                    hilfe='Die Meldung gilt erst als behoben, wenn die Temperatur um diesen Wert zurückgekehrt ist.'),
               Feld('tabelle_abweichung_t', 'float', 10.0, 'Reifetabelle: zulässige Abweichung Temperatur',
                    min=0.5, max=30, schritt=0.5, einheit='°C', legacy='failure_temperature_delta', experte=True,
                    hilfe='Weicht die gemessene Temperatur weiter vom Sollwert des laufenden Schritts ab, gibt es '
                          'eine Meldung.'),
               Feld('tabelle_abweichung_rh', 'float', 4.0, 'Reifetabelle: zulässige Abweichung Feuchte',
                    min=1, max=50, schritt=1, einheit='%', legacy='failure_humidity_delta', experte=True),
               Feld('befeuchter_ueberwachung', 'bool', False, 'Befeuchter überwachen',
                    legacy='check_monitoring_humidifier',
                    hilfe='Meldet, wenn die Feuchte trotz laufendem Befeuchter zu lange zu niedrig bleibt '
                          '(z. B. Wassertank leer).'),
               Feld('befeuchter_toleranz', 'int', 10, 'Toleranz', min=1, max=30, einheit='%',
                    legacy='tolerance_monitoring_humidifier'),
               Feld('befeuchter_wartezeit', 'int', 10, 'Wartezeit', min=1, max=120, einheit='min',
                    legacy='delay_monitoring_humidifier'),
               Feld('akku_abschalten', 'bool', False, 'Bei leerem USV-Akku herunterfahren',
                    legacy='shutdown_on_batlow',
                    hilfe='Wie im Original: Meldet die USV „Akku schwach“ (drei gleiche Messungen), fährt der Pi geordnet herunter, damit die SD-Karte keinen Schaden nimmt; kommt der Strom zurück, startet er von selbst. Wichtig beim Adafruit PowerBoost 1000C: vor dem Einbau zwei Widerstände tauschen – R16 von 1 kΩ auf 10 kΩ (Ladestrom 100 statt 1000 mA, sonst kann der Laderegler bei Netzwiederkehr mit leerem Akku überhitzen und der Pi-Ager ausfallen) und R2 auf 300 kΩ („Akku schwach“ bei ca. 3,6 statt 3,2 V, schützt den LiPo-Akku). Das Modul reicht nur für den Pi Zero 2 W.'),
               Feld('netzausfall_aus', 'bool', True, 'Bei Netzausfall alle Geräte ausschalten',
                    hilfe='Neu. Während eines Netzausfalls (Pi-Ager läuft auf USV) fallen alle Relais ab. Das schont den '
                          'USV-Akku (Relaisspulen) und verhindert, dass Kompressor und Geräte bei Netzwiederkehr '
                          'gleichzeitig anlaufen; die Kompressorpause zählt ab Netzwiederkehr. Greift nur, wenn das '
                          'Netzsignal seit dem Start schon einmal „Netz ok“ gemeldet hat, und höchstens 6 Stunden am '
                          'Stück (danach gilt das Signal als unplausibel und die Regelung läuft normal weiter).'),
               Feld('notbetrieb', 'bool', True, 'Notbetrieb bei Ausfall des Schranksensors',
                    hilfe='Neu. Liefert der Schranksensor länger als 2 min keine Werte, kühlt der Pi-Ager im 20-min-Takt '
                          'mit dem Laufzeitanteil der letzten 6 Stunden weiter (10–60 %), damit das Fleisch nicht warm '
                          'wird. Heizung, Befeuchter und Entfeuchtung bleiben aus, eine Meldung erscheint. Wurde zuletzt '
                          'nicht gekühlt (Winter) oder läuft die Regelung noch keine 3 Stunden, bleibt alles aus wie im '
                          'Original.'),
               Feld('uv_wartung_stunden', 'int', 5000, 'Wartungshinweis UV-Lampe nach', min=0, max=20000,
                    einheit='h', experte=True,
                    hilfe='Neu: UV-C-Röhren lassen nach einigen tausend Stunden deutlich nach, und in der feuchten Luft '
                          'korrodieren Lüfter und Fassung (Erfahrung aus dem Forum). Nach dieser Laufzeit erscheint '
                          'ein Hinweis. Nach dem Tausch die UV-Stunden unter System zurücksetzen. 0 = kein Hinweis.'),
               Feld('verlauf_tage', 'int', 365, 'Messwerte aufbewahren', min=7, max=3650, einheit='Tage',
                    hilfe='Ältere Messwerte werden einmal am Tag aus dem Verlauf gelöscht.'),
           )),
    Gruppe('sensoren', 'Sensoren',
           'Klimasensor im Schrank und optionaler Außensensor. Der Außensensor verbessert die Regelung: '
           'Er bestimmt die Hauptrichtung (Kühlen/Heizen) und ob Abluft entfeuchten kann.',
           (
               Feld('innen', 'choice', 'sht3x', 'Sensor im Schrank', auswahl=SENSOREN,
                    hilfe='Bauart des Klimasensors im Schrank. I²C-Sensoren (SHT, AHT) sind am genauesten. '
                          'Einbauort (Erfahrung aus dem Forum): etwa auf halber Höhe in der Nähe des Fleisches, nicht '
                          'ganz oben (zwischen oben und unten liegen oft 3–4 °C) und nicht am Verdampfer, an der '
                          'Heizung oder im Nebel des Befeuchters. Kabel nicht parallel zu 230-V-Leitungen führen.'),
               Feld('mithermometer_innen', 'str', '', 'MiThermometer innen (Name oder MAC)',
                    hilfe='Name des Sensors im Schrank, z. B. ATC_C4C134, oder seine MAC A4:C1:38:… Alles Weitere wie '
                          'beim MiThermometer außen. „Geräte suchen“ weiter unten zeigt Sensoren in Reichweite.'),
               Feld('aussen', 'choice', 'aus', 'Außensensor', auswahl=(('aus', 'kein Außensensor'),) + SENSOREN,
                    hilfe='Zweiter Sensor außerhalb des Schranks. Ein I²C-Sensor braucht eine andere I²C-Adresse als der innere '
                          '(also meist eine andere Bauart). Das Xiaomi MiThermometer (Bluetooth) geht unabhängig vom '
                          'inneren Sensor, wie im Original.'),
               Feld('mithermometer', 'str', '', 'MiThermometer außen (Name oder MAC)', legacy='@atc_device_name',
                    hilfe='Nur für „Xiaomi MiThermometer (BLE)“: Name des Sensors wie im Original, z. B. ATC_C4C134 '
                          '(steht im Display bzw. in der App), oder die MAC A4:C1:38:… Der Sensor braucht die '
                          'ATC-/pvvx-Firmware mit Werbeformat „custom“ (pvvx), „atc1441“ oder „BTHome“ ohne '
                          'Verschlüsselung. Schritt-für-Schritt-Anleitung zum Flashen weiter unten auf dieser Seite. Sensoren '
                          'in Reichweite zeigt „Geräte suchen“ weiter unten, dort lässt sich der '
                          'Sensor auch direkt übernehmen.'),
               Feld('feuchte_versatz_innen', 'float', 0.0, 'Feuchtekorrektur innen', min=-20, max=20, schritt=0.1,
                    einheit='%', legacy='@humidity_offset.innen',
                    hilfe='Wird zur gemessenen Feuchte addiert (Abgleich, z. B. mit Salztest 75 %).'),
               Feld('feuchte_versatz_aussen', 'float', 0.0, 'Feuchtekorrektur außen', min=-20, max=20, schritt=0.1,
                    einheit='%', legacy='@humidity_offset.aussen', experte=True),
               Feld('mittelung', 'int', 40, 'Mittelwert über', min=1, max=200, einheit='Messungen',
                    legacy='temp_avg_maxlen', experte=True,
                    hilfe='Gleitender Mittelwert für Grenzwertmeldungen und die Abweichung von der Reifetabelle '
                          '(wie im Original). Die Regelung selbst arbeitet mit dem aktuellen Messwert.'),
               Feld('anzeige_mittel', 'int', 3, 'Durchschnitt in der Übersicht über', min=1, max=12, einheit='h',
                    hilfe='Neu: Die großen Werte in der Übersicht sind der Durchschnitt dieses Zeitraums, darunter '
                          'steht der aktuelle Messwert. Der Zeitraum sollte mindestens einen ganzen Kühl- oder '
                          'Heizzyklus umfassen (meist 1,5–3 h), sonst schwankt der Durchschnitt mit dem Zyklus. '
                          'Weicht er vom Regelbereich ab, blinkt er langsam. Die Regelung arbeitet immer mit dem '
                          'aktuellen Messwert.'),
           )),
    Gruppe('benachrichtigung', 'Benachrichtigungen',
           'Wie im Original: Bei jedem Ereignis lässt sich wählen, ob eine E-Mail, eine Pushover- oder eine '
           'Telegram-Nachricht verschickt wird und ob der Summer ertönt. Zugangsdaten werden nur auf dem Pi '
           'gespeichert. Nach dem Speichern lässt sich jeder Kanal mit einer Testnachricht prüfen.',
           (
               Feld('ereignisse', 'ereignisse', None, 'Ereignisse',
                    hilfe='Je Ereignis die Kanäle ankreuzen. Summer „kurz“ und „lang“ spielen das Muster des Originals '
                          '(3× 0,5 s bzw. 3× 3 s), „bis quittiert“ piept, bis die Meldung behoben oder auf der '
                          'Übersicht quittiert ist. Ohne Häkchen erscheint die Meldung nur in der Oberfläche.'),
               Feld('behoben_senden', 'bool', True, 'Auch melden, wenn behoben',
                    hilfe='Wie im Original (z. B. powergood, ups_bat_ok, Mi_Sensor_ok): Ist ein Ereignis vorbei, '
                          'kommt eine zweite Nachricht über dieselben Kanäle.'),
               Feld('email_server', 'str', '', 'E-Mail: SMTP-Server',
                    hilfe='z. B. smtp.gmail.com oder der Server des eigenen Mailanbieters.'),
               Feld('email_port', 'int', 587, 'E-Mail: Port', min=1, max=65535,
                    hilfe='Wie im Original: 587 = STARTTLS, 465 = SSL, andere Ports unverschlüsselt.'),
               Feld('email_benutzer', 'str', '', 'E-Mail: Benutzername',
                    hilfe='Anmeldename am SMTP-Server, meist die eigene E-Mail-Adresse. Leer = ohne Anmeldung.'),
               Feld('email_passwort', 'secret', '', 'E-Mail: Passwort',
                    hilfe='Wird nur auf dem Pi gespeichert und nie angezeigt. Leer lassen = unverändert. Bei Gmail '
                          'und anderen Anbietern mit Zwei-Faktor-Anmeldung ein App-Passwort verwenden.'),
               Feld('email_absender', 'str', '', 'E-Mail: Absender', experte=True,
                    hilfe='Leer = Benutzername.'),
               Feld('email_empfaenger', 'str', '', 'E-Mail: Empfänger',
                    hilfe='Eine oder mehrere Adressen, durch Komma getrennt (Original: Empfängerliste).'),
               Feld('pushover_benutzer', 'secret', '', 'Pushover: Benutzerschlüssel',
                    hilfe='„Your User Key“ aus dem Pushover-Konto. Leer lassen = unverändert.'),
               Feld('pushover_token', 'secret', '', 'Pushover: API-Token',
                    hilfe='Token einer eigenen Pushover-Anwendung („Create an Application“). Leer lassen = unverändert.'),
               Feld('telegram_token', 'secret', '', 'Telegram: Bot-Token',
                    hilfe='Vom @BotFather beim Anlegen des Bots. Leer lassen = unverändert.'),
               Feld('telegram_chat', 'str', '', 'Telegram: Chat-ID',
                    hilfe='Eigene Chat-ID (z. B. über @userinfobot). Dem Bot vorher einmal schreiben, sonst darf er '
                          'keine Nachrichten senden.'),
               Feld('gotify_url', 'str', '', 'Gotify: Server-Adresse',
                    hilfe='Adresse des eigenen Gotify-Servers, z. B. https://gotify.example.org oder '
                          'http://192.168.x.y:8080 (neu, nicht im Original).'),
               Feld('gotify_token', 'secret', '', 'Gotify: App-Token',
                    hilfe='Token einer Anwendung in Gotify („Apps“ → „Create Application“). Leer lassen = unverändert.'),
               Feld('gotify_prioritaet', 'int', 8, 'Gotify: Priorität bei Störungen', min=1, max=10, experte=True,
                    hilfe='Priorität für Störungen. „Behoben“ kommt mit 5, Hinweise wie „gestartet“ mit 4. In der '
                          'Gotify-App lösen meist erst Prioritäten ab 8 einen Ton aus.'),
               Feld('monitor64_url', 'secret', '', 'Monitor64: Push-Adresse',
                    hilfe='Push-Adresse einer Monitor64-Prüfung vom Typ Push (…/api/push/<Token>). Der Pi-Ager '
                          'meldet „down“ mit Text, solange eine angekreuzte Störung besteht, sonst „up“. Die Adresse '
                          'enthält den Token und wird nie angezeigt. Leer lassen = unverändert.'),
               Feld('monitor64_herzschlag', 'int', 5, 'Monitor64: Herzschlag', einheit='min', min=0, max=60,
                    hilfe='So oft meldet der Pi-Ager seinen Zustand, auch wenn sich nichts ändert. Fällt der Pi aus, '
                          'merkt Monitor64 das am fehlenden Herzschlag. Die Periode der Prüfung in Monitor64 etwa '
                          'doppelt so lang wählen (Standard 5 min → Periode 10 min). 0 = nur bei Änderungen.'),
           )),
    Gruppe('fuehler', 'Fleischfühler und Strom',
           'Vier Fleischfühler am Analog-Digital-Wandler MCP3204 der Platine (wie im Original). Am Fühler 4 kann '
           'statt eines Thermometers der Stromsensor LEM HO 6-P stecken: Er misst den Strom des Kompressors und '
           'meldet, wenn die Kühlung nicht läuft, obwohl sie soll, oder läuft, obwohl sie aus ist.',
           (
               Feld('fleisch1', 'choice', 0, 'Fühler 1', auswahl=FUEHLER_THERMO, legacy='meat1_sensortype',
                    hilfe='Typ des Thermometers an Buchse 1. „kein Fühler“ = nicht messen und nicht anzeigen.'),
               Feld('fleisch2', 'choice', 0, 'Fühler 2', auswahl=FUEHLER_THERMO, legacy='meat2_sensortype'),
               Feld('fleisch3', 'choice', 0, 'Fühler 3', auswahl=FUEHLER_THERMO, legacy='meat3_sensortype'),
               Feld('fleisch4', 'choice', 0, 'Fühler 4 / Strom', auswahl=FUEHLER_ALLE, legacy='meat4_sensortype',
                    hilfe='Thermometer oder Stromsensor LEM-HO6P-AC bzw. -DC (Original: nur an Buchse 4).'),
               Feld('strom_pruefen', 'bool', True, 'Kühlung über den Strom überwachen', legacy='@current_check',
                    hilfe='Nur mit Stromsensor an Fühler 4. Sind die letzten drei Schaltzustände des Kompressors '
                          '„aus“, fließt aber Strom über der Schwelle, kommt „Kompressor läuft, obwohl aus“. Sind '
                          'sie „an“ und es fließt kaum Strom, kommt „Kühlung läuft nicht“ (Original '
                          'cooler_turned_off_failure / cooler_turned_on_failure).'),
               Feld('strom_schwelle', 'float', 1.0, 'Stromschwelle', min=0.1, max=10, schritt=0.1, einheit='A',
                    legacy='@current_check',
                    hilfe='Darüber gilt der Kompressor als laufend. Original 1,0 A.'),
               Feld('strom_wiederholen', 'int', 15, 'Meldung wiederholen alle', min=0, max=1440, einheit='min',
                    legacy='@current_check', hilfe='Solange der Fehler besteht. 0 = nur einmal. Original 15 min.'),
           )),
    Gruppe('waagen', 'Waagen',
           'Zwei Wägezellen mit HX711 (Waage 1: GPIO 5/6, Waage 2: GPIO 10/9). Tara und Kalibrieren weiter '
           'unten auf dieser Seite. Aus Startgewicht und aktuellem Gewicht wird der Gewichtsverlust berechnet.',
           tuple(f for nr in (1, 2) for f in (
               Feld(f'waage{nr}_aktiv', 'bool', False, f'Waage {nr} messen', legacy=f'@scale{nr}',
                    hilfe='Nur einschalten, wenn eine Wägezelle angeschlossen ist.'),
               Feld(f'waage{nr}_startgewicht', 'int', 0, f'Waage {nr}: Startgewicht', min=0, max=100000, einheit='g',
                    legacy=f'take_off_weight_scale{nr}',
                    hilfe='Gewicht der Ware beim Einhängen. Daraus der Gewichtsverlust in % (Original: Abnahme). '
                          '0 = keine Berechnung.'),
               Feld(f'waage{nr}_referenz', 'float', 1.0, f'Waage {nr}: Referenzwert', min=-1e7, max=1e7, experte=True,
                    schritt='any', legacy=f'@scale{nr}',
                    hilfe='Rohwert je Gramm. Wird beim Kalibrieren ermittelt, von Hand nur bei bekanntem Wert ändern.'),
               Feld(f'waage{nr}_nullpunkt', 'float', 0.0, f'Waage {nr}: Nullpunkt', min=-1e9, max=1e9, experte=True,
                    schritt='any', legacy=f'@scale{nr}', hilfe='Wird mit Tara gesetzt.'),
               Feld(f'waage{nr}_messungen', 'int', 20, f'Waage {nr}: Messungen für den Mittelwert', min=3, max=100,
                    experte=True, legacy=f'@scale{nr}',
                    hilfe='Gefiltert wird über so viele Werte (größter und kleinster weg, nur Werte innerhalb einer '
                          'Standardabweichung). Original 20.'),
               Feld(f'waage{nr}_gain', 'choice', 128, f'Waage {nr}: Verstärkung', experte=True, legacy=f'@scale{nr}',
                    auswahl=((128, '128 (Kanal A)'), (64, '64 (Kanal A)'), (32, '32 (Kanal B)'))),
           ))),
    Gruppe('anbindung', 'MQTT, Webcam, Display',
           'Anbindung an andere Systeme und Zubehör.',
           (
               Feld('mqtt_aktiv', 'bool', False, 'MQTT senden', legacy='@mqtt',
                    hilfe='Alle 5 s alle Werte an einen MQTT-Broker (z. B. Home Assistant), Themen wie im Original: '
                          '<Name>/status/temperature_avg, …/status_cooling_compressor, …/scale1 usw. Bei eingeschalteter Webcam '
                          'geht jedes neue Bild nach <Name>/webcam/bild.'),
               Feld('mqtt_broker', 'str', '', 'MQTT: Broker', legacy='@mqtt',
                    hilfe='Name oder Adresse des Brokers.'),
               Feld('mqtt_port', 'int', 1883, 'MQTT: Port', min=1, max=65535, legacy='@mqtt'),
               Feld('mqtt_benutzer', 'str', '', 'MQTT: Benutzer', legacy='@mqtt'),
               Feld('mqtt_passwort', 'secret', '', 'MQTT: Passwort', legacy='@mqtt',
                    hilfe='Leer lassen = unverändert.'),
               Feld('mqtt_erkennung', 'choice', 'alles', 'MQTT: Home Assistant automatisch einrichten',
                    auswahl=(('alles', 'alle Werte und Webcam-Bild'), ('bild', 'nur Webcam-Bild'), ('aus', 'aus')),
                    hilfe='Legt den Pi-Ager in Home Assistant von selbst als Gerät an (MQTT Discovery), ohne '
                          'Eintrag in der configuration.yaml. „Nur Webcam-Bild“ passt, wenn die Werte dort schon '
                          'von Hand eingerichtet sind. Umstellen entfernt nicht mehr gewünschte Einträge wieder.'),
               Feld('mqtt_praefix', 'str', '', 'MQTT: Name vor /status', experte=True,
                    hilfe='Leer = Rechnername wie im Original (z. B. pi-ager/status/…).'),
               Feld('webcam_aktiv', 'bool', False, 'Webcam',
                    hilfe='Kamera für einen Blick in den Schrank, auf Übersicht und System. Ein Bild wird nur beim '
                          'Aufruf aufgenommen, höchstens alle 5 Sekunden.'),
               Feld('webcam_art', 'choice', 'usb', 'Webcam: Art',
                    auswahl=(('usb', 'USB-Kamera (wie im Original, fswebcam)'),
                             ('picam', 'Raspberry-Pi-Kamera (Flachbandkabel, rpicam-still)'),
                             ('url', 'Netzwerkkamera: Standbild-Adresse (HTTP)'),
                             ('rtsp', 'Netzwerkkamera: Videostrom (RTSP, ffmpeg)')),
                    hilfe='Neu: Außer USB-Kameras gehen die Kamera am Kamera-Anschluss des Pi (Kameramodul 1 bis 3, '
                          'HQ, auch Nachbauten mit libcamera-Treiber) und Netzwerkkameras. Unten auf dieser Seite '
                          'zeigt „Kameras suchen“, was am Pi angeschlossen ist.'),
               Feld('webcam_geraet', 'str', '/dev/video0', 'Webcam: Gerät',
                    hilfe='Bei USB-Kameras /dev/video0, /dev/video1 … („Kameras suchen“ unten). Bei der Pi-Kamera die '
                          'Nummer der Kamera, meist 0.'),
               Feld('webcam_adresse', 'str', '', 'Webcam: Adresse',
                    hilfe='Standbild: z. B. http://192.168.x.y/snapshot.jpg oder bei ESP32-CAM http://…/capture. '
                          'Videostrom: z. B. rtsp://192.168.x.y:554/stream1. Benutzer und Passwort, falls nötig, '
                          'in der Form rtsp://benutzer:passwort@… – die Adresse wird nie im Protokoll angezeigt.'),
               Feld('webcam_licht', 'bool', True, 'Webcam: Licht beim Bild',
                    hilfe='Neu: Für jedes Webcam-Bild geht das Licht einige Sekunden an, egal wie das Licht sonst '
                          'eingestellt ist. Ohne Licht ist das Bild im geschlossenen Schrank schwarz.'),
               Feld('webcam_aufloesung', 'choice', '1280x720', 'Webcam: Auflösung',
                    auswahl=(('640x480', '640 × 480'), ('1280x720', '1280 × 720'), ('1920x1080', '1920 × 1080'))),
               Feld('display_aktiv', 'bool', False, 'Nextion-Display',
                    hilfe='Touch-Display Nextion an der seriellen Schnittstelle (GPIO 14/15) mit der Firmware des '
                          'Originals. Zeigt Werte und Schaltzustände, schaltet Licht und Pi-Ager, Sollwerte änderbar.'),
               Feld('display_typ', 'choice', 1, 'Display-Typ', legacy='tft_display_type',
                    hilfe='Steht auf der Rückseite des Displays. Bestimmt, welche mitgelieferte Firmware weiter '
                          'unten übertragen wird (wie im Original).',
                    auswahl=((1, 'NX3224K028'), (2, 'NX3224F028'), (3, 'NX3224T028'), (4, 'NX3224K024'),
                             (5, 'NX3224F024'), (6, 'NX3224T024'))),
               Feld('display_werte', 'choice', 'durchschnitt', 'Display: Temperatur und Feuchte',
                    auswahl=(('durchschnitt', 'Durchschnitt wie in der Übersicht'), ('aktuell', 'aktueller Messwert'))),
               Feld('display_warnen', 'bool', True, 'Display: Abweichung und Störung anzeigen',
                    hilfe='Neu: Liegt der Durchschnitt außerhalb der Schaltpunkte oder ist eine Störung aktiv, '
                          'blinkt der Wert am Display langsam rot – wie in der Übersicht. Reine Hinweise (Abtauen, '
                          'Tür offen, Batterie des Außensensors) blinken nicht.'),
               Feld('display_hell', 'int', 100, 'Display: Helligkeit', min=5, max=100, einheit='%'),
               Feld('display_nacht_hell', 'int', 20, 'Display: Helligkeit nachts', min=5, max=100, einheit='%',
                    hilfe='Neu: Zwischen „Nacht ab“ und „Nacht bis“ ist das Display dunkler. Ganz dunkel wird es '
                          'über „aus nach“ (dann weckt Antippen es, ohne etwas auszulösen).'),
               Feld('display_nacht_von', 'time', '22:00', 'Display: Nacht ab'),
               Feld('display_nacht_bis', 'time', '06:00', 'Display: Nacht bis'),
               Feld('display_schlaf', 'int', 60, 'Display: aus nach', min=0, max=3600, einheit='s',
                    hilfe='Ohne Berührung geht das Display nach dieser Zeit aus (Original 60 s). 0 = bleibt an.'),
               Feld('display_qr', 'str', 'https://piager.kloudt.de', 'Display: QR-Code',
                    hilfe='Adresse im QR-Code auf der Info-Seite des Displays (Original: http://pi-ager.org). Höchstens 30 Zeichen, zum Beispiel das Handbuch oder die Adresse der eigenen Weboberfläche. Leer = wie im Original.'),
               Feld('schaltzustand_melden', 'bool', False, 'Schaltzustände melden', experte=True,
                    hilfe='Bei jedem Schaltwechsel eines Relais eine Meldung „Schaltzustand geändert“ auslösen '
                          '(Original GPIO_status_changed). Kanäle unter Benachrichtigungen. Erzeugt viele Meldungen.'),
           )),
    Gruppe('sicherung', 'Sicherung auf NAS',
           'Regelmäßige Sicherung auf eine NFS-Freigabe (Original pi-ager_backup.sh). Gesichert werden '
           'Einstellungen, Reifetabellen, Gelerntes und Messwerte; auf Wunsch zusätzlich ein Abbild der SD-Karte. '
           'Die Sicherung wird mit dem Passwort der Weboberfläche verschlüsselt (AES-256), weil sie Zugangsdaten '
           'enthält und eine NFS-Freigabe oft für das ganze Heimnetz lesbar ist. Stand, sofort sichern '
           'und entschlüsseln: unten auf dieser Seite.',
           (
               Feld('nfs_aktiv', 'bool', False, 'Sicherung auf NFS', legacy='@nfs'),
               Feld('nfs_freigabe', 'str', '', 'NFS-Freigabe', legacy='@nfs',
                    hilfe='Server und Pfad, z. B. nas:/volume1/backup oder 192.168.x.y:/export/piager.'),
               Feld('nfs_optionen', 'str', 'soft,nosuid,nodev', 'Mount-Optionen', experte=True, legacy='@nfs'),
               Feld('nfs_anzahl', 'int', 3, 'Anzahl aufheben', min=1, max=30, legacy='@nfs',
                    hilfe='Ältere Sicherungen werden gelöscht.'),
               Feld('nfs_name', 'str', 'PiAgerBackup', 'Name', legacy='@nfs'),
               Feld('nfs_uhrzeit', 'time', '03:15', 'Uhrzeit', hilfe='Täglich um diese Uhrzeit.'),
               Feld('nfs_abbild', 'bool', False, 'Zusätzlich Abbild der SD-Karte',
                    hilfe='Ganzes System als .img.gz (wie das Original). Dauert lange und braucht Platz in Größe der '
                          'belegten Karte. Nicht während eine Reifetabelle läuft (wie im Original).'),
           )),
    Gruppe('kalibrierung', 'Kalibrierung',
           'Einmal messen, wie sich der Schrank verhält, und daraus die Startwerte der Automatik setzen. '
           'Gestartet wird oben auf dieser Seite.',
           (
               Feld('temperaturen', 'choice', 'kennlinie', 'Temperaturen',
                    auswahl=(('kennlinie', 'wie die Kennlinie (Tabelle des Originals)'), ('liste', 'eigene Liste')),
                    hilfe='Wie die Kennlinie: gemessen wird bei den Solltemperaturen der Tabelle „Versatz nach '
                          'Solltemperatur“ unter Temperaturregelung, im Original 22, 18, 14, 10, 6 und 2 °C. So passt das '
                          'Ergebnis Zeile für Zeile zur Tabelle. Dauer dann meist 20–35 Stunden. Eigene Liste: nur die '
                          'Temperaturen aus dem nächsten Feld, z. B. die, bei denen gereift wird.'),
               Feld('stufen', 'temperaturliste', '16, 12, 8, 4', 'Eigene Temperaturen',
                    hilfe='Nur bei „eigene Liste“. Durch Komma getrennt, Nachkommastellen mit Punkt (z. B. 16, 12.5, 8). '
                          'Gemessen wird von warm nach kalt, bei kalter Umgebung von kalt nach warm. Je Temperatur: Abkühlzeit, '
                          'Nachlauf von Kompressor und Heizung, tatsächliche Schwankung (max. Hysterese), Lauf- und '
                          'Pausenzeiten, Feuchteänderung beim Kühlen und Nachlauf des Befeuchters. Je Temperatur 1–4 Stunden.'),
               Feld('zyklen', 'int', 3, 'Kühltakte je Temperatur', min=2, max=6,
                    hilfe='So viele vollständige Kühltakte werden je Temperatur gemessen und gemittelt.'),
               Feld('befeuchter', 'bool', True, 'Befeuchter messen',
                    hilfe='Je Temperatur in einer Kompressorpause kurz um 3 % befeuchten und messen, wie weit die '
                          'Feuchte danach noch steigt.'),
               Feld('heiztest', 'bool', True, 'Heizung messen',
                    hilfe='Zum Schluss von der kältesten Temperatur um 3 °C aufheizen und den Nachlauf der Heizung messen.'),
               Feld('uebernehmen', 'bool', True, 'Ergebnis automatisch übernehmen',
                    hilfe='Die gemessenen Nachläufe werden Startwerte der lernenden Regelung. Die Werte davor werden '
                          'aufgehoben und lassen sich unter System zurückholen. Aus = erst auf Knopfdruck übernehmen.'),
               Feld('beim_ersten_start', 'bool', True, 'Beim ersten Start kalibrieren',
                    hilfe='Startet die Kalibrierung einmal von selbst, wenn die Regelung zum ersten Mal läuft und noch '
                          'nie kalibriert wurde – nur ohne laufende Reifetabelle. Bei der Übernahme aus dem Original '
                          'wird das abgeschaltet, weil dann meist schon Ware im Schrank hängt.'),
               Feld('hoechstdauer', 'int', 240, 'Höchstdauer je Temperatur', min=30, max=720, einheit='min', experte=True,
                    hilfe='Gilt getrennt fürs Anfahren und fürs Halten. Erreicht der Schrank eine Temperatur in dieser '
                          'Zeit nicht oder taktet nicht, geht es mit dem weiter, was bis dahin gemessen ist. Steigt oder '
                          'fällt die Temperatur beim Anfahren praktisch nicht mehr (unter 0,5 °C in 30 min), geht es '
                          'schon vorher von selbst mit der nächsten erreichbaren Temperatur weiter. Ebenso, wenn der Schrank '
                          'eine Temperatur ohne Kühlen und Heizen hält, weil es außen fast gleich warm ist.'),
           )),
    Gruppe('wlan', 'WLAN',
           'Funknetz des Pi-Ager: Netze suchen, verbinden, gespeicherte Netze vergessen. Wie im Original unter '
           'Admin → WLAN-Einrichtung.',
           (
               Feld('land', 'choice', 'DE', 'Land (WLAN-Ländercode)', auswahl=WLAN_LAENDER,
                    hilfe='Legt fest, welche Kanäle und Sendeleistung erlaubt sind. Ohne passenden Ländercode '
                          'findet der Pi manche Netze nicht, vor allem im 5-GHz-Band. Wird beim Speichern sofort '
                          'gesetzt.'),
               Feld('hotspot', 'choice', 'ersatz', 'Hotspot',
                    auswahl=(('aus', 'aus'), ('ersatz', 'nur ohne WLAN (Ersatz)'), ('dauerhaft', 'dauerhaft (zusätzlich zum WLAN)')),
                    hilfe='Eigenes Funknetz des Pi-Ager, Adresse der Weboberfläche dann http://10.0.0.1. „Nur ohne WLAN“: '
                          'startet, wenn kein WLAN eingerichtet ist oder es 2 Minuten weg ist, und versucht alle '
                          '5 Minuten zurück ins WLAN (nicht, solange jemand am Hotspot hängt und das WLAN nicht in '
                          'Reichweite ist). „Dauerhaft“: wie im Original immer an, zusätzlich zum WLAN; er läuft '
                          'dann auf dem Kanal des Heimnetzes, weil der WLAN-Chip des Pi nur einen Kanal gleichzeitig kann.'),
               Feld('hotspot_name', 'str', 'pi-ager', 'Hotspot: Name (SSID)', hilfe='Wie im Original „pi-ager“.'),
               Feld('hotspot_kennwort', 'secret', '1234567890', 'Hotspot: Kennwort',
                    hilfe='Mindestens 8, höchstens 63 Zeichen. Das Original-Kennwort 1234567890 kennt jeder - bitte ändern.'),
               Feld('hotspot_internet', 'bool', False, 'Hotspot: Heimnetz und Internet weitergeben',
                    hilfe='Aus (empfohlen): Geräte am Hotspot erreichen nur den Pi-Ager. An: wie im Original auch das '
                          'Heimnetz und das Internet über den Pi-Ager.'),
           )),
    Gruppe('system', 'System',
           'Allgemeine Einstellungen.',
           (
               Feld('oeffentlich_lesen', 'bool', True, 'Übersicht ohne Anmeldung',
                    hilfe='Übersicht und Diagramme sind ohne Passwort lesbar (nur anzeigen). Alles, '
                          'was etwas verändert, verlangt immer die Anmeldung. Ist der Pi-Ager aus dem Internet '
                          'erreichbar, besser ausschalten.'),
               Feld('sprache', 'choice', 'auto', 'Sprache', auswahl=(('auto', 'wie im Browser eingestellt'), ('de', 'Deutsch'), ('en', 'English')),
                    hilfe='Sprache der Oberfläche und der Benachrichtigungen. „wie im Browser“ zeigt Englisch, wenn der '
                          'Browser Englisch bevorzugt, sonst Deutsch; Benachrichtigungen sind dann deutsch. Auf einem '
                          'einzelnen Gerät lässt sich die Sprache unten auf jeder Seite wählen.'),
               Feld('layout', 'choice', 'auto', 'Layout',
                    auswahl=(('auto', 'automatisch (hell oder dunkel wie das Gerät)'), ('original', 'Original (wie Pi-Ager 4.1.3)'),
                             ('weiss', 'Weiß'), ('dunkel', 'Dunkel'), ('warm', 'Warm (hell)')),
                    hilfe='Aussehen der Oberfläche für alle Geräte. „automatisch“ folgt der Hell-/Dunkel-Einstellung '
                          'von Handy oder PC (bisheriges Verhalten). Auf einem einzelnen Gerät lässt sich das Layout '
                          'zusätzlich unten auf jeder Seite umstellen.'),
               Feld('messintervall', 'int', 5, 'Regelzyklus', min=2, max=30, einheit='s', experte=True,
                    hilfe='Abstand zwischen zwei Messungen und Regelentscheidungen.'),
               Feld('speichern_alle', 'int', 60, 'Messwerte speichern alle', min=10, max=600, einheit='s',
                    legacy='save_temperature_humidity_loops', legacy_faktor=5,
                    hilfe='Abstand der Messpunkte im Verlauf. Kürzer = genauere Diagramme, mehr Daten.'),
               Feld('update_quelle', 'str', 'reneklandt/pi-ager', 'Updates: GitHub-Projekt', experte=True,
                    hilfe='Besitzer/Projekt auf GitHub, in dessen Releases nach neuen Versionen gesucht wird '
                          '(System → Update und Sicherung → „Nach Updates suchen“).'),
               Feld('update_token', 'secret', '', 'Updates: Zugangsschlüssel (Token)',
                    hilfe='Nur nötig, wenn das GitHub-Projekt privat ist: ein „fine-grained personal access token“ '
                          'mit nur Lesezugriff auf „Contents“ dieses einen Projekts. Wird nie angezeigt. '
                          'Leer lassen = unverändert.'),
               Feld('update_seite', 'str', 'https://github.com/reneklandt/pi-ager/releases', 'Download-Seite für Updates',
                    experte=True,
                    hilfe='Für das Update von Hand: Dort die Datei pi-ager-<Version>.tar.gz herunterladen und auf der '
                          'Update-Seite hochladen.'),
           )),
)


def alle_felder():
    for g in GRUPPEN:
        for f in g.felder:
            yield g, f


def _standard(f):
    if f.typ == 'ereignisse':
        from ..core.benachrichtigung import standard_ereignisse
        return standard_ereignisse()
    return f.default


def standardwerte():
    return {g.name: {f.name: _standard(f) for f in g.felder} for g in GRUPPEN}


def feld(gruppe, name):
    for g in GRUPPEN:
        if g.name == gruppe:
            for f in g.felder:
                if f.name == name:
                    return f
    raise KeyError(f'{gruppe}.{name}')


# ------------------------------------------------------------------ Darstellung der Einstellungsseiten
# Abschnitte je Gruppe (Reihenfolge der Seite) und Bedingungen, wann ein Feld sichtbar ist.
# Bedingung: "feld" (an/gesetzt), "feld=a,b" (einer der Werte), "feld!=a"; "|" = oder, "&" = und ("&" bindet staerker
# als nichts - es gibt keine Klammern: "a | b & c" heisst a oder (b und c)). Verweise nur innerhalb der Gruppe.
# Ausgeblendete Felder behalten ihren Wert und werden beim Speichern mitgeschickt.
NAVIGATION = (      # Seiten der Oberflaeche (SEITEN), nicht die Gruppen in settings.json
    ('Regelung', ('betrieb', 'temperatur', 'feuchte', 'luft', 'licht', 'abtauen', 'grenzen', 'kalibrierung')),
    ('Ausstattung', ('sensoren', 'fuehler', 'waagen', 'webcam', 'display')),
    ('Meldungen und Daten', ('benachrichtigung', 'mqtt', 'sicherung')),
    ('System', ('wlan', 'system')),
)

# Gruppen, die in der Oberflaeche auf mehrere Seiten verteilt sind: (seite, titel, hilfe, abschnitte)
_TEILSEITEN = {
    'anbindung': (
        ('mqtt', 'MQTT', 'Alle Werte regelmäßig an einen MQTT-Broker senden, z. B. für Home Assistant.',
         ('MQTT', 'Meldungen')),
        ('webcam', 'Webcam', 'Bild einer USB-Webcam, des Kameramoduls oder einer Netzwerkkamera auf der Übersicht.',
         ('Webcam',)),
        ('display', 'Nextion-Display', 'Anzeige am Schrank: Werte, Helligkeit, Nachtzeit und Firmware.',
         ('Nextion-Display',)),
    ),
}

_LAYOUT = {
    'temperatur': (
        ('Schaltpunkte', ('hysterese_primaer', 'hysterese_sekundaer', 'richtung', 'kennlinie')),
        ('Lernende Regelung', ('lernen', 'lern_intervall')),
        ('Kompressorschutz', ('kompressor_pause', 'kompressor_mindestlauf', 'wechselsperre')),
    ),
    'feuchte': (
        ('Befeuchten', ('hysterese_befeuchten', 'saettigung', 'kennlinie_befeuchter')),
        ('Entfeuchten', ('entfeuchten_mit', 'hysterese_entfeuchten', 'kennlinie_entfeuchter', 'entfeuchter_nachlauf')),
        ('Absolute Feuchte (Taupunkt)', ('abs_feuchte_pruefen', 'abs_feuchte_hysterese')),
        ('Weitere', ('auf_solltemperatur', 'lernen')),
    ),
    'luft': (
        ('Umluft', ('umluft_modus', 'umluft_ein', 'umluft_aus', 'umluft_verzoegerung_kuehlen', 'uv_umluft')),
        ('Abluft', ('abluft_ein', 'abluft_aus', 'abluft_zeit_pruefen')),
    ),
    'licht': (
        ('Licht', ('licht_modus', 'licht_ein', 'licht_aus', 'licht_start')),
        ('UV-Licht', ('uv_modus', 'uv_ein', 'uv_aus', 'uv_start')),
        ('Türschalter', ('schalter_uv', 'schalter_licht')),
    ),
    'abtauen': (
        ('Nach Zeit', ('zyklus', 'zyklus_stunden')),
        ('Bei nachlassender Kühlleistung', ('automatisch', 'leistungsabfall', 'mindestabstand')),
        ('Ablauf', ('temperatur', 'halten', 'grenze', 'umluft', 'hoechstdauer', 'abtropfen')),
    ),
    'grenzen': (
        ('Temperaturgrenzen', ('temp_min', 'temp_max', 'grenzen_hysterese')),
        ('Abweichung von der Reifetabelle', ('tabelle_abweichung_t', 'tabelle_abweichung_rh')),
        ('Befeuchter überwachen', ('befeuchter_ueberwachung', 'befeuchter_toleranz', 'befeuchter_wartezeit')),
        ('Sensorausfall und Strom', ('notbetrieb', 'akku_abschalten', 'netzausfall_aus')),
        ('Wartung und Verlauf', ('uv_wartung_stunden', 'verlauf_tage')),
    ),
    'sensoren': (
        ('Sensor im Schrank', ('innen', 'mithermometer_innen', 'feuchte_versatz_innen')),
        ('Sensor außen', ('aussen', 'mithermometer', 'feuchte_versatz_aussen')),
        ('Messung', ('mittelung', 'anzeige_mittel')),
    ),
    'benachrichtigung': (
        ('Ereignisse', ('ereignisse', 'behoben_senden')),
        ('E-Mail', ('email_server', 'email_port', 'email_benutzer', 'email_passwort', 'email_absender',
                    'email_empfaenger'), True),
        ('Telegram', ('telegram_token', 'telegram_chat'), True),
        ('Pushover', ('pushover_benutzer', 'pushover_token'), True),
        ('Gotify', ('gotify_url', 'gotify_token', 'gotify_prioritaet'), True),
        ('Monitor64', ('monitor64_url', 'monitor64_herzschlag'), True),
    ),
    'fuehler': (
        ('Fleischfühler', ('fleisch1', 'fleisch2', 'fleisch3', 'fleisch4')),
        ('Kompressor über Strom prüfen', ('strom_pruefen', 'strom_schwelle', 'strom_wiederholen'), False,
         'Nur mit Stromsensor (LEM HO 6-P) an Fühler 4. Dafür oben bei Fühler 4 den Stromsensor wählen.'),
    ),
    'waagen': (
        ('Waage 1', ('waage1_aktiv', 'waage1_startgewicht', 'waage1_referenz', 'waage1_nullpunkt', 'waage1_messungen',
                     'waage1_gain')),
        ('Waage 2', ('waage2_aktiv', 'waage2_startgewicht', 'waage2_referenz', 'waage2_nullpunkt', 'waage2_messungen',
                     'waage2_gain')),
    ),
    'anbindung': (
        ('MQTT', ('mqtt_aktiv', 'mqtt_broker', 'mqtt_port', 'mqtt_benutzer', 'mqtt_passwort', 'mqtt_erkennung',
                  'mqtt_praefix')),
        ('Nextion-Display', ('display_aktiv', 'display_typ', 'display_werte', 'display_warnen', 'display_hell',
                             'display_nacht_hell', 'display_nacht_von', 'display_nacht_bis', 'display_schlaf',
                             'display_qr')),
        ('Webcam', ('webcam_aktiv', 'webcam_art', 'webcam_geraet', 'webcam_adresse', 'webcam_aufloesung',
                    'webcam_licht')),
        ('Meldungen', ('schaltzustand_melden',)),
    ),
    'sicherung': (
        ('Sicherung auf NAS', ('nfs_aktiv', 'nfs_freigabe', 'nfs_optionen', 'nfs_anzahl', 'nfs_name', 'nfs_uhrzeit',
                               'nfs_abbild')),
    ),
    'kalibrierung': (
        ('Temperaturen', ('temperaturen', 'stufen', 'zyklen', 'hoechstdauer')),
        ('Zusätzliche Messungen', ('befeuchter', 'heiztest')),
        ('Ergebnis', ('uebernehmen', 'beim_ersten_start')),
    ),
    'system': (
        ('Zugriff', ('oeffentlich_lesen',)),
        ('Darstellung', ('sprache', 'layout')),
        ('Messen und Speichern', ('messintervall', 'speichern_alle')),
        ('Updates', ('update_quelle', 'update_token', 'update_seite')),
    ),
}

_WENN = {
    'temperatur': {'lern_intervall': 'lernen'},
    'feuchte': {'hysterese_entfeuchten': 'entfeuchten_mit!=keins', 'kennlinie_entfeuchter': 'entfeuchten_mit!=keins',
                'entfeuchter_nachlauf': 'entfeuchten_mit=abluft_entfeuchter,entfeuchter',
                'abs_feuchte_hysterese': 'abs_feuchte_pruefen'},
    'luft': {'umluft_ein': 'umluft_modus=zeit', 'umluft_aus': 'umluft_modus=zeit',
             'umluft_verzoegerung_kuehlen': 'umluft_modus=zeit'},
    'licht': {'licht_ein': 'licht_modus=zyklus,uhrzeit', 'licht_aus': 'licht_modus=zyklus',
              'licht_start': 'licht_modus=uhrzeit', 'uv_ein': 'uv_modus=zyklus,uhrzeit', 'uv_aus': 'uv_modus=zyklus',
              'uv_start': 'uv_modus=uhrzeit'},
    'abtauen': {'zyklus_stunden': 'zyklus', 'leistungsabfall': 'automatisch', 'mindestabstand': 'automatisch',
                **{n: 'zyklus | automatisch' for n in ('temperatur', 'halten', 'grenze', 'umluft', 'hoechstdauer',
                                                        'abtropfen')}},
    'grenzen': {'befeuchter_toleranz': 'befeuchter_ueberwachung', 'befeuchter_wartezeit': 'befeuchter_ueberwachung'},
    'sensoren': {'feuchte_versatz_aussen': 'aussen!=aus',
                 'mithermometer_innen': 'innen=mithermometer', 'mithermometer': 'aussen=mithermometer'},
    'fuehler': {'strom_pruefen': 'fleisch4=18,19', 'strom_schwelle': 'strom_pruefen & fleisch4=18,19',
                'strom_wiederholen': 'strom_pruefen & fleisch4=18,19'},
    'waagen': {f'waage{n}_{k}': f'waage{n}_aktiv' for n in (1, 2)
               for k in ('startgewicht', 'referenz', 'nullpunkt', 'messungen', 'gain')},
    'anbindung': {**{k: 'mqtt_aktiv' for k in ('mqtt_broker', 'mqtt_port', 'mqtt_benutzer', 'mqtt_passwort',
                                               'mqtt_erkennung', 'mqtt_praefix')},
                  'display_typ': 'display_aktiv', 'display_werte': 'display_aktiv', 'display_warnen': 'display_aktiv',
                  'display_hell': 'display_aktiv', 'display_nacht_hell': 'display_aktiv',
                  'display_nacht_von': 'display_aktiv', 'display_nacht_bis': 'display_aktiv',
                  'display_schlaf': 'display_aktiv', 'webcam_art': 'webcam_aktiv', 'webcam_geraet': 'webcam_aktiv & webcam_art=usb,picam',
                  'webcam_adresse': 'webcam_aktiv & webcam_art=url,rtsp',
                  'webcam_aufloesung': 'webcam_aktiv & webcam_art=usb,picam', 'webcam_licht': 'webcam_aktiv'},
    'sicherung': {k: 'nfs_aktiv' for k in ('nfs_freigabe', 'nfs_optionen', 'nfs_anzahl', 'nfs_name', 'nfs_uhrzeit',
                                           'nfs_abbild')},
    'kalibrierung': {'stufen': 'temperaturen=liste'},
}


def _darstellung_anwenden():
    from dataclasses import replace
    neu = []
    for g in GRUPPEN:
        felder = {f.name: replace(f, wenn=_WENN.get(g.name, {}).get(f.name, '')) for f in g.felder}
        layout = _LAYOUT.get(g.name)
        if layout:
            namen = [n for a in layout for n in a[1]]
            assert sorted(namen) == sorted(felder), f'Layout {g.name} passt nicht zu den Feldern'
            abschnitte = tuple((a[0], a[1], a[2] if len(a) > 2 else False, a[3] if len(a) > 3 else '')
                               for a in layout)
            g = replace(g, felder=tuple(felder[n] for n in namen), abschnitte=abschnitte)
        else:
            g = replace(g, felder=tuple(felder.values()), abschnitte=(('', tuple(felder), False, ''),))
        for f in g.felder:
            for name in _bedingung_namen(f.wenn):
                assert name in felder, f'{g.name}.{f.name}: Bedingung auf unbekanntes Feld {name}'
        neu.append(g)
    return tuple(neu)


def _bedingung_teile(wenn):
    """'a | b=x,y & c!=z' -> [[('a', None, None)], [('b', '=', ['x','y']), ('c', '!=', ['z'])]]"""
    oder = []
    for teil in wenn.split('|'):
        und = []
        for atom in teil.split('&'):
            atom = atom.strip()
            if not atom:
                continue
            for op in ('!=', '='):
                if op in atom:
                    n, w = atom.split(op, 1)
                    und.append((n.strip(), op, [x.strip() for x in w.split(',')]))
                    break
            else:
                und.append((atom, None, None))
        if und:
            oder.append(und)
    return oder


def _bedingung_namen(wenn):
    return {n for und in _bedingung_teile(wenn) for n, _, _ in und}


def bedingung_erfuellt(wenn, werte):
    """werte: Werte der Gruppe. Leere Bedingung = immer sichtbar."""
    if not wenn:
        return True
    def atom(n, op, w):
        v = werte.get(n)
        if op is None:
            return bool(v) and v not in ('0', 'aus', 'false')
        treffer = str(v) in w
        return treffer if op == '=' else not treffer
    return any(all(atom(*a) for a in und) for und in _bedingung_teile(wenn))


GRUPPEN = _darstellung_anwenden()


def _seiten_bilden():
    from dataclasses import replace
    raus = {}
    for g in GRUPPEN:
        if g.name not in _TEILSEITEN:
            raus[g.name] = g
            continue
        for name, titel, hilfe, abschnitte in _TEILSEITEN[g.name]:
            ab = tuple(a for a in g.abschnitte if a[0] in abschnitte)
            namen = {n for a in ab for n in a[1]}
            raus[name] = replace(g, name=name, titel=titel, hilfe=hilfe, daten=g.name, abschnitte=ab,
                                 felder=tuple(f for f in g.felder if f.name in namen))
        verteilt = sorted(f.name for n in _TEILSEITEN[g.name] for f in raus[n[0]].felder)
        assert verteilt == sorted(f.name for f in g.felder), f'Teilseiten {g.name} decken nicht alle Felder ab'
    return raus


SEITEN = _seiten_bilden()     # Einstellungsseiten der Oberflaeche: name -> Gruppe (daten = Gruppe in settings.json)
assert sorted(n for _, namen in NAVIGATION for n in namen) == sorted(SEITEN), 'NAVIGATION passt nicht zu SEITEN'

