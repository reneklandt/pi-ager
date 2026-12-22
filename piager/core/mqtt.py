# -*- coding: utf-8 -*-
"""
MQTT wie im Original (pi_ager_cl_mqtt.py): alle 5 s verbinden, unter <hostname>/status/<schluessel>
veroeffentlichen und wieder trennen. Gleiche Schluessel und Werte wie das Original, damit
bestehende Auswertungen (Home Assistant, Node-RED) weiterlaufen.

Ist eine Webcam eingeschaltet, geht jedes neue Bild (webcam.jpg) nach <name>/webcam/bild.
Home-Assistant-Erkennung (MQTT Discovery, homeassistant/<art>/<name>_<schluessel>/config): alle vorhandenen Werte
und das Bild erscheinen dort von selbst als ein Geraet. Einstellung mqtt_erkennung: alles, bild oder aus.

Einziger Befehl in der Gegenrichtung: <name>/webcam/neu nimmt ein neues Webcam-Bild auf (Knopf in Home Assistant).
Weil der Pi-Ager nur alle 5 s kurz verbunden ist, hebt der Broker den Befehl solange auf (dauerhafte Sitzung, QoS 1).

Laeuft in einem eigenen Faden des Regeldienstes; ein nicht erreichbarer Broker stoert die Regelung nie.
"""
import json
import logging
import os
import re
import socket
import threading
import time

from . import pfade

log = logging.getLogger('piager.mqtt')
GERAET_SCHLUESSEL = (('heizung', 'status_heater'), ('kuehlen', 'status_cooling_compressor'),
                     ('befeuchter', 'status_humidifier'), ('abluft', 'status_exhaust_air'),
                     ('umluft', 'status_circulating_air'), ('uv', 'status_uv'), ('licht', 'status_light'),
                     ('entfeuchter', 'status_dehumidifier'))

# Home-Assistant-Erkennung: Schluessel -> (Art, Name, Zusatz)
_TEMP = {'device_class': 'temperature', 'unit_of_measurement': '°C', 'state_class': 'measurement'}
_FEUCHTE = {'device_class': 'humidity', 'unit_of_measurement': '%', 'state_class': 'measurement'}
_ABS = {'unit_of_measurement': 'g/m³', 'state_class': 'measurement', 'icon': 'mdi:water'}
_GEWICHT = {'device_class': 'weight', 'unit_of_measurement': 'g', 'state_class': 'measurement'}
_AN = {'payload_on': '1', 'payload_off': '0'}
_LAEUFT = dict(_AN, device_class='running')
ENTITAETEN = {
    'status_piager': ('binary_sensor', 'Regelung', _LAEUFT),
    'temperature_avg': ('sensor', 'Temperatur', _TEMP),
    'humidity_avg': ('sensor', 'Luftfeuchte', _FEUCHTE),
    'humidity_abs_avg': ('sensor', 'Absolute Feuchte', _ABS),
    'sensor_extern_temperature': ('sensor', 'Temperatur außen', _TEMP),
    'sensor_extern_humidity': ('sensor', 'Luftfeuchte außen', _FEUCHTE),
    'sensor_extern_humidity_abs': ('sensor', 'Absolute Feuchte außen', _ABS),
    'temperature_mean': ('sensor', 'Temperatur Mittel', _TEMP),
    'humidity_mean': ('sensor', 'Luftfeuchte Mittel', _FEUCHTE),
    'humidity_abs_mean': ('sensor', 'Absolute Feuchte Mittel', _ABS),
    **{f'temperature_meat{i}': ('sensor', f'Fleischfühler {i}', _TEMP) for i in range(1, 5)},
    'scale1': ('sensor', 'Waage 1', _GEWICHT), 'scale2': ('sensor', 'Waage 2', _GEWICHT),
    'status_heater': ('binary_sensor', 'Heizung', _LAEUFT),
    'status_cooling_compressor': ('binary_sensor', 'Kompressor', _LAEUFT),
    'status_humidifier': ('binary_sensor', 'Befeuchter', _LAEUFT),
    'status_dehumidifier': ('binary_sensor', 'Entfeuchter', _LAEUFT),
    'status_exhaust_air': ('binary_sensor', 'Abluft', _LAEUFT),
    'status_circulating_air': ('binary_sensor', 'Umluft', _LAEUFT),
    'status_uv': ('binary_sensor', 'UV', _LAEUFT),
    'status_light': ('binary_sensor', 'Licht', dict(_AN, device_class='light')),
    'power_monitor_state': ('binary_sensor', 'Netzspannung', {'device_class': 'power', 'payload_on': 'powergood',
                                                              'payload_off': 'powerfail'}),
    'UPS_battery_state': ('binary_sensor', 'USV-Akku', {'device_class': 'battery', 'payload_on': 'low',
                                                       'payload_off': 'ok'}),
    'compressor_duty': ('sensor', 'Kompressor Laufzeitanteil', {'unit_of_measurement': '%', 'state_class': 'measurement',
                                                               'icon': 'mdi:percent'}),
    'compressor_cycles': ('sensor', 'Kompressor Zyklen', {'state_class': 'measurement', 'icon': 'mdi:counter'}),
    'compressor_last_run': ('sensor', 'Kompressor letzter Lauf', {'device_class': 'duration',
                                                                  'unit_of_measurement': 'min'}),
    'event': ('sensor', 'Meldungen', {'icon': 'mdi:message-alert'}),
}


