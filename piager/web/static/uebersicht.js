// Live-Anzeige für Übersicht und Einstellungen → Betrieb (alle 3 s)
'use strict';
const MODI = {0: 'Kühlen', 1: 'Kühlen mit Befeuchten', 2: 'Heizen mit Befeuchten', 3: 'Automatik mit Befeuchten',
              4: 'Automatik mit Be- und Entfeuchten'};
const NAMEN = {kuehler_an: 'Kühlung läuft nicht', kuehler_aus: 'Kompressor läuft', schaltzustand: 'Schaltzustand', sensor: 'Sensor', netz: 'Netzausfall', akku: 'USV-Akku', tuer: 'Tür offen', temp_max: 'Temperatur hoch',
               temp_min: 'Temperatur tief', befeuchter: 'Befeuchter', zu_feucht: 'Feuchte hoch', abtauen: 'Abtauen',
               tabelle_abweichung: 'Abweichung Reifetabelle', reifetabelle_ende: 'Reifetabelle fertig',
               wartung: 'Wartung', speicher: 'Speicher voll?', notbetrieb: 'Notbetrieb', sensor_aussen: 'Außensensor', fehler: 'Fehler',
               kalibrierung: 'Kalibrierung'};
const WARN = new Set(['abtauen', 'tuer', 'reifetabelle_ende', 'netz', 'wartung']);
const zahl = (x, n = 1) => (x === null || x === undefined) ? '–' : Number(x).toFixed(n).replace('.', ',');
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
  const werte = {
    kuehlen: {ist: m.t, soll: m.soll_t, ein: s.kuehlen_ein, aus: s.kuehlen_aus, e: '°C', n: 2},
    heizen: {ist: m.t, soll: m.soll_t, ein: s.heizen_ein, aus: s.heizen_aus, e: '°C', n: 2},
    befeuchten: {ist: m.rh, soll: m.soll_rh, ein: fs.bef_ein, aus: fs.bef_aus, e: '%', n: 1},
    entfeuchten: {ist: m.rh, soll: m.soll_rh, ein: fs.ent_ein, aus: fs.ent_aus, e: '%', n: 1}};
  rows.forEach(tr => {
    const k = tr.dataset.regel, w = werte[k], f = n => tr.querySelector(`[data-feld="${n}"]`);
    tr.hidden = !aktiv.has(k);
    const an = tr.dataset.geraete.split(' ').some(g => (z.relais || {})[g]);
    f('punkt').className = 'status-punkt ' + (an ? 'an' : 'aus');
    let status = an ? 'ein' : 'aus';
    if (abtauen && k === 'kuehlen') status = 'gesperrt (Abtauen)';
    if (abtauen && k === 'heizen' && an) status = 'ein (Abtauen)';
    if (k === 'entfeuchten' && fi.abluft_taupunkt_gesperrt) status += ' · Abluft gesperrt (Taupunkt)';
    f('status').textContent = status;
    const mit = (v, n) => v == null ? '–' : zahl(v, n) + ' ' + w.e;
    f('ist').textContent = mit(w.ist, 1); f('soll').textContent = mit(w.soll, w.e === '%' ? 0 : 1);
    f('ein').textContent = mit(w.ein, w.n); f('aus').textContent = mit(w.aus, w.n);
    f('hyst').textContent = (w.ein == null || w.aus == null) ? '–' : zahl(Math.abs(w.ein - w.aus), w.n) + (w.e === '%' ? ' %' : ' °C');
    const ri = (z.temperatur || {}).richtung;
    f('zusatz').textContent = kalLaeuft(z) ? '' : (k === 'kuehlen' && ri === 'kuehlen') || (k === 'heizen' && ri === 'heizen') ? 'Hauptrichtung' : '';
  });
  const kal = kalLaeuft(z) ? z.schrankkalibrierung : null;
  setze('modus-kurz', kal ? '· Kalibrierung' : (MODI[z.modus] ? '· ' + MODI[z.modus] : ''));
  const ri = (z.temperatur || {}).richtung;
  if (kal) {
    setze('richtung-text', `Kalibrierung läuft: ${kal.phase_name} ${zahl(kal.ziel, 0)} °C (Stufe ${Math.min(kal.stufe, kal.stufen)} von ${kal.stufen}). ` +
      'Sollwerte, Reifetabelle, Abtauen und Lernen ruhen solange. Fortschritt und Ergebnis unter System → Schrank kalibrieren.');
    return;
  }
  setze('richtung-text', ri ? `Hauptrichtung ${ri === 'kuehlen' ? 'Kühlen' : 'Heizen'}: ${m.t_aussen != null ? 'aus der Außentemperatur' : 'aus dem Temperaturverlauf in den Pausen'}. Die Gegenrichtung greift erst an der sekundären Hysterese ein.` : '');
}

