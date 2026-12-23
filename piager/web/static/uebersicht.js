// Live-Anzeige für Übersicht und Einstellungen → Betrieb (alle 3 s)
'use strict';
const MODI = {0: T('Kühlen'), 1: T('Kühlen mit Befeuchten'), 2: T('Heizen mit Befeuchten'), 3: T('Automatik mit Befeuchten'),
              4: T('Automatik mit Be- und Entfeuchten')};
const NAMEN = {kuehler_an: 'Kühlung läuft nicht', kuehler_aus: 'Kompressor läuft', schaltzustand: 'Schaltzustand', sensor: 'Sensor', netz: 'Netzausfall', akku: 'USV-Akku', tuer: 'Tür offen', temp_max: 'Temperatur hoch',
               temp_min: 'Temperatur tief', befeuchter: 'Befeuchter', zu_feucht: 'Feuchte hoch', abtauen: 'Abtauen',
               tabelle_abweichung: 'Abweichung Reifetabelle', reifetabelle_ende: 'Reifetabelle fertig',
               wartung: 'Wartung', speicher: 'Speicher voll?', notbetrieb: 'Notbetrieb', sensor_aussen: 'Außensensor', mi_akku: 'Batterie Außensensor', fehler: 'Fehler',
               kalibrierung: 'Kalibrierung', feuchte_pendelt: 'Feuchte pendelt'};
for (const k in NAMEN) NAMEN[k] = T(NAMEN[k]);
const WARN = new Set(['abtauen', 'tuer', 'reifetabelle_ende', 'netz', 'wartung']);
const zahl = (x, n = 1) => (x === null || x === undefined) ? '–' : Number(x).toFixed(n).replace('.', DEZ);
const setze = (k, v) => document.querySelectorAll(`[data-z="${k}"]`).forEach(e => e.textContent = v);

function band(name, wert, unten, oben, ziel_u, ziel_o) {
  document.querySelectorAll(`[data-band="${name}"]`).forEach(b => {
    if (wert === null || wert === undefined || ziel_u === null || ziel_u === undefined) { b.hidden = true; return; }
    b.hidden = false;
    const p = x => Math.max(0, Math.min(100, (x - unten) / (oben - unten) * 100));
    const z = b.querySelector('.ziel');
    z.style.left = p(ziel_u) + '%'; z.style.width = (p(ziel_o) - p(ziel_u)) + '%';
    b.querySelector('.marke-ist').style.left = 'calc(' + p(wert) + '% - 2px)';
  });
}

// Regeltabelle wie im Original: Ist / Soll / Ein / Aus / Hysterese je Gerät
const AKTIV = {0: ['kuehlen'], 1: ['kuehlen', 'befeuchten'], 2: ['heizen', 'befeuchten'],
               3: ['kuehlen', 'heizen', 'befeuchten'], 4: ['kuehlen', 'heizen', 'befeuchten', 'entfeuchten']};
