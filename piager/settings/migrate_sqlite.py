# -*- coding: utf-8 -*-
"""
Einmalige Uebernahme der Einstellungen und Reifetabellen aus der alten Datenbank
(/var/www/config/pi-ager.sqlite3, Pi-Ager 4.x) in /etc/pi-ager/.

  python3 -m piager.settings.migrate_sqlite [pfad.sqlite3] [--trocken]

Liest die Datenbank nur (read-only). Bestehende Dateien in /etc/pi-ager werden nicht
ueberschrieben, ausser mit --ueberschreiben.
"""
import os
import sqlite3
import sys

from . import schema, store

ALTE_DB = '/var/www/config/pi-ager.sqlite3'
ZEIT_MODUS = {0: 'aus', 1: 'zyklus', 2: 'uhrzeit'}
ENTFEUCHTEN = {1: 'abluft', 2: 'abluft_entfeuchter', 3: 'entfeuchter'}


def _config(db):
    werte = {}
    for key, value in db.execute('SELECT key, value FROM config c WHERE id = (SELECT MAX(id) FROM config i WHERE i.key = c.key)'):
        werte[key] = value
    return werte


def einstellungen_aus(db):
    alt = _config(db)
    neu = {}
    meldungen = []
    for g, f in schema.alle_felder():
        if f.legacy and f.legacy.startswith('@'):
            continue                      # aus eigenen Tabellen, siehe unten
        if f.legacy and alt.get(f.legacy) is not None:
            wert = alt[f.legacy]
            if f.typ in ('int', 'float'):
                wert = float(wert) * f.legacy_faktor
                if f.min is not None and wert < f.min:
                    meldungen.append(f'{g.name}.{f.name}: {wert:g} unter Minimum, auf {f.min:g} gesetzt')
                    wert = f.min
                if f.max is not None and wert > f.max:
                    meldungen.append(f'{g.name}.{f.name}: {wert:g} über Maximum, auf {f.max:g} gesetzt')
                    wert = f.max
            elif f.typ == 'choice':
                wert = int(float(wert))
            elif f.typ == 'bool':
                wert = bool(int(float(wert)))
            if f.typ == 'int':
                wert = int(round(wert))
            neu.setdefault(g.name, {})[f.name] = wert
    z = lambda k, d=0: int(float(alt.get(k) if alt.get(k) is not None else d))
    neu.setdefault('feuchte', {})['entfeuchten_mit'] = ENTFEUCHTEN.get(z('dehumidifier_modus', 2), 'abluft_entfeuchter')
    neu.setdefault('licht', {}).update({
        'licht_modus': ZEIT_MODUS.get(z('light_modus'), 'aus'),
        'uv_modus': ZEIT_MODUS.get(z('uv_modus'), 'aus'),
        'licht_start': f"{z('switch_on_light_hour', 12):02d}:{z('switch_on_light_minute', 30):02d}",
        'uv_start': f"{z('switch_on_uv_hour', 11):02d}:{z('switch_on_uv_minute', 30):02d}",
    })
    # Original: language 1 = Deutsch, sonst Englisch
    neu.setdefault('system', {})['sprache'] = 'de' if z('language', 1) == 1 else 'en'
    from ..core.sensoren import ALT_NUMMERN
    neu['sensoren'] = {'innen': ALT_NUMMERN.get(z('sensortype', 5), 'sht3x'),
                       'aussen': ALT_NUMMERN.get(z('secondsensortype', 0), 'aus')}
    sensortypen = {'innen': z('sensortype', 5), 'aussen': z('secondsensortype', 0)}
    _tabellen_uebernehmen(db, neu, sensortypen, meldungen)
    _benachrichtigung_uebernehmen(db, neu, meldungen)
    _zubehoer_uebernehmen(db, neu, meldungen)
    # Das Original startet die Displaysteuerung immer; ohne Display laufen die Befehle ins Leere
    neu.setdefault('anbindung', {})['display_aktiv'] = True
    # Ein Schrank aus dem Original ist meist bestueckt: nicht von selbst mehrere Stunden Temperaturen anfahren
    neu.setdefault('kalibrierung', {})['beim_ersten_start'] = False
    meldungen.append('Schrank-Kalibrierung startet nicht von selbst. Bei leerem Schrank unter System → '
                     'Schrank kalibrieren starten.')
    return neu, meldungen


# Spaltennamen der Tabelle humidity_offset je alter Sensornummer
OFFSET_SPALTE = {1: 'DHT11', 2: 'DHT22', 3: 'SHT75', 4: 'SHT85', 5: 'SHT3x', 6: 'SHT3x-mod', 7: 'AHT1x',
                 8: 'AHT1x-mod', 9: 'AHT2x', 10: 'AHT30', 11: 'SHT4x-A', 12: 'SHT4x-B', 13: 'SHT4x-C',
                 14: 'MiThermometer'}


