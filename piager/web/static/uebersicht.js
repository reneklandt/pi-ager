// Live-Anzeige für Übersicht und Handyseite (alle 3 s)
'use strict';
const MODI = {0: 'Kühlen', 1: 'Kühlen mit Befeuchten', 2: 'Heizen mit Befeuchten', 3: 'Automatik mit Befeuchten',
              4: 'Automatik mit Be- und Entfeuchten'};
const NAMEN = {sensor: 'Sensor', netz: 'Netzausfall', akku: 'USV-Akku', tuer: 'Tür offen', temp_max: 'Temperatur hoch',
               temp_min: 'Temperatur tief', befeuchter: 'Befeuchter', zu_feucht: 'Feuchte hoch', abtauen: 'Abtauen',
               tabelle_abweichung: 'Abweichung Reifetabelle', reifetabelle_ende: 'Reifetabelle fertig'};
const WARN = new Set(['abtauen', 'tuer', 'reifetabelle_ende', 'netz']);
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

function zeit(t) { return new Date(t * 1000).toLocaleString('de-DE', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}); }

async function laden() {
  let z;
  try { z = await (await fetch('/api/zustand')).json(); } catch (e) { return; }
  if (!z || !z.zeit) { setze('laeuft', 'Regeldienst antwortet nicht'); return; }
  const m = z.messwerte || {}, ti = z.temperatur || {}, fi = z.feuchte || {}, s = ti.schwellen || {}, fs = fi.schwellen || {};
  setze('t', zahl(m.t)); setze('rh', zahl(m.rh, 0)); setze('soll_t', zahl(m.soll_t)); setze('soll_rh', zahl(m.soll_rh, 0));
  setze('t_aussen', zahl(m.t_aussen)); setze('rh_aussen', zahl(m.rh_aussen, 0));
  setze('abs_innen', zahl(z.abs_innen)); setze('abs_aussen', zahl(z.abs_aussen));
  const alt = z.alter > 30;
  setze('laeuft', alt ? 'keine aktuellen Daten' : (z.laeuft ? 'Regelung läuft' : 'Regelung aus'));
  document.querySelectorAll('[data-z="laeuft-punkt"]').forEach(e => e.className = 'status-punkt ' + (z.laeuft && !alt ? 'an' : 'aus'));
  setze('modus', MODI[z.modus] || '');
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

// Handyseite: Reiter unten, Sollwert-Stepper, kleines Diagramm
if (document.body.classList.contains('handy')) {
  const zeige = id => {
    document.querySelectorAll('section').forEach(s => s.classList.toggle('aktiv', '#' + s.id === id));
    document.querySelectorAll('.handy-leiste a').forEach(a => a.classList.toggle('aktiv', a.getAttribute('href') === id));
    if (id === '#h-verlauf' && window.zeichneVerlauf) zeichneVerlauf(24, 'diagramm-t', null);
  };
  document.querySelectorAll('.handy-leiste a').forEach(a => a.addEventListener('click', ev => { ev.preventDefault(); zeige(a.getAttribute('href')); history.replaceState(null, '', a.getAttribute('href')); }));
  if (location.hash) zeige(location.hash);
  document.querySelectorAll('.stepper').forEach(st => {
    const out = st.querySelector('output'), schritt = parseFloat(st.dataset.schritt);
    const [minus, plus] = st.querySelectorAll('button');
    const aendern = d => { out.textContent = String(Math.round((parseFloat(out.textContent.replace(',', '.')) + d) * 10) / 10); };
    minus.addEventListener('click', () => aendern(-schritt)); plus.addEventListener('click', () => aendern(schritt));
  });
  const sp = document.getElementById('soll-speichern');
  if (sp) sp.addEventListener('click', async () => {
    const w = {};
    document.querySelectorAll('.stepper').forEach(st => w[st.dataset.soll] = st.querySelector('output').textContent);
    const r = await sende('/aktion/sollwerte', w);
    if (r) meldung(r.ok ? 'Sollwerte übernommen' : 'Ungültig: ' + Object.values(r.fehler || {}).join(', '), !r.ok);
  });
}