def erkennung(praefix, werte, einst):
    """{Thema: Inhalt} fuer Home Assistant; leerer Inhalt entfernt eine frueher angelegte Entitaet"""
    art_e = einst.get('erkennung') or 'aus'
    kennung = re.sub(r'[^A-Za-z0-9_-]', '_', praefix)
    geraet = {'identifiers': [f'piager_{kennung}'], 'name': 'Pi-Ager', 'manufacturer': 'Pi-Ager'}
    aus = {}
    for k, (art, name, zusatz) in ENTITAETEN.items():
        thema = f'homeassistant/{art}/{kennung}_{k}/config'
        if art_e != 'alles':
            aus[thema] = ''
        elif werte.get(k) is not None:                 # nur was es an diesem Pi-Ager gibt
            aus[thema] = json.dumps(dict(zusatz, name=name, unique_id=f'{kennung}_{k}', device=geraet,
                                         state_topic=f'{praefix}/status/{k}', expire_after=60), ensure_ascii=False)
    bild = einst.get('webcam') and art_e in ('alles', 'bild')
    aus[f'homeassistant/image/{kennung}_webcam/config'] = json.dumps(
        {'name': 'Webcam', 'unique_id': f'{kennung}_webcam', 'image_topic': f'{praefix}/webcam/bild',
         'content_type': 'image/jpeg', 'icon': 'mdi:webcam', 'device': geraet}, ensure_ascii=False) if bild else ''
    aus[f'homeassistant/button/{kennung}_webcam_neu/config'] = json.dumps(
        {'name': 'Neues Webcam-Bild', 'unique_id': f'{kennung}_webcam_neu', 'command_topic': f'{praefix}/webcam/neu',
         'payload_press': 'neu', 'qos': 1, 'icon': 'mdi:camera', 'device': geraet}, ensure_ascii=False) if bild else ''
    return aus


def webcam_anfordern():
    """Weboberflaeche (hat Zugriff auf die Kamera) bitten, ein neues Bild aufzunehmen"""
    pfad = pfade.datei(pfade.run(), 'webcam_neu')
    with open(pfad + '.tmp', 'w') as f:
        f.write(str(time.time()))
    os.replace(pfad + '.tmp', pfad)


def nachrichten(z):
    """Zustand der Neufassung -> {schluessel: wert} wie im Original"""
    m = z.get('messwerte') or {}
    mi = z.get('mittel_1h') or {}
    fl = z.get('zubehoer', {}).get('fleisch') or {}
    wa = z.get('zubehoer', {}).get('waagen') or {}
    ein = z.get('eingaenge') or {}
    r = z.get('relais') or {}
    aus = {
        'status_piager': 1 if z.get('laeuft') else 0,
        'temperature_avg': m.get('t'), 'humidity_avg': m.get('rh'), 'humidity_abs_avg': z.get('abs_innen'),
        'sensor_extern_temperature': m.get('t_aussen'), 'sensor_extern_humidity': m.get('rh_aussen'),
        'sensor_extern_humidity_abs': z.get('abs_aussen'),
    }
    for i in range(1, 5):
        aus[f'temperature_meat{i}'] = fl.get(f'fleisch{i}')
    for g, k in GERAET_SCHLUESSEL:
        aus[k] = 1 if r.get(g) else 0
    for nr in (1, 2):
        w = wa.get(str(nr)) or wa.get(nr) or {}
        if w.get('aktiv'):
            aus[f'scale{nr}'] = w.get('wert')
    aus['pi_switch_state'] = 'on' if ein.get('schalter_zu', True) else 'off'
    aus['power_monitor_state'] = 'powergood' if ein.get('netz_ok', True) else 'powerfail'
    aus['UPS_battery_state'] = 'ok' if ein.get('akku_ok', True) else 'low'
    aus['event'] = ', '.join(z.get('aktive_meldungen') or []) or 'none'
    # neu (18.12.2026): Durchschnitt wie in der Uebersicht und Kompressor-Statistik der letzten 24 h
    if mi.get('t') is not None:
        aus['temperature_mean'] = mi.get('t')
        aus['humidity_mean'] = mi.get('rh')
        aus['humidity_abs_mean'] = mi.get('abs')
        aus['mean_hours'] = mi.get('stunden')
    k = z.get('kompressor') or {}
    if k:
        aus['compressor_duty'] = k.get('anteil')
        aus['compressor_cycles'] = k.get('zyklen')
        aus['compressor_last_run'] = k.get('letzter_lauf')
    return aus