def _zeilen(db, tabelle):
    try:
        cur = db.execute(f'SELECT * FROM "{tabelle}" ORDER BY id')
    except sqlite3.Error:
        return []
    spalten = [d[0] for d in cur.description]
    return [dict(zip(spalten, z)) for z in cur.fetchall()]


def _tabellen_uebernehmen(db, neu, sensortypen, meldungen):
    """Abtauen, Kennlinien und Feuchtekorrektur stehen im Original in eigenen Tabellen"""
    d = _zeilen(db, 'config_defrost')
    if d:
        d = d[0]
        # Abtauen nach Zeit wird wie im Original uebernommen; die Erkennung nachlassender Kuehlleistung
        # (Neufassung) taut zusaetzlich bei Bedarf ab.
        if d.get('active'):
            meldungen.append(f"Abtauen nach Zeit wie im Original an (alle {int(d.get('cycle_hours') or 6)} h). "
                             'Zusätzlich taut die Neufassung bei nachlassender Kühlleistung ab.')
        neu['abtauen'] = {'zyklus': bool(d.get('active')), 'zyklus_stunden': int(d.get('cycle_hours') or 6),
                          'temperatur': float(d.get('temperature') or 4), 'grenze': float(d.get('temp_limit') or 8),
                          'umluft': bool(d.get('circulate_air', 1))}
    atc = _zeilen(db, 'atc_device_name')                 # Name des MiThermometers (ATC_xxxxxx)
    if atc and (atc[0].get('name') or '').strip():
        neu.setdefault('sensoren', {})['mithermometer'] = atc[0]['name'].strip()
    def kennlinie(tabelle, abb):
        zeilen = []
        for r in _zeilen(db, tabelle):
            try:
                zeilen.append({neu_n: float(r[alt_n]) for neu_n, alt_n in abb})
            except (KeyError, TypeError, ValueError):
                pass
        return zeilen if len(zeilen) >= 2 else None
    k = kennlinie('temperature_control_params', (('soll', 'setpoint_temp'), ('kuehlen', 'cooler_offset'),
                                                  ('heizen', 'heater_offset')))
    if k:
        neu.setdefault('temperatur', {})['kennlinie'] = k
    k = kennlinie('humidifier_params', (('soll', 'setpoint_temp'), ('verzoegerung', 'delay_humidifier'),
                                         ('versatz', 'offset_humidifier')))
    if k:
        neu.setdefault('feuchte', {})['kennlinie_befeuchter'] = k
    k = kennlinie('dehumidifier_params', (('soll', 'setpoint_temp'), ('verzoegerung', 'delay_dehumidifier'),
                                           ('versatz', 'offset_dehumidifier')))
    if k:
        neu.setdefault('feuchte', {})['kennlinie_entfeuchter'] = k
    off = _zeilen(db, 'humidity_offset')
    if off:
        for wo, nr in sensortypen.items():
            spalte = OFFSET_SPALTE.get(nr)
            if spalte and off[0].get(spalte) is not None:
                neu.setdefault('sensoren', {})[f'feuchte_versatz_{wo}'] = float(off[0][spalte])
    meldungen.append('Kennlinien, Abtauen und Feuchtekorrektur aus den Tabellen des Originals übernommen')



def _schluessel(db, tabelle):
    return {z.get('key'): z.get('value') for z in _zeilen(db, tabelle) if z.get('key')}


