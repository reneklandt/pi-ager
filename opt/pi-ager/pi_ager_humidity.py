# -*- coding: utf-8 -*-
"""
Feuchteregelung: Schaltschwellen und Messung der maximal erreichbaren Schrankfeuchte.

1. humidity_thresholds() berechnet die Ein-/Ausschaltpunkte fuer Befeuchter und
   Entfeuchter. Dieselbe Rechnung steht in var/www/modules/funclib.php
   (humidity_thresholds) fuer die Anzeige - beide immer gemeinsam aendern.

   Gegenueber der Originallogik:
   - Die Obergrenze ist saturation_point - 1 (maximal erreichbare Feuchte). Liegt der
     Ausschaltpunkt dort, wird der Einschaltpunkt mitverschoben, damit immer eine
     Mindestbreite bleibt (vorher konnten Ein- und Ausschaltpunkt zusammenfallen ->
     Relais flattert alle 5 s).
   - Modus 4: Befeuchter und Entfeuchter bekommen eine Totzone. Vorher schaltete der
     Befeuchter erst bei Sollwert + Hysterese/2 ab - genau dort, wo der Entfeuchter
     einschaltet (und umgekehrt). Beide Geraete arbeiteten so im Wechsel gegeneinander.

2. Kalibrierung (Weboberflaeche -> Einstellungen -> Allgemeine Konfiguration):
   Der Befeuchter laeuft dauerhaft (Entfeuchter, Abluft und Befeuchtersperre aus,
   Temperaturregelung normal), bis die Feuchte nicht mehr steigt. Der Plateauwert ist
   die maximal erreichbare Feuchte und wird als saturation_point uebernommen.

   Schluessel in current_values:
     humidity_cal_request   1 = Start, -1 = Abbruch (schreibt die Weboberflaeche)
     humidity_cal_state     0 bereit, 1 laeuft, 2 fertig, 3 abgebrochen, 4 Zeitlimit (fertig ohne Plateau)
     humidity_cal_start     Unix-Zeit des Starts
     humidity_cal_current   aktuelle Feuchte waehrend der Messung
     humidity_cal_result    gemessene maximale Feuchte in %
     humidity_cal_temp      mittlere Schranktemperatur waehrend des Plateaus
     humidity_cal_old_sat   saturation_point vor der Uebernahme
     humidity_cal_end       Unix-Zeit des Endes
"""
import os
import time
import globals
import pi_ager_database
import pi_ager_names
from main.pi_ager_cl_logger import cl_fact_logger

MIN_BAND = 2.0           # Mindestabstand Ein-/Ausschaltpunkt in %

# Zeiten der Kalibrierung in Sekunden. PIAGER_KALIB_TEMPO nur fuer den Emulator (Zeitraffer).
_TEMPO = max(1.0, float(os.environ.get('PIAGER_KALIB_TEMPO', '1') or 1))
KAL_FENSTER = 15 * 60 / _TEMPO        # Vergleichsfenster
KAL_MIN = 30 * 60 / _TEMPO            # Mindestdauer
KAL_MAX = 180 * 60 / _TEMPO           # Zeitlimit
KAL_ANSTIEG = 0.5                     # Plateau: Mittelwert stieg im letzten Fenster um weniger als 0,5 %
KAL_STREUUNG = 3.0                    # ... und schwankte um hoechstens 3 % (Kuehlzyklen)
SAT_MIN, SAT_MAX = 50, 100

K_REQ = 'humidity_cal_request'
K_STATE = 'humidity_cal_state'
K_START = 'humidity_cal_start'
K_CUR = 'humidity_cal_current'
K_RES = 'humidity_cal_result'
K_TEMP = 'humidity_cal_temp'
K_OLD = 'humidity_cal_old_sat'
K_END = 'humidity_cal_end'
KEYS = (K_REQ, K_STATE, K_START, K_CUR, K_RES, K_TEMP, K_OLD, K_END)

BEREIT, LAEUFT, FERTIG, ABGEBROCHEN, ZEITLIMIT = 0, 1, 2, 3, 4


def humidity_thresholds(setpoint, hum_hyst, hum_offset, dehum_hyst, dehum_offset, saturation_point, modus):
    """liefert dict hum_on, hum_off, dehum_on, dehum_off (in % rel. Feuchte)"""
    sp = float(setpoint)
    h, ho = float(hum_hyst), float(hum_offset or 0)
    d, do = float(dehum_hyst), float(dehum_offset or 0)
    top = float(saturation_point) - 1.0

    hum_on = max(0.0, sp - h / 2.0 + ho)
    hum_off = min(sp + h / 2.0 + ho, top)
    band = max(MIN_BAND, h / 2.0)
    if hum_off - hum_on < band:
        hum_on = max(0.0, hum_off - band)

    dehum_on = min(sp + d / 2.0 + do, top)
    dehum_off = max(0.0, sp - d / 2.0 + do)
    band = max(MIN_BAND, d / 2.0)
    if dehum_on - dehum_off < band:
        dehum_off = max(0.0, dehum_on - band)

    if int(modus) == 4:
        gap = max(MIN_BAND, min(h, d) / 4.0)
        if hum_off > dehum_on - gap:
            hum_off = max(1.0, dehum_on - gap)
            if hum_off - hum_on < MIN_BAND:
                hum_on = max(0.0, hum_off - MIN_BAND)
        if dehum_off < hum_on + gap:
            dehum_off = min(dehum_on - 1.0, hum_on + gap)

    r = lambda x: round(x, 1)
    return {'hum_on': r(hum_on), 'hum_off': r(hum_off), 'dehum_on': r(dehum_on), 'dehum_off': r(dehum_off)}