function regeltabelle(z, m, s, fs, fi) {
  const rows = document.querySelectorAll('tr[data-regel]'); if (!rows.length) return;
  const aktiv = new Set(AKTIV[z.modus] || []);
  if (fi.entfeuchtung_vorhanden === false) aktiv.delete('entfeuchten');
  const abtauen = z.abtauen && z.abtauen.phase && z.abtauen.phase !== 'aus';
  // Kalibrierung (Wunsch 22.12.2026): ruhende Sollwerte als – zeigen. Schrank-Kalibrierung: beide,
  // und Messung der maximalen Feuchte (Kompressor und Heizung ruhen dabei bis ±2 °C)
  const sollT = kalLaeuft(z) || feuchteMessung(z) ? null : m.soll_t, sollRh = kalLaeuft(z) || feuchteMessung(z) ? null : m.soll_rh;
  const werte = {
    kuehlen: {ist: m.t, soll: sollT, ein: s.kuehlen_ein, aus: s.kuehlen_aus, e: '°C', n: 2},
    heizen: {ist: m.t, soll: sollT, ein: s.heizen_ein, aus: s.heizen_aus, e: '°C', n: 2},
    befeuchten: {ist: m.rh, soll: sollRh, ein: fs.bef_ein, aus: fs.bef_aus, e: '%', n: 1},
    entfeuchten: {ist: m.rh, soll: sollRh, ein: fs.ent_ein, aus: fs.ent_aus, e: '%', n: 1}};
  rows.forEach(tr => {
    const k = tr.dataset.regel, w = werte[k], f = n => tr.querySelector(`[data-feld="${n}"]`);
    tr.hidden = !aktiv.has(k);
    const an = tr.dataset.geraete.split(' ').some(g => (z.relais || {})[g]);
    f('punkt').className = 'status-punkt ' + (an ? 'an' : 'aus');
    let status = T(an ? 'ein' : 'aus');
    if (abtauen && k === 'kuehlen') status = T('gesperrt (Abtauen)');
    if (abtauen && k === 'heizen' && an) status = T('ein (Abtauen)');
    if (k === 'entfeuchten' && fi.abluft_taupunkt_gesperrt) status += T(' · Abluft gesperrt (Taupunkt)');
    f('status').textContent = status;
    // Zahl und Einheit getrennt: auf dem Handy entfällt die Einheit in den Zellen (steht in der Überschrift)
    const mit = (feld, v, n) => {
      const el = f(feld); el.textContent = v == null ? '–' : zahl(v, n);
      if (v != null) { const e = document.createElement('span'); e.className = 'einheit'; e.textContent = ' ' + w.e; el.append(e); }
    };
    mit('ist', w.ist, 1); mit('soll', w.soll, w.e === '%' ? 0 : 1);
    mit('ein', w.ein, w.n); mit('aus', w.aus, w.n);
    mit('hyst', (w.ein == null || w.aus == null) ? null : Math.abs(w.ein - w.aus), w.n);
    const ri = (z.temperatur || {}).richtung;
    f('gelernt').textContent = gelerntText(k, z, w);
    f('zusatz').textContent = kalLaeuft(z) ? '' : (k === 'kuehlen' && ri === 'kuehlen') || (k === 'heizen' && ri === 'heizen') ? T('Hauptrichtung') : '';
  });
  const kal = kalLaeuft(z) ? z.schrankkalibrierung : null;
  const fm = !kal && feuchteMessung(z);
  setze('modus-kurz', kal ? '· ' + T('Kalibrierung läuft') : fm ? '· ' + T('Kalibrierung läuft (maximale Feuchte)')
    : (MODI[z.modus] ? '· ' + MODI[z.modus] : ''));
  const ri = (z.temperatur || {}).richtung;
  if (fm) {
    setze('richtung-text', T('Messung der maximalen Feuchte läuft: Der Befeuchter läuft durchgehend, bis die Feuchte nicht mehr steigt (30 bis 180 min). Sollwerte ruhen solange; Kompressor und Heizung greifen nur ein, wenn die Temperatur mehr als 2 °C vom Soll abweicht.'));
    return;
  }
  if (kal) {
    setze('richtung-text', T('Kalibrierung läuft: {phase} {ziel} °C (Stufe {stufe} von {stufen}). ', {phase: kal.phase_name, ziel: zahl(kal.ziel, 0), stufe: Math.min(kal.stufe, kal.stufen), stufen: kal.stufen}) +
      T('Sollwerte, Reifetabelle, Abtauen und Lernen ruhen solange. Fortschritt und Ergebnis unter System → Schrank kalibrieren.'));
    return;
  }
  setze('richtung-text', ri ? T(ri === 'kuehlen' ? 'Hauptrichtung Kühlen' : 'Hauptrichtung Heizen') + ': ' + T(m.t_aussen != null ? 'aus der Außentemperatur' : 'aus dem Temperaturverlauf in den Pausen') + '. ' + T('Die Gegenrichtung greift erst an der sekundären Hysterese ein.') : '');
}