def _zubehoer_uebernehmen(db, neu, meldungen):
    """Stromueberwachung, Waagen, MQTT und NFS-Sicherung stehen im Original in eigenen Tabellen"""
    c = _zeilen(db, 'config_current_check')
    if c:
        c = c[0]
        fu = neu.setdefault('fuehler', {})
        fu['strom_pruefen'] = bool(c.get('current_check_active', 1))
        if c.get('current_threshold') is not None:
            fu['strom_schwelle'] = min(10.0, max(0.1, float(c['current_threshold'])))
        if c.get('repeat_event_cycle') is not None:
            fu['strom_wiederholen'] = int(min(1440, max(0, float(c['repeat_event_cycle']))))
    werte = _schluessel(db, 'current_values')
    for nr in (1, 2):
        w = _schluessel(db, f'scale{nr}_settings')
        if not w:
            continue
        wa = neu.setdefault('waagen', {})
        if w.get('referenceunit') not in (None, 0):
            wa[f'waage{nr}_referenz'] = float(w['referenceunit'])
        if w.get('offset') is not None:
            wa[f'waage{nr}_nullpunkt'] = float(w['offset'])
        if w.get('samples'):
            wa[f'waage{nr}_messungen'] = int(min(100, max(3, float(w['samples']))))
        if w.get('gain') in (32, 64, 128, 32.0, 64.0, 128.0):
            wa[f'waage{nr}_gain'] = int(w['gain'])
        wa[f'waage{nr}_aktiv'] = bool(werte.get(f'status_scale{nr}'))
    m = _zeilen(db, 'config_mqtt')
    if m:
        m = m[0]
        neu['anbindung'] = dict(neu.get('anbindung', {}), mqtt_aktiv=bool(m.get('mqtt_active')),
                                mqtt_broker=(m.get('broker_address') or '').strip(),
                                mqtt_port=int(m.get('port') or 1883), mqtt_benutzer=(m.get('username') or '').strip(),
                                mqtt_passwort=m.get('password') or '')
    n = _zeilen(db, 'config_nfs_backup')
    if n:
        n = n[0]
        neu['sicherung'] = dict(neu.get('sicherung', {}), nfs_aktiv=bool(n.get('active')) and bool(n.get('nfsvol')),
                                nfs_freigabe=(n.get('nfsvol') or '').strip(),
                                nfs_optionen=(n.get('nfsopt') or 'soft,nosuid,nodev').strip(),
                                nfs_anzahl=int(min(30, max(1, float(n.get('number_of_backups') or 3)))),
                                nfs_name=(n.get('backup_name') or 'PiAgerBackup').strip())
    meldungen.append('Fleischfühler, Stromüberwachung, Waagen, MQTT und NFS-Sicherung übernommen')


# Original-Ereignis bzw. -Exception -> Ereignis der Neufassung
EREIGNIS_ALT = {'Pi-Ager_started': 'start', 'Pi-Ager_offline': 'ende', 'Int_Temp_Low_Limit': 'temp_min',
                'Int_Temp_High_Limit': 'temp_max', 'ups_bat_low': 'akku', 'ups_bat_ok': 'akku',
                'powerfail': 'netz', 'powergood': 'netz', 'switch_on': 'schalter', 'switch_off': 'schalter',
                'Mi_Sensor_failed': 'sensor_aussen', 'Mi_Sensor_ok': 'sensor_aussen', 'Defrost_started': 'abtauen',
                'Defrost_stopped': 'abtauen', 'humidifier_failure': 'befeuchter',
                'cooler_turned_on_failure': 'kuehler_an', 'cooler_turned_off_failure': 'kuehler_aus',
                'GPIO_status_changed': 'schaltzustand',
                'unknown': 'fehler', 'OperationalError': 'speicher', 'OSError': 'speicher',
                'FileNotFoundError': 'speicher', 'cx_measurement_error': 'sensor',
                'cx_i2c_sht_temperature_crc_error': 'sensor', 'cx_i2c_sht_humidity_crc_error': 'sensor',
                'cx_i2c_bus_error': 'sensor', 'cx_sensor_not_defined': 'sensor', 'cx_i2c_aht_crc_error': 'sensor'}
SCHLUESSEL_DATEI = '/home/pi/system_key.bin'      # Original: Fernet-Schluessel fuer das Mailpasswort


def _entschluesseln(geheim, meldungen):
    if not geheim.startswith('gAAAA'):       # Fernet-Token beginnen immer so; sonst steht es im Klartext da
        return geheim
    try:
        from cryptography.fernet import Fernet
        with open(SCHLUESSEL_DATEI, 'rb') as f:
            schluessel = f.read().strip()
        return Fernet(schluessel).decrypt(geheim.encode()).decode()
    except Exception:          # Bibliothek, Datei oder Schluessel fehlen
        meldungen.append('E-Mail-Passwort ließ sich nicht übernehmen (verschlüsselt im Original). Bitte unter '
                         'Einstellungen → Benachrichtigungen neu eingeben.')
        return ''


