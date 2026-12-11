# -*- coding: utf-8 -*-
"""
Relaistest: schaltet auf Wunsch aus der Weboberflaeche (Admin) ein einzelnes Relais
fuer kurze Zeit ein. Nur moeglich, solange der Pi-Ager gestoppt ist (status_piager = 0).

Ablauf ueber die Tabelle current_values:
  relay_test_request     Code des gewuenschten Relais (0 = kein Wunsch), schreibt die Weboberflaeche
  relay_test_active      Code des gerade eingeschalteten Relais (0 = keins), schreibt main.py
  relay_test_lock_until  Unix-Zeit, bis zu der der Kompressor gesperrt ist, schreibt main.py
"""
import time
import RPi.GPIO as gpio
import globals
import pi_ager_database
import pi_ager_names
import pi_ager_gpio_config
from main.pi_ager_cl_logger import cl_fact_logger

TEST_DAUER = 10                 # Sekunden, die ein Relais eingeschaltet bleibt
KOMPRESSOR_PAUSE = 300          # Sekunden Mindestpause des Kompressors

KEY_REQUEST = 'relay_test_request'
KEY_ACTIVE = 'relay_test_active'
KEY_LOCK = 'relay_test_lock_until'

RELAIS = {
    1: ('heater', pi_ager_gpio_config.gpio_heater),
    2: ('cooling compressor', pi_ager_gpio_config.gpio_cooling_compressor),
    3: ('humidifier', pi_ager_gpio_config.gpio_humidifier),
    4: ('dehumidifier', pi_ager_gpio_config.gpio_dehumidifier),
    5: ('circulating air', pi_ager_gpio_config.gpio_circulating_air),
    6: ('exhausting air', pi_ager_gpio_config.gpio_exhausting_air),
    7: ('light', pi_ager_gpio_config.gpio_light),
    8: ('uv light', pi_ager_gpio_config.gpio_uv),
}
KOMPRESSOR = 2
LICHT = 7
UV = 8

_kompressor_aus_seit = time.time()      # beim Start von main.py: vorsichtshalber volle Pause


def _sicherstellen():
    """legt die Schluessel in current_values an, falls sie fehlen"""
    for key in (KEY_REQUEST, KEY_ACTIVE, KEY_LOCK):
        if not pi_ager_database.key_exists_in_table(key, pi_ager_names.current_values_table):
            pi_ager_database.insert_key_value_row_in_table(pi_ager_names.current_values_table, key, 0)


def init():
    _sicherstellen()
    pi_ager_database.write_current_value(KEY_REQUEST, 0)
    pi_ager_database.write_current_value(KEY_ACTIVE, 0)
    melde_kompressor_aus()


def melde_kompressor_aus():
    """aufrufen, wenn die Regelung endet: ab jetzt laeuft die Kompressorpause"""
    global _kompressor_aus_seit
    _kompressor_aus_seit = time.time()
    pi_ager_database.write_current_value(KEY_LOCK, int(_kompressor_aus_seit + KOMPRESSOR_PAUSE))


def _schalte(code, pin, zustand):
    """Licht und UV werden vom Schalter-Thread alle 0,4 s gesetzt; dort den Sollwert aendern"""
    if code == LICHT:
        globals.requested_state_light = zustand
    elif code == UV:
        globals.requested_state_uv_light = zustand
    gpio.output(pin, zustand)


def _wunsch():
    try:
        return int(float(pi_ager_database.get_table_value(pi_ager_names.current_values_table, KEY_REQUEST) or 0))
    except Exception:
        return 0


def bearbeiten(status_pi_ager=None):
    """einmal pro Durchlauf der Warteschleife aufrufen"""
    code = _wunsch()
    if code == 0:
        return
    # Status frisch lesen, er kann sich seit dem letzten Durchlauf geaendert haben
    status_pi_ager = int(float(pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key) or 0))
    pi_ager_database.write_current_value(KEY_REQUEST, 0)
    if code == -1:                      # Abbruch ohne laufenden Test
        return
    log = cl_fact_logger.get_instance()
    if status_pi_ager != 0 or code not in RELAIS:
        log.warning('relay test refused: pi-ager running or unknown relay ' + str(code))
        return
    if code == KOMPRESSOR and time.time() < _kompressor_aus_seit + KOMPRESSOR_PAUSE:
        log.warning('relay test cooling compressor refused: minimum off time not elapsed')
        return
    name, pin = RELAIS[code]
    log.info('relay test: ' + name + ' on for ' + str(TEST_DAUER) + ' s')
    pi_ager_database.write_current_value(KEY_ACTIVE, code)
    # Licht/UV danach wieder auf den vorherigen Sollwert, alle anderen aus
    danach = pi_ager_names.relay_off
    if code == LICHT:
        danach = globals.requested_state_light
    elif code == UV:
        danach = globals.requested_state_uv_light
    try:
        _schalte(code, pin, pi_ager_names.relay_on)
        ende = time.time() + TEST_DAUER
        while time.time() < ende:
            time.sleep(0.5)
            neu = _wunsch()
            if neu == -1:               # Abbruch aus der Weboberflaeche
                pi_ager_database.write_current_value(KEY_REQUEST, 0)
                break
    finally:
        _schalte(code, pin, danach)
        pi_ager_database.write_current_value(KEY_ACTIVE, 0)
        if code == KOMPRESSOR:
            melde_kompressor_aus()
        log.info('relay test: ' + name + ' off')