// Durchschnitt außerhalb des Regelbereichs -> großer Wert blinkt langsam (Wunsch 18.12.2026).
// Die Regel (nur geregelte Größen, nicht bei Abtauen, offener Tür, Kalibrierung) steht in core/anzeige.py
// und gilt genauso für das Display.
function abweichung(z) {
  const ab = (z.alter <= 30 && z.abweichung) || {};
  const titel = T('Durchschnitt außerhalb des Regelbereichs');
  for (const [sel, an] of [['.sensorreihe.innen .messwert.t', !!ab.t], ['.sensorreihe.innen .messwert.rh', !!ab.rh]])
    document.querySelectorAll(sel).forEach(e => { e.classList.toggle('abweichung', an); e.title = an ? titel : ''; });
}

// Gelerntes der aktuellen Stufe (Außentemperatur bzw. Solltemperatur), nur wenn schon etwas gelernt ist
function gelerntText(k, z, w) {
  const vz = (x, n) => (x > 0 ? '+' : x < 0 ? '−' : '±') + zahl(Math.abs(x), n);
  if (k === 'kuehlen' || k === 'heizen') {
    const st = (z.temperatur || {}).stufe, g = (((z.gelernt || {}).temperatur || {})[st]) || {};
    const e = g[k + '_ein'] || 0, a = g[k + '_aus'] || 0;
    return (e || a) ? T('gelernt: Ein {e} · Aus {a} K', {e: vz(e, 2), a: vz(a, 2)}) : '';
  }
  const g = (z.feuchte || {}).gelernt || {}, x = g[k === 'befeuchten' ? 'bef_aus' : 'ent_aus'] || 0;
  return x ? T('gelernt: Aus {a} %', {a: vz(x, 1)}) : '';
}

function dauer(min) {
  if (min == null) return '–';
  return min < 60 ? min + ' min' : Math.floor(min / 60) + ' h' + (min % 60 ? ' ' + (min % 60) + ' min' : '');
}

function kompressorText(k) {
  if (!k) return '';
  let t = T('Kompressor, letzte {h} h: {a} % Laufzeit · {n} Zyklen', {h: zahl(k.stunden, 0), a: k.anteil, n: k.zyklen});
  if (k.laeuft_seit != null) t += ' · ' + T('läuft seit {d}', {d: dauer(k.laeuft_seit)});
  else if (k.letzter_lauf != null) t += ' · ' + T('letzter Lauf {d}', {d: dauer(k.letzter_lauf)});
  if (k.letzte_pause != null) t += ' · ' + T('Pause davor {d}', {d: dauer(k.letzte_pause)});
  return t;
}

function kalLaeuft(z) { const k = z.schrankkalibrierung || {}; return k.aktiv && !k.pausiert; }
function feuchteMessung(z) { return !!(z.kalibrierung || {}).aktiv; }

function zeit(t) { return new Date(t * 1000).toLocaleString(LOKAL, {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}); }