def _benachrichtigung_uebernehmen(db, neu, meldungen):
    """config_messenger_event/-exception, Mailserver, Empfaenger, Telegram, Pushover"""
    from ..core.benachrichtigung import standard_ereignisse
    b = {}
    ereignisse = standard_ereignisse()
    genutzt = False
    for tabelle, spalte in (('config_messenger_event', 'event'), ('config_messenger_exception', 'exception')):
        for z in _zeilen(db, tabelle):
            art = EREIGNIS_ALT.get(z.get(spalte))
            if not art or not z.get('active'):
                continue
            for alt, k in (('e-mail', 'email'), ('pushover', 'pushover'), ('telegram', 'telegram')):
                if z.get(alt) == 1:
                    ereignisse[art][k] = genutzt = True
            alarm = (z.get('alarm') or '').strip()
            if alarm in ('short', 'long') and ereignisse[art]['summer'] != 'dauernd':
                ereignisse[art]['summer'] = {'short': 'kurz', 'long': 'lang'}[alarm]
    b['ereignisse'] = ereignisse
    srv = _zeilen(db, 'config_email_server')
    if srv and srv[0].get('server'):
        s = srv[0]
        b.update(email_server=str(s['server']), email_port=int(s.get('port') or 587),
                 email_benutzer=str(s.get('user') or ''))
        if s.get('password'):
            b['email_passwort'] = _entschluesseln(str(s['password']), meldungen)
    empf = [str(z['to_mail']) for z in _zeilen(db, 'config_email_recipient') if z.get('to_mail') and z.get('active')]
    if empf:
        b['email_empfaenger'] = ', '.join(empf)
    tg = [z for z in _zeilen(db, 'config_telegram') if z.get('bot_token')]
    if tg:
        b.update(telegram_token=str(tg[0]['bot_token']), telegram_chat=str(tg[0].get('bot_chatID') or ''))
    po = [z for z in _zeilen(db, 'config_pushover') if z.get('user_key')]
    if po:
        b.update(pushover_benutzer=str(po[0]['user_key']), pushover_token=str(po[0].get('api_token') or ''))
    neu['benachrichtigung'] = b
    if genutzt or srv or tg or po:
        meldungen.append('Benachrichtigungen (E-Mail/Pushover/Telegram) aus dem Original übernommen. Bitte unter '
                         'Einstellungen → Benachrichtigungen je Kanal eine Testnachricht senden.')


def reifetabellen_aus(db):
    tabellen = {}
    namen = [r[0] for r in db.execute('SELECT name FROM agingtables ORDER BY id')]
    for name in namen:
        sicher = ''.join(c for c in name if c.isalnum() or c in ' _.()-')[:40] or 'Tabelle'
        try:
            zeilen = db.execute(f'SELECT * FROM "agingtable_{name}" ORDER BY id').fetchall()
            spalten = [d[0] for d in db.execute(f'SELECT * FROM "agingtable_{name}" LIMIT 0').description]
        except sqlite3.Error:
            continue
        schritte, beschreibung = [], ''
        for zeile in zeilen:
            r = dict(zip(spalten, zeile))
            s = {}
            if r.get('modus') is not None: s['modus'] = int(r['modus'])
            if r.get('setpoint_temperature') is not None: s['soll_temperatur'] = float(r['setpoint_temperature'])
            if r.get('setpoint_humidity') is not None: s['soll_feuchte'] = float(r['setpoint_humidity'])
            for alt, neu_name in (('circulation_air_duration', 'umluft_ein'), ('circulation_air_period', 'umluft_aus'),
                                  ('exhaust_air_duration', 'abluft_ein'), ('exhaust_air_period', 'abluft_aus')):
                if r.get(alt) is not None:
                    s[neu_name] = min(1440, round(float(r[alt]) / 60))
            s['stunden'] = max(1, int(r.get('hours') or 1))
            if r.get('comment'):
                if not beschreibung and len(schritte) == 0:
                    beschreibung = str(r['comment'])
                s['notiz'] = str(r['comment'])
            schritte.append(s)
        if schritte:
            tabellen[sicher] = {'schritte': schritte, 'beschreibung': beschreibung}
    return tabellen


def main(argv):
    pfad = next((a for a in argv if not a.startswith('--')), ALTE_DB)
    trocken = '--trocken' in argv
    ueberschreiben = '--ueberschreiben' in argv
    db = sqlite3.connect(f'file:{pfad}?mode=ro', uri=True)
    einstellungen, meldungen = einstellungen_aus(db)
    tabellen = reifetabellen_aus(db)
    for m in meldungen:
        print('Hinweis:', m)
    print(f'{sum(len(v) for v in einstellungen.values())} Einstellungen, {len(tabellen)} Reifetabellen gelesen')
    if trocken:
        return 0
    if os.path.exists(store.pfad_einstellungen()) and not ueberschreiben:
        print('settings.json existiert bereits - nicht überschrieben (--ueberschreiben)')
    else:
        store.speichern(einstellungen)
        print('geschrieben:', store.pfad_einstellungen())
    vorhanden = set(store.tabellen())
    for name, t in tabellen.items():
        if name in vorhanden and not ueberschreiben:
            print('Reifetabelle existiert bereits:', name)
            continue
        try:
            store.tabelle_speichern(name, t)
            print('Reifetabelle:', name, len(t['schritte']), 'Schritte')
        except store.Fehler as e:
            print('Reifetabelle übersprungen:', name, e)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