class Mqtt:
    def __init__(self, intervall=5.0):
        self.intervall = intervall
        self.einst = {}
        self.zustand = None
        self.status = {'verbunden': None, 'fehler': None, 'zeit': None}
        self._erkannt = (None, {})                 # ((Broker, Name), {Thema: gesendete Erkennung})
        self._webcam_gesendet = None               # (Broker, Name, Bildzeit) des zuletzt gesendeten Bilds
        self._stop = threading.Event()
        self._faden = None
        self._lock = threading.Lock()

    def einstellen(self, e, uhr):
        self.einst, self.uhr = dict(e), uhr
        if e.get('aktiv') and e.get('broker') and self._faden is None:
            self._stop.clear()
            self._faden = threading.Thread(target=self._laufen, name='mqtt', daemon=True)
            self._faden.start()
        elif not (e.get('aktiv') and e.get('broker')) and self._faden is not None:
            self._stop.set()
            self._faden = None

    def zustand_setzen(self, z):
        with self._lock:
            self.zustand = z

    def beenden(self):
        self._stop.set()

    def senden(self, werte, client_fabrik=None):
        e = self.einst
        praefix = (e.get('praefix') or socket.gethostname()).strip('/')
        befehle = bool(e.get('webcam')) and e.get('erkennung') in ('alles', 'bild')
        if client_fabrik is None:
            import paho.mqtt.client as paho
            sitzung = {'client_id': 'piager-' + re.sub(r'[^A-Za-z0-9_-]', '_', praefix), 'clean_session': False} if befehle else {}
            try:
                client = paho.Client(paho.CallbackAPIVersion.VERSION2, **sitzung)
            except AttributeError:                  # paho < 2
                client = paho.Client(**sitzung)
        else:
            client = client_fabrik()
        if e.get('benutzer'):
            client.username_pw_set(e['benutzer'], e.get('passwort') or None)
        if befehle:
            client.on_message = lambda _c, _d, n: self._empfangen(f'{praefix}/webcam/neu', n)
        client.connect(e['broker'], int(e.get('port') or 1883), keepalive=30)
        for k, v in werte.items():
            if v is None:                    # wie im Original: fehlende Werte nicht senden
                continue
            client.publish(f'{praefix}/status/{k}', str(v), qos=0, retain=False)
        client.loop(timeout=1.0)
        try:
            if befehle:
                client.subscribe(f'{praefix}/webcam/neu', qos=1)
                for _ in range(4):                  # aufgehobene Befehle abholen
                    client.loop(timeout=0.2)
            self._erkennung_senden(client, praefix, werte)
            self._webcam_senden(client, praefix)
        finally:
            client.disconnect()

    @staticmethod
    def _empfangen(thema, nachricht):
        if nachricht.topic != thema or nachricht.retain:     # gespeicherte Nachrichten wuerden dauernd ausloesen
            return
        try:
            webcam_anfordern()
            log.info('MQTT: neues Webcam-Bild angefordert')
        except OSError as e:
            log.warning('MQTT: Webcam-Bild nicht angefordert: %s', e)

    @staticmethod
    def _abwarten(client, offen, was):
        ende = time.monotonic() + 20
        while not all(i.is_published() for i in offen):
            if time.monotonic() > ende:
                raise TimeoutError(f'{was} nicht bestätigt')
            client.loop(timeout=0.5)

    def _erkennung_senden(self, client, praefix, werte):
        """Home-Assistant-Erkennung (retain): Einträge nur bei Änderung senden, nicht gewünschte entfernen"""
        if not self.einst.get('erkennung'):            # nicht eingerichtet: nichts anlegen, nichts entfernen
            return
        ziel = (self.einst.get('broker'), praefix)
        if self._erkannt[0] != ziel:
            self._erkannt = (ziel, {})
        neu = {t: d for t, d in erkennung(praefix, werte, self.einst).items() if self._erkannt[1].get(t) != d}
        if not neu:
            return
        self._abwarten(client, [client.publish(t, d, qos=1, retain=True) for t, d in neu.items()], 'Erkennung')
        self._erkannt[1].update(neu)

    def _webcam_senden(self, client, praefix):
        """Neues Webcam-Bild (retain) senden, jedes Bild nur einmal"""
        if not self.einst.get('webcam'):
            return
        datei = os.path.join(pfade.var(), 'webcam.jpg')
        try:
            stand = (self.einst.get('broker'), praefix, os.path.getmtime(datei))
            if stand == self._webcam_gesendet:
                return
            with open(datei, 'rb') as f:
                daten = f.read()
        except OSError:                                # noch kein Bild aufgenommen
            return
        self._abwarten(client, [client.publish(f'{praefix}/webcam/bild', daten, qos=1, retain=True)], 'Webcam-Bild')
        self._webcam_gesendet = stand

    def _laufen(self):
        while not self._stop.is_set():
            with self._lock:
                z = self.zustand
            if z:
                try:
                    self.senden(nachrichten(z))
                    self.status = {'verbunden': True, 'fehler': None, 'zeit': self.uhr()}
                except Exception as e:
                    if self.status.get('fehler') != str(e):
                        log.warning('MQTT: %s', e)
                    self.status = {'verbunden': False, 'fehler': f'{type(e).__name__}: {e}'[:200], 'zeit': self.uhr()}
            self._stop.wait(self.intervall)