async function laden() {
  let z;
  try { z = await (await fetch('/api/zustand')).json(); } catch (e) { return; }
  if (!z || !z.zeit) { setze('laeuft', T('Regeldienst antwortet nicht')); return; }
  // Betrieb aus: keine Sensorwerte zeigen (wie das Original), nur Sollwerte und Einstellungen
  const betriebAus = !z.laeuft && !kalLaeuft(z);
  if (betriebAus) {
    const mw = z.messwerte || {};
    z = Object.assign({}, z, {messwerte: {soll_t: mw.soll_t, soll_rh: mw.soll_rh}, mittel_1h: {},
      abs_innen: null, abs_aussen: null, zubehoer: {}, abweichung: null});
  }
  const m = z.messwerte || {}, ti = z.temperatur || {}, fi = z.feuchte || {}, s = ti.schwellen || {}, fs = fi.schwellen || {};
  // große Werte: Mittel der letzten Stunde (wie die Anzeige gekaufter Reifeschränke), darunter der aktuelle Messwert
  const m1 = z.mittel_1h || {}, reif = m1.minuten >= 10;
  const gross = (mw, akt) => (reif && mw != null ? mw : akt);
  const akt = (k, wert, einheit, stellen) => setze(k, reif && wert != null ? T('aktuell {wert} {einheit}', {wert: zahl(wert, stellen), einheit}) : '');
  setze('t', zahl(gross(m1.t, m.t))); setze('rh', zahl(gross(m1.rh, m.rh), 0));
  setze('soll_t', kalLaeuft(z) || feuchteMessung(z) ? '–' : zahl(m.soll_t));
  setze('soll_rh', kalLaeuft(z) || feuchteMessung(z) ? '–' : zahl(m.soll_rh, 0));
  setze('abs_innen', zahl(gross(m1.abs, z.abs_innen)));
  setze('t_aussen', zahl(gross(m1.ta, m.t_aussen))); setze('rh_aussen', zahl(gross(m1.rha, m.rh_aussen), 0));
  setze('abs_aussen', zahl(gross(m1.abs_a, z.abs_aussen)));
  const ak = m.akku_aussen;
  setze('akku_aussen', ak ? '· ' + T('Batterie') + ' ' + (ak.v ? zahl(ak.v, 2) + ' V' : '') + (ak.prozent != null ? (ak.v ? ' (' : '') + ak.prozent + ' %' + (ak.v ? ')' : '') : '') + (m.akku_aussen_schwach ? ' – ' + T('bitte tauschen') : '') : '');
  document.querySelectorAll('[data-z="akku_aussen"]').forEach(e => e.classList.toggle('warn-text', !!m.akku_aussen_schwach));
  akt('t_akt', m.t, '°C'); akt('rh_akt', m.rh, '%', 0); akt('abs_innen_akt', z.abs_innen, 'g/m³');
  akt('t_aussen_akt', m.t_aussen, '°C'); akt('rh_aussen_akt', m.rh_aussen, '%', 0); akt('abs_aussen_akt', z.abs_aussen, 'g/m³');
  setze('mittel-hinweis', betriebAus ? T('· Betrieb aus, keine Messwerte') : reif ? T('· große Werte: Ø der letzten {h} h', {h: m1.stunden || 1}) : T('· Durchschnitt ab 10 min Laufzeit'));
  const alt = z.alter > 30;
  setze('laeuft', T(alt ? 'keine aktuellen Daten' : (z.laeuft ? 'Regelung läuft' : 'Regelung aus')));
  document.querySelectorAll('[data-z="laeuft-punkt"]').forEach(e => e.className = 'status-punkt ' + (z.laeuft && !alt ? 'an' : 'aus'));
  // Betrieb steuern: nur der sinnvolle Knopf ist frei; ohne aktuelle Daten bleiben beide bedienbar
  const sperre = (aktion, grund) => document.querySelectorAll(`button[data-aktion="${aktion}"]`).forEach(b => {
    if (b.dataset.gesendet && Date.now() - b.dataset.gesendet < 8000) return;
    b.disabled = !!grund; b.title = grund;
  });
  sperre('start', z.laeuft && !alt ? T('Die Regelung läuft bereits') : '');
  sperre('stop', !z.laeuft && !alt ? T('Die Regelung ist aus') : '');
  const sk = z.schrankkalibrierung || {};
  if (sk.aktiv && sk.pausiert && !alt) {
    setze('modus', (MODI[z.modus] || '') + ' · ' + T('Kalibrierung unterbrochen'));
  } else if (sk.aktiv && !alt) {
    setze('laeuft', T('Kalibrierung läuft'));
    setze('modus', `${sk.phase_name} ${zahl(sk.ziel, 0)} °C · ` + T('Stufe {a}/{b}', {a: Math.min(sk.stufe, sk.stufen), b: sk.stufen}) +
      (sk.takte ? ' · ' + T('Takte {n}', {n: sk.takte}) : ''));
  } else {
    setze('modus', MODI[z.modus] || '');
  }
  setze('richtung', ti.richtung ? T(ti.richtung === 'kuehlen' ? 'Hauptrichtung Kühlen' : 'Hauptrichtung Heizen') : '');
  const k = s.kuehlen_ein != null, h = s.heizen_ein != null;
  setze('t_ein', k ? T('Kühlen ein {a} / aus {b} °C', {a: zahl(s.kuehlen_ein, 2), b: zahl(s.kuehlen_aus, 2)}) : '');
  setze('t_aus', h ? T('Heizen ein {a} / aus {b} °C', {a: zahl(s.heizen_ein, 2), b: zahl(s.heizen_aus, 2)}) : '');
  const rhFrei = z.modus === 0;          // Betriebsart Kühlen: Feuchte wird nicht geregelt (Hinweis steht in der Beschriftung)
  setze('rh_geregelt', rhFrei ? ' · ' + T('nicht geregelt') : '');
  setze('bef', rhFrei ? T('Befeuchter bleibt aus') : fs.bef_ein != null ? T('Befeuchten {a}–{b} %', {a: zahl(fs.bef_ein, 0), b: zahl(fs.bef_aus, 0)}) : '');
  setze('ent', fs.ent_ein != null && z.modus === 4 && fi.entfeuchtung_vorhanden !== false ? T('Entfeuchten {a}–{b} %', {a: zahl(fs.ent_aus, 0), b: zahl(fs.ent_ein, 0)}) : '');
  if (m.soll_t != null) {
    const lo = k ? s.kuehlen_aus : s.heizen_ein, hi = k ? s.kuehlen_ein : s.heizen_aus;
    band('t', m.t, m.soll_t - 4, m.soll_t + 4, Math.min(lo, hi), Math.max(lo, hi));
    band('rh', m.rh, m.soll_rh - 15, m.soll_rh + 15, rhFrei ? null : fs.bef_ein, z.modus === 4 ? fs.ent_ein : fs.bef_aus);
  }
  regeltabelle(z, m, s, fs, fi);
  setze('kompressor', kompressorText(z.kompressor));
  abweichung(z);
  const zb = z.zubehoer || {}, fl = zb.fleisch || {};
  for (let i = 1; i <= 4; i++) setze('fleisch' + i, zahl(fl['fleisch' + i]));
  setze('strom', zahl(zb.strom, 2));
  for (const nr of ['1', '2']) {
    const w = (zb.waagen || {})[nr] || {};
    setze('waage' + nr, w.wert == null ? '–' : zahl(w.wert, 0));
    setze('verlust' + nr, w.verlust != null ? T(' · Verlust {v} % von {g} g', {v: zahl(w.verlust), g: w.startgewicht}) : (w.fehler ? ' · ' + w.fehler : ''));
  }
  setze('zubehoer-fehler', zb.fuehler_fehler || '');
  document.querySelectorAll('[data-geraet]').forEach(c => c.classList.toggle('an', !!(z.relais || {})[c.dataset.geraet]));
  lichtKnopf(!!(z.handbetrieb || {}).licht && !!(z.relais || {}).licht);
  const a = z.abtauen || {};
  setze('abtau-phase', T({aus: 'bereit', abtauen: 'taut ab', abtropfen: 'tropft ab'}[a.phase] || '–'));
  setze('abtau-grund', a.phase && a.phase !== 'aus' ? a.grund : (a.anzahl ? T('{n}× abgetaut', {n: a.anzahl}) : ''));
  setze('abtau-leistung', a.leistung_prozent != null ? zahl(a.leistung_prozent, 0) + ' %' : T(a.dauerlauf ? 'Dauerlauf' : 'wird gemessen'));
  setze('abtau-info', a.vorgaenge != null ? T('({n} Kühlvorgänge seit Abtauen)', {n: a.vorgaenge}) : '');
  const t = z.reifetabelle;
  document.querySelectorAll('[data-z="tabelle"]').forEach(e => {
    e.textContent = t ? t.name + ': ' + T('Schritt {a}/{b}, noch {d} Tage', {a: t.schritt, b: t.schritte, d: zahl(t.rest_gesamt_h / 24)}) + (t.notiz ? ' – ' + t.notiz : '') : T('keine Reifetabelle aktiv');
  });
  const fp = document.querySelector('.fortschritt');
  if (fp) { fp.hidden = !t; if (t) fp.firstElementChild.style.width = (100 * t.schritt / t.schritte) + '%'; }
  const am = document.getElementById('aktive-meldungen');
  if (am) {
    am.replaceChildren(...(z.aktive_meldungen || []).map(n => {
      const c = document.createElement('span'); c.className = 'chip ' + (WARN.has(n) ? 'warn' : 'alarm');
      c.textContent = NAMEN[n] || n; return c;
    }));
    if (!(z.aktive_meldungen || []).length) { const c = document.createElement('span'); c.className = 'chip an'; c.textContent = T('alles in Ordnung'); am.append(c); }
  }
  const ml = document.getElementById('meldungen');
  if (ml) {
    const liste = (z.meldungen || []).slice(-10).reverse();   // höchstens 10, alle unter System → Protokoll
    ml.replaceChildren(...liste.map(x => { const li = document.createElement('li');
      li.textContent = `${zeit(x.zeit)} · ${NAMEN[x.art] || x.art}: ${x.text}`; if (!x.aktiv) li.className = 'leise'; return li; }));
    if (!liste.length) { const li = document.createElement('li'); li.className = 'leise'; li.textContent = T('keine'); ml.append(li); }
  }
}
laden();
// verdeckter Tab: keine Abfragen (spart Last und Protokoll), beim Zurückkehren sofort aktualisieren
setInterval(() => { if (!document.hidden) laden(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) laden(); });
const wc = document.getElementById('webcam'), wcn = document.getElementById('webcam-neu');
// Das letzte Bild bleibt stehen (Wunsch 18.12.2026); „Neues Bild“ nimmt auf, bei Fehler bleibt das alte Bild.
const wci = document.getElementById('webcam-info');
function webcamZeit(sek) {
  if (!wci || !sek) return;
  const d = new Date(sek * 1000);
  wci.textContent = T('Aufgenommen') + ' ' + d.toLocaleString(LOKAL, {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
  wci.classList.remove('warn-text');
}
if (wci) webcamZeit(parseFloat(wci.dataset.zeit));
if (wc && wcn) wcn.addEventListener('click', async () => {
  wcn.disabled = true;
  if (wci) { wci.textContent = T('Neues Bild wird aufgenommen …'); wci.classList.remove('warn-text'); }
  try {
    const r = await fetch(wc.src.split('?')[0] + '?neu=1&t=' + Date.now(), {cache: 'no-store'});
    const fehler = r.headers.get('X-Webcam-Fehler');
    // gespeichertes Bild neu laden (blob:-Adressen verbietet die CSP); ohne ?neu=1 wird nichts aufgenommen
    if (r.ok && !fehler) { wc.src = wc.src.split('?')[0] + '?t=' + Date.now(); webcamZeit(Date.now() / 1000); }
    if (fehler && wci) { wci.textContent = T('Kein neues Bild') + ': ' + decodeURIComponent(fehler); wci.classList.add('warn-text'); }
    else if (!r.ok && wci) { wci.textContent = T('Kein neues Bild'); wci.classList.add('warn-text'); }
  } catch (e) {
    if (wci) { wci.textContent = T('Kein neues Bild'); wci.classList.add('warn-text'); }
  }
  wcn.disabled = false;
});

// Licht-Knopf (Wunsch 18.12.2026): höchstens 20 s an, ein zweiter Klick schaltet sofort wieder aus.
// „aus“ hebt nur den Handbetrieb auf - danach gilt wieder die Lichteinstellung (Zeitplan, Schalter).
function lichtKnopf(an) {
  const b = document.getElementById('licht-knopf');
  if (!b) return;
  b.dataset.werte = an ? '{"an": null}' : '{"an": true, "sekunden": 20}';
  b.textContent = an ? T('Licht aus') : T('Licht 20 s');
  b.classList.toggle('aktiv', an);
}
document.getElementById('licht-knopf')?.addEventListener('click', ev => {
  // sofort umschalten, der Zustand (alle 3 s) bestätigt es danach
  const b = ev.currentTarget;
  setTimeout(() => lichtKnopf(b.dataset.werte.includes('true')), 50);
});