function kalLaeuft(z) { const k = z.schrankkalibrierung || {}; return k.aktiv && !k.pausiert; }

function zeit(t) { return new Date(t * 1000).toLocaleString('de-DE', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}); }

async function laden() {
  let z;
  try { z = await (await fetch('/api/zustand')).json(); } catch (e) { return; }
  if (!z || !z.zeit) { setze('laeuft', 'Regeldienst antwortet nicht'); return; }
  const m = z.messwerte || {}, ti = z.temperatur || {}, fi = z.feuchte || {}, s = ti.schwellen || {}, fs = fi.schwellen || {};
  // große Werte: Mittel der letzten Stunde (wie die Anzeige gekaufter Reifeschränke), darunter der aktuelle Messwert
  const m1 = z.mittel_1h || {}, reif = m1.minuten >= 10;
  const gross = (mw, akt) => (reif && mw != null ? mw : akt);
  const akt = (k, wert, einheit, stellen) => setze(k, reif && wert != null ? `aktuell ${zahl(wert, stellen)} ${einheit}` : '');
  setze('t', zahl(gross(m1.t, m.t))); setze('rh', zahl(gross(m1.rh, m.rh), 0));
  setze('soll_t', zahl(m.soll_t)); setze('soll_rh', zahl(m.soll_rh, 0));
  setze('abs_innen', zahl(gross(m1.abs, z.abs_innen)));
  setze('t_aussen', zahl(gross(m1.ta, m.t_aussen))); setze('rh_aussen', zahl(gross(m1.rha, m.rh_aussen), 0));
  setze('abs_aussen', zahl(gross(m1.abs_a, z.abs_aussen)));
  akt('t_akt', m.t, '°C'); akt('rh_akt', m.rh, '%', 0); akt('abs_innen_akt', z.abs_innen, 'g/m³');
  akt('t_aussen_akt', m.t_aussen, '°C'); akt('rh_aussen_akt', m.rh_aussen, '%', 0); akt('abs_aussen_akt', z.abs_aussen, 'g/m³');
  setze('mittel-hinweis', reif ? '· große Werte: Ø letzte Stunde' : '· Stundenmittel ab 10 min Laufzeit');
  const alt = z.alter > 30;
  setze('laeuft', alt ? 'keine aktuellen Daten' : (z.laeuft ? 'Regelung läuft' : 'Regelung aus'));
  document.querySelectorAll('[data-z="laeuft-punkt"]').forEach(e => e.className = 'status-punkt ' + (z.laeuft && !alt ? 'an' : 'aus'));
  const sk = z.schrankkalibrierung || {};
  if (sk.aktiv && sk.pausiert && !alt) {
    setze('modus', (MODI[z.modus] || '') + ' · Kalibrierung unterbrochen');
  } else if (sk.aktiv && !alt) {
    setze('laeuft', 'Kalibrierung läuft');
    setze('modus', `${sk.phase_name} ${zahl(sk.ziel, 0)} °C · Stufe ${Math.min(sk.stufe, sk.stufen)}/${sk.stufen}` +
      (sk.takte ? ` · Takte ${sk.takte}` : ''));
  } else {
    setze('modus', MODI[z.modus] || '');
  }
  setze('richtung', ti.richtung ? 'Hauptrichtung ' + (ti.richtung === 'kuehlen' ? 'Kühlen' : 'Heizen') : '');
  const k = s.kuehlen_ein != null, h = s.heizen_ein != null;
  setze('t_ein', k ? `Kühlen ein ${zahl(s.kuehlen_ein, 2)} / aus ${zahl(s.kuehlen_aus, 2)} °C` : '');
  setze('t_aus', h ? `Heizen ein ${zahl(s.heizen_ein, 2)} / aus ${zahl(s.heizen_aus, 2)} °C` : '');
  setze('bef', fs.bef_ein != null ? `Befeuchten ${zahl(fs.bef_ein, 0)}–${zahl(fs.bef_aus, 0)} %` : '');
  setze('ent', fs.ent_ein != null && z.modus === 4 && fi.entfeuchtung_vorhanden !== false ? `Entfeuchten ${zahl(fs.ent_aus, 0)}–${zahl(fs.ent_ein, 0)} %` : '');
  if (m.soll_t != null) {
    const lo = k ? s.kuehlen_aus : s.heizen_ein, hi = k ? s.kuehlen_ein : s.heizen_aus;
    band('t', m.t, m.soll_t - 4, m.soll_t + 4, Math.min(lo, hi), Math.max(lo, hi));
    band('rh', m.rh, m.soll_rh - 15, m.soll_rh + 15, fs.bef_ein, z.modus === 4 ? fs.ent_ein : fs.bef_aus);
  }
  regeltabelle(z, m, s, fs, fi);
  const zb = z.zubehoer || {}, fl = zb.fleisch || {};
  for (let i = 1; i <= 4; i++) setze('fleisch' + i, zahl(fl['fleisch' + i]));
  setze('strom', zahl(zb.strom, 2));
  for (const nr of ['1', '2']) {
    const w = (zb.waagen || {})[nr] || {};
    setze('waage' + nr, w.wert == null ? '–' : zahl(w.wert, 0));
    setze('verlust' + nr, w.verlust != null ? ` · Verlust ${zahl(w.verlust)} % von ${w.startgewicht} g` : (w.fehler ? ' · ' + w.fehler : ''));
  }
  setze('zubehoer-fehler', zb.fuehler_fehler || '');
  document.querySelectorAll('[data-geraet]').forEach(c => c.classList.toggle('an', !!(z.relais || {})[c.dataset.geraet]));
  const a = z.abtauen || {};
  setze('abtau-phase', {aus: 'bereit', abtauen: 'taut ab', abtropfen: 'tropft ab'}[a.phase] || '–');
  setze('abtau-grund', a.phase && a.phase !== 'aus' ? a.grund : (a.anzahl ? `${a.anzahl}× abgetaut` : ''));
  setze('abtau-leistung', a.leistung_prozent != null ? zahl(a.leistung_prozent, 0) + ' %' : (a.dauerlauf ? 'Dauerlauf' : 'wird gemessen'));
  setze('abtau-info', a.vorgaenge != null ? `(${a.vorgaenge} Kühlvorgänge seit Abtauen)` : '');
  const t = z.reifetabelle;
  document.querySelectorAll('[data-z="tabelle"]').forEach(e => {
    e.textContent = t ? `${t.name}: Schritt ${t.schritt}/${t.schritte}, noch ${zahl(t.rest_gesamt_h / 24)} Tage${t.notiz ? ' – ' + t.notiz : ''}` : 'keine Reifetabelle aktiv';
  });
  const fp = document.querySelector('.fortschritt');
  if (fp) { fp.hidden = !t; if (t) fp.firstElementChild.style.width = (100 * t.schritt / t.schritte) + '%'; }
  const am = document.getElementById('aktive-meldungen');
  if (am) {
    am.replaceChildren(...(z.aktive_meldungen || []).map(n => {
      const c = document.createElement('span'); c.className = 'chip ' + (WARN.has(n) ? 'warn' : 'alarm');
      c.textContent = NAMEN[n] || n; return c;
    }));
    if (!(z.aktive_meldungen || []).length) { const c = document.createElement('span'); c.className = 'chip an'; c.textContent = 'alles in Ordnung'; am.append(c); }
  }
  const ml = document.getElementById('meldungen');
  if (ml) {
    const liste = (z.meldungen || []).slice().reverse();
    ml.replaceChildren(...liste.map(x => { const li = document.createElement('li');
      li.textContent = `${zeit(x.zeit)} · ${NAMEN[x.art] || x.art}: ${x.text}`; if (!x.aktiv) li.className = 'leise'; return li; }));
    if (!liste.length) { const li = document.createElement('li'); li.className = 'leise'; li.textContent = 'keine'; ml.append(li); }
  }
}
laden(); setInterval(laden, 3000);
const wc = document.getElementById('webcam'), wcn = document.getElementById('webcam-neu');
if (wc && wcn) wcn.addEventListener('click', () => { wc.src = wc.src.split('?')[0] + '?t=' + Date.now(); });