# ---------------------------------------------------------------- Kalibrierung
_proben = []        # (zeit, feuchte, temperatur)


def _get(key, default=0.0):
    try:
        v = pi_ager_database.get_table_value(pi_ager_names.current_values_table, key)
        return float(v) if v is not None else default
    except Exception:
        return default


def _set(key, value):
    pi_ager_database.write_current_value(key, value)


def init():
    """beim Start von main.py: Schluessel anlegen, eine unterbrochene Messung als abgebrochen markieren"""
    global _proben
    for key in KEYS:
        if not pi_ager_database.key_exists_in_table(key, pi_ager_names.current_values_table):
            pi_ager_database.insert_key_value_row_in_table(pi_ager_names.current_values_table, key, 0)
    if int(_get(K_STATE)) == LAEUFT:
        _set(K_STATE, ABGEBROCHEN)
        _set(K_END, int(time.time()))
    _set(K_REQ, 0)
    _proben = []


def ende_regelung():
    """aufrufen, wenn die Regelung stoppt (Pi-Ager aus)"""
    if int(_get(K_STATE)) == LAEUFT:
        _abbruch('Pi-Ager gestoppt')


def _abbruch(grund):
    global _proben
    _set(K_STATE, ABGEBROCHEN)
    _set(K_END, int(time.time()))
    _proben = []
    cl_fact_logger.get_instance().info('Feuchte-Kalibrierung abgebrochen: ' + grund)


def _mittel(werte):
    return sum(werte) / len(werte) if werte else 0.0


def _schreibe_saettigung(sat):
    """saturation_point als Zahl speichern (update_value_in_table wuerde Text schreiben)"""
    sql = ('UPDATE ' + pi_ager_names.config_settings_table + ' SET "' + pi_ager_names.value_field + '" = ' + str(int(sat))
           + ', "' + pi_ager_names.last_change_field + '" = ' + str(pi_ager_database.get_current_time())
           + ' WHERE ' + pi_ager_names.key_field + " = '" + pi_ager_names.saturation_point_key + "'")
    with globals.lock:
        pi_ager_database.open_database()
        pi_ager_database.execute_query(sql)
        pi_ager_database.close_database()


def _fertig(status, ergebnis, temperatur):
    global _proben
    alt = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.saturation_point_key)
    sat = int(min(SAT_MAX, max(SAT_MIN, round(ergebnis))))
    _schreibe_saettigung(sat)
    _set(K_RES, round(ergebnis, 1))
    _set(K_TEMP, round(temperatur, 1))
    _set(K_OLD, alt if alt is not None else 0)
    _set(K_STATE, status)
    _set(K_END, int(time.time()))
    _proben = []
    cl_fact_logger.get_instance().info('Feuchte-Kalibrierung beendet: maximal %.1f %% bei %.1f °C, Saettigungspunkt %s -> %d %%'
                                       % (ergebnis, temperatur, alt, sat))


def aktiv(sensor_humidity, sensor_temperature):
    """
    in jedem Regelzyklus aufrufen. True = Messung laeuft, dann soll die Regelung
    Befeuchter ein, Entfeuchter/Abluft aus und die Befeuchtersperre ignorieren.
    """
    global _proben
    jetzt = time.time()
    wunsch = int(_get(K_REQ))
    status = int(_get(K_STATE))

    if wunsch != 0:
        _set(K_REQ, 0)
        if wunsch == 1 and status != LAEUFT:
            _proben = []
            _set(K_STATE, LAEUFT)
            _set(K_START, int(jetzt))
            _set(K_RES, 0)
            _set(K_END, 0)
            status = LAEUFT
            cl_fact_logger.get_instance().info('Feuchte-Kalibrierung gestartet')
        elif wunsch == -1 and status == LAEUFT:
            _abbruch('durch Benutzer')
            return False

    if status != LAEUFT:
        return False

    if sensor_humidity is None or sensor_temperature is None:
        return True
    _proben.append((jetzt, float(sensor_humidity), float(sensor_temperature)))
    _set(K_CUR, round(float(sensor_humidity), 1))

    dauer = jetzt - _get(K_START, jetzt)

    letzte = [p for p in _proben if p[0] >= jetzt - KAL_FENSTER]
    davor = [p for p in _proben if jetzt - 2 * KAL_FENSTER <= p[0] < jetzt - KAL_FENSTER]
    _proben = [p for p in _proben if p[0] >= jetzt - 2 * KAL_FENSTER - 60]

    if letzte and _mittel([p[1] for p in letzte]) >= 99.0:          # Sensor am Anschlag
        _fertig(FERTIG, 100.0, _mittel([p[2] for p in letzte]))
        return False

    if dauer >= KAL_MIN and letzte and davor:
        f_letzte = [p[1] for p in letzte]
        anstieg = _mittel(f_letzte) - _mittel([p[1] for p in davor])
        streuung = max(f_letzte) - min(f_letzte)
        if anstieg < KAL_ANSTIEG and streuung <= KAL_STREUUNG:
            _fertig(FERTIG, _mittel(f_letzte), _mittel([p[2] for p in letzte]))
            return False

    if dauer >= KAL_MAX:
        _fertig(ZEITLIMIT, _mittel([p[1] for p in letzte]) if letzte else float(sensor_humidity),
                _mittel([p[2] for p in letzte]) if letzte else float(sensor_temperature))
        return False
    return True
