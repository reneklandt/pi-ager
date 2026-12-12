// Pi-Ager-Demo: Schrank selbst simulieren.
// Nachbildung von piager/sim/anlage.py (Schrankmodell) und den Schaltschwellen aus piager/control/temperatur.py
// und feuchte.py, im Browser gerechnet. Ohne das Lernen der echten Regelung und ohne Abtauen.
'use strict';
(function () {
  const EN = document.documentElement.lang === 'en';
  const UEB = {'innen': 'inside', 'außen': 'outside', 'Kühlung': 'Cooling', 'Heizung': 'Heating',
    'Befeuchter': 'Humidifier', 'Entfeuchten': 'Dehumidifying', 'Kompressorstarts': 'Compressor starts',
    'je Tag': 'per day', 'Kompressor läuft': 'Compressor running', 'Heizung läuft': 'Heater running',
    'Mittlere Temperatur': 'Mean temperature', 'Temperatur innerhalb ±1 K': 'Temperature within ±1 K',
    'Mittlere Feuchte': 'Mean humidity', 'Feuchte innerhalb ±5 %': 'Humidity within ±5 %',
    'Wechsel Be-/Entfeuchten': 'Humidify/dehumidify changes', 'Eis am Verdampfer am Ende': 'Ice on the evaporator at the end'};
  const T = s => (EN && UEB[s]) || s;
  const $ = id => document.getElementById(id);
  const absFeuchte = (t, rh) => 216.7 * (rh / 100 * 6.1078 * Math.exp(17.62 * t / (243.12 + t))) / (273.15 + t);
  const sat = t => absFeuchte(t, 100);

  // Kennlinie Befeuchter (Standard): Solltemperatur -> Sperre nach Kuehlen (min), Versatz (%)
  const KENN_BEF = [[2, 0, 9], [6, 0, 6], [10, 0, 2], [14, 3, -2], [18, 4, -2], [22, 5, -2]];
  function kennlinie(soll, spalte) {
    const k = KENN_BEF;
    if (soll <= k[0][0]) return k[0][spalte];
    if (soll >= k[k.length - 1][0]) return k[k.length - 1][spalte];
    for (let i = 0; i < k.length - 1; i++)
      if (k[i][0] <= soll && soll <= k[i + 1][0]) return k[i][spalte] + (soll - k[i][0]) / (k[i + 1][0] - k[i][0]) * (k[i + 1][spalte] - k[i][spalte]);
    return 0;
  }
  function feuchteSchwellen(soll, soll_t, h, d) {          // wie feuchte.schwellen, Modus 4, Saettigung 93 %
    const top = 92, vb = kennlinie(soll_t, 2), sb = soll + vb, se = soll;
    let bef_ein = Math.max(0, sb - h / 2), bef_aus = Math.min(sb + h / 2, top);
    if (bef_aus - bef_ein < Math.max(2, h / 2)) bef_ein = Math.max(0, bef_aus - Math.max(2, h / 2));
    let ent_ein = Math.min(se + d / 2, top), ent_aus = Math.max(0, se - d / 2);
    if (ent_ein - ent_aus < Math.max(2, d / 2)) ent_aus = Math.max(0, ent_ein - Math.max(2, d / 2));
    const luecke = Math.max(1, Math.min(h, d) / 4);
    if (bef_aus > ent_ein - luecke) {
      if (Math.abs(vb) <= 0) ent_ein = Math.min(top, bef_aus + luecke);
      if (bef_aus > ent_ein - luecke) { bef_aus = Math.max(1, ent_ein - luecke); if (bef_aus - bef_ein < 2) bef_ein = Math.max(0, bef_aus - 2); }
    }
    if (ent_aus < bef_ein + luecke) ent_aus = bef_ein + luecke;
    if (ent_ein - ent_aus < 1) ent_aus = ent_ein - 1;
    return {bef_ein, bef_aus, ent_ein, ent_aus, verz: kennlinie(soll_t, 1)};
  }

  function rechnen(p) {
    const dt = 10, n = Math.round(p.stunden * 3600 / dt);
    // Schrank wie anlage.Schrank, Startwerte am Soll
    const s = {t: p.soll_t, masse: p.soll_t, verd: p.soll_t, heiz: p.soll_t, ah: absFeuchte(p.soll_t, p.soll_rh),
               nebel: 0, eis: 0, ts: p.soll_t, rhs: p.soll_rh};
    const eintrag = p.erwaermung / 600;                  // K/h bei 10 K -> je K und Minute
    const kaelte = 0.028 * p.kaelte / 100, heizen_k = 0.006 * p.heizleistung / 100;
    const r = {kuehlen: false, heizen: false, bef: false, befW: false, ent: false};
    let letzteAus = -1e9, letzteEin = -1e9, sperreBis = 0, richtung = p.aussen >= p.soll_t ? 'kuehlen' : 'heizen';
    let abluftGesperrt = false, letzteFeuchte = null, nurKompressor = -1e9, befAusZeit = -1e9, entAusZeit = -1e9;
    const st = {starts: 0, lauf: 0, heiz: 0, bandT: 0, bandRh: 0, wechsel: 0, summeT: 0, summeRh: 0, abluft: 0};
    const pkt = [], schritt = Math.max(1, Math.round(n / 900));
    const h1 = p.hyst, h2 = Math.max(5, h1), mindest = Math.max(0.3, 0.3 * h1);
    for (let i = 0; i < n; i++) {
      const sek = i * dt, m = dt / 60;
      const ta = p.aussen + p.schwankung * Math.sin(2 * Math.PI * (sek / 86400 - 0.375));
      // Hauptrichtung aus der Aussentemperatur (1 K Abstand)
      if (ta > p.soll_t + 1) richtung = 'kuehlen'; else if (ta < p.soll_t - 1) richtung = 'heizen';
      // Schaltpunkte wie temperatur.schwellen (Kennlinienversatz +0,5 / -0,5 wie Standard, ohne Lernen)
      const oben = p.soll_t + h1 / 2, unten = p.soll_t - h1 / 2, vk = 0.5, vh = -0.5;
      let k_ein, k_aus, h_ein, h_aus;
      if (richtung === 'kuehlen') {
        k_ein = oben + vk; k_aus = Math.min(unten + vk, k_ein - mindest);
        h_ein = p.soll_t - h2 / 2 + vh; h_aus = Math.max(unten + vh, h_ein + mindest);
      } else {
        h_ein = unten + vh; h_aus = Math.max(oben + vh, h_ein + mindest);
        k_ein = p.soll_t + h2 / 2 + vk; k_aus = Math.min(oben + vk, k_ein - mindest);
      }
      const t = s.ts, rh = s.rhs;
      // Kompressor mit Mindestpause 300 s und Mindestlauf 120 s
      if (r.kuehlen) {
        if (t <= k_aus && sek - letzteEin >= 120) { r.kuehlen = false; letzteAus = sek; if (richtung !== 'kuehlen') sperreBis = sek + 900; }
      } else if (t >= k_ein && sek - letzteAus >= 300 && !r.heizen && sek >= sperreBis) {
        r.kuehlen = true; letzteEin = sek; st.starts++;
      }
      if (r.heizen) {
        if (t >= h_aus) { r.heizen = false; if (richtung !== 'heizen') sperreBis = sek + 900; }
      } else if (t <= h_ein && !r.kuehlen && sek >= sperreBis) r.heizen = true;
      // Feuchte wie feuchte.schwellen/schritt (Modus 4), mit Befeuchter-Kennlinie, Wechselsperre und
      // Sperre nach dem Kuehlen; waehrend der Kompressor laeuft, entfeuchtet er selbst
      const fs = feuchteSchwellen(p.soll_rh, p.soll_t, p.hyst_bef, p.hyst_ent);
      const weit = Math.max(2, p.hyst_bef);
      if (r.kuehlen) nurKompressor = sek;
      let bef = r.bef;
      if (rh >= fs.bef_aus) bef = false; else if (rh <= fs.bef_ein) bef = true;
      if (bef && !r.bef && sek - entAusZeit < 600 && rh > fs.bef_ein - weit) bef = false;
      const befSperre = sek - letzteAus < fs.verz * 60;
      let ent = r.ent;
      if (rh >= fs.ent_ein && sek - nurKompressor > 60 && (r.ent || sek - befAusZeit >= 600 || rh > fs.ent_ein + weit)) ent = true;
      else if (rh <= fs.ent_aus) ent = false;
      const befWirksam = bef && !befSperre && !r.kuehlen;
      if (befWirksam) ent = false;
      if (r.bef && !bef) befAusZeit = sek;
      if (r.ent && !ent) entAusZeit = sek;
      if (befWirksam && !r.befW) { if (letzteFeuchte === 'ent') st.wechsel++; letzteFeuchte = 'bef'; }
      if (ent && !r.ent) { if (letzteFeuchte === 'bef') st.wechsel++; letzteFeuchte = 'ent'; }
      r.bef = bef; r.ent = ent; r.befW = befWirksam;
      // Taupunktpruefung mit Hysterese 0,2 g/m3, Abluft und Entfeuchter gemeinsam (abluft_entfeuchter);
      // bei mehr als 5 K Unterschied nur Stoesse (1 min ein, 4 min Pause) wie feuchte.py
      const ahInnen = absFeuchte(t, rh), ahAussen = absFeuchte(ta, p.aussen_rh);
      if (ahAussen >= ahInnen) abluftGesperrt = true; else if (ahAussen <= ahInnen - 0.2) abluftGesperrt = false;
      let abluft = r.ent && !abluftGesperrt;
      if (abluft && Math.abs(ta - t) > 5) abluft = (sek % 300) < 60;
      const entfeuchter = r.ent && p.entfeuchter;
      // Schrankmodell wie anlage.Schrank.schritt (Umluft immer an)
      const zielV = r.kuehlen ? -8 : s.t;
      s.verd += (zielV - s.verd) * Math.min(1, m / (r.kuehlen ? 2 : 6));
      const fEis = p.vereisung ? 1 / (1 + s.eis / 60) : 1;
      let schmelzen = 0;
      if (s.eis > 0 && !r.kuehlen && s.verd > -0.5) {
        let q = 0.05 * Math.max(0, s.t); if (r.heizen) q += 0.02 * Math.max(0, s.heiz);
        schmelzen = Math.min(s.eis, q * m); s.eis -= schmelzen; if (s.eis > 0.05) s.verd = Math.min(s.verd, 0.3);
      }
      const zielH = r.heizen ? 70 : s.t;
      s.heiz += (zielH - s.heiz) * Math.min(1, m / (r.heizen ? 1.5 : 4));
      const dT = kaelte * fEis * (s.verd - s.t) - 0.05 * schmelzen / m + heizen_k * (s.heiz - s.t)
               + 0.05 * (s.masse - s.t) + eintrag * (ta - s.t) + (abluft ? 0.08 * (ta - s.t) : 0);
      s.t += dT * m; s.masse += 0.006 * (s.t - s.masse) * m;
      const sa = sat(s.t), rel = s.ah / sa;
      let dAh = 0.010 * (1 - rel) * sa;
      if (r.befW) s.nebel += 0.6 * Math.max(0, (0.95 - rel) * 8) * m;
      const verd = s.nebel * Math.min(1, m / 1.5); s.nebel -= verd;
      const satV = sat(s.verd);
      if (s.ah > satV) { const kond = 0.03 * fEis * (s.ah - satV); dAh -= kond; if (s.verd < 0 && p.vereisung) s.eis += kond * m; }
      dAh += 0.05 * schmelzen / m;
      if (entfeuchter) dAh -= 0.04 * s.ah;
      const ahA = absFeuchte(ta, p.aussen_rh);
      if (abluft) dAh += 0.10 * (ahA - s.ah);
      dAh -= 0.002 * (s.ah - ahA);
      s.ah = Math.max(0.5, Math.min(sa, s.ah + (dAh + verd / m) * m));
      const a = Math.min(1, dt / 40);
      s.ts += (s.t - s.ts) * a; s.rhs += (Math.min(100, 100 * s.ah / sat(s.t)) - s.rhs) * a;
      // Auswertung
      if (r.kuehlen) st.lauf++; if (r.heizen) st.heiz++; if (abluft) st.abluft++;
      if (Math.abs(s.ts - p.soll_t) <= 1) st.bandT++;
      if (Math.abs(s.rhs - p.soll_rh) <= 5) st.bandRh++;
      st.summeT += s.ts; st.summeRh += s.rhs;
      if (i % schritt === 0) pkt.push({h: sek / 3600, t: s.ts, rh: s.rhs, ta, k: r.kuehlen, hz: r.heizen, b: r.befW, e: r.ent, eis: s.eis});
    }
    return {pkt, st, n, eis: s.eis};
  }

  const NS = 'http://www.w3.org/2000/svg';
  const el = (name, attr, eltern) => { const e = document.createElementNS(NS, name);
    for (const k in attr) e.setAttribute(k, attr[k]); if (eltern) eltern.appendChild(e); return e; };

  function diagramm(ziel, pkt, reihen, einheit, soll, stunden, leisten) {
    ziel.textContent = '';
    const B = Math.max(320, Math.min(1100, ziel.clientWidth || 760)), H = 206 + (leisten ? leisten.length * 14 + 14 : 0), L = 84, R = 10, O = 10, U = 220 - 26;
    const svg = el('svg', {viewBox: `0 0 ${B} ${H}`, class: 'sim-svg', role: 'img'}, ziel);
    let min = Infinity, max = -Infinity;
    for (const p of pkt) for (const r of reihen) { min = Math.min(min, p[r.feld]); max = Math.max(max, p[r.feld]); }
    min = Math.min(min, soll - 1); max = Math.max(max, soll + 1);
    const pad = (max - min) * 0.08; min -= pad; max += pad;
    const x = h => L + (B - L - R) * h / stunden, y = v => O + (U - O) * (1 - (v - min) / (max - min));
    const schritt = (max - min) > 30 ? 10 : (max - min) > 12 ? 5 : (max - min) > 5 ? 2 : 1;
    for (let v = Math.ceil(min / schritt) * schritt; v <= max; v += schritt) {
      el('line', {x1: L, x2: B - R, y1: y(v), y2: y(v), class: 'sim-gitter'}, svg);
      el('text', {x: L - 6, y: y(v) + 4, 'text-anchor': 'end', class: 'sim-achse'}, svg).textContent = DEZ(v) + ' ' + einheit;
    }
    const hs = (stunden > 48 ? 12 : 6) * (B < 560 ? 2 : 1);
    for (let h = 0; h <= stunden; h += hs)
      el('text', {x: x(h), y: U + 16, 'text-anchor': 'middle', class: 'sim-achse'}, svg).textContent = h + ' h';
    el('line', {x1: L, x2: B - R, y1: y(soll), y2: y(soll), class: 'sim-soll', stroke: reihen[0].farbe}, svg);
    for (const r of reihen) {
      const d = pkt.map((p, i) => (i ? 'L' : 'M') + x(p.h).toFixed(1) + ' ' + y(p[r.feld]).toFixed(1)).join('');
      el('path', {d, fill: 'none', stroke: r.farbe, 'stroke-width': r.breite || 2, 'stroke-linejoin': 'round'}, svg);
    }
    (leisten || []).forEach((ls, j) => {
      const yy = U + 26 + j * 14;
      el('text', {x: L - 6, y: yy + 9, 'text-anchor': 'end', class: 'sim-achse'}, svg).textContent = ls.name;
      let start = null;
      pkt.forEach((p, i) => {
        const an = p[ls.feld];
        if (an && start === null) start = p.h;
        if ((!an || i === pkt.length - 1) && start !== null) {
          el('rect', {x: x(start), y: yy, width: Math.max(1, x(p.h) - x(start)), height: 10, rx: 2, fill: ls.farbe}, svg);
          start = null;
        }
      });
    });
    // Hover: Wert unter dem Mauszeiger
    const linie = el('line', {y1: O, y2: U, class: 'sim-zeiger', visibility: 'hidden'}, svg);
    const info = ziel.parentNode.querySelector('.sim-wert');
    svg.addEventListener('pointermove', ev => {
      const rc = svg.getBoundingClientRect(), h = ((ev.clientX - rc.left) * B / rc.width - L) / (B - L - R) * stunden;
      if (h < 0 || h > stunden) return;
      const p = pkt[Math.min(pkt.length - 1, Math.round(h / stunden * (pkt.length - 1)))];
      linie.setAttribute('x1', x(p.h)); linie.setAttribute('x2', x(p.h)); linie.setAttribute('visibility', 'visible');
      if (info) info.textContent = DEZ(p.h, 1) + ' h: ' + reihen.map(r => r.name + ' ' + DEZ(p[r.feld], 1) + ' ' + einheit).join(' · ');
    });
    svg.addEventListener('pointerleave', () => { linie.setAttribute('visibility', 'hidden'); if (info) info.textContent = ''; });
  }

  const DEZ = (v, n = 0) => { const t = Number(v).toFixed(n); return EN ? t : t.replace('.', ','); };
  const werte = () => {
    const p = {};
    document.querySelectorAll('#sim-form [name]').forEach(e => { p[e.name] = e.type === 'checkbox' ? e.checked : parseFloat(e.value); });
    return p;
  };

  function los() {
    const p = werte();
    const erg = rechnen(p), st = erg.st, n = erg.n, proz = v => DEZ(100 * v / n, 0) + ' %';
    diagramm($('sim-t'), erg.pkt, [{feld: 't', name: T('innen'), farbe: '#b4552c'}, {feld: 'ta', name: T('außen'), farbe: '#8a7b6c', breite: 1.5}],
             '°C', p.soll_t, p.stunden, [{feld: 'k', name: T('Kühlung'), farbe: '#3c6e8f'}, {feld: 'hz', name: T('Heizung'), farbe: '#b4552c'}]);
    diagramm($('sim-rh'), erg.pkt, [{feld: 'rh', name: T('innen'), farbe: '#3c6e8f'}], '%', p.soll_rh, p.stunden,
             [{feld: 'b', name: T('Befeuchter'), farbe: '#4f7a3a'}, {feld: 'e', name: T('Entfeuchten'), farbe: '#b7861b'}]);
    const zeilen = [
      [T('Kompressorstarts'), st.starts + ' (' + DEZ(st.starts / p.stunden * 24, 0) + ' ' + T('je Tag') + ')'],
      [T('Kompressor läuft'), proz(st.lauf)], [T('Heizung läuft'), proz(st.heiz)],
      [T('Mittlere Temperatur'), DEZ(st.summeT / n, 1) + ' °C'], [T('Temperatur innerhalb ±1 K'), proz(st.bandT)],
      [T('Mittlere Feuchte'), DEZ(st.summeRh / n, 1) + ' %'], [T('Feuchte innerhalb ±5 %'), proz(st.bandRh)],
      [T('Wechsel Be-/Entfeuchten'), String(st.wechsel)], [T('Eis am Verdampfer am Ende'), DEZ(erg.eis, 1) + ' g/m³']];
    const tb = $('sim-ergebnis'); tb.textContent = '';
    for (const [a, b] of zeilen) { const tr = tb.insertRow(); tr.insertCell().textContent = a; tr.insertCell().textContent = b; }
  }

  const VORLAGEN = {
    gut: {erwaermung: 1.3, kaelte: 100}, einfach: {erwaermung: 2.4, kaelte: 71},
    sommer: {aussen: 28, schwankung: 5, aussen_rh: 60, soll_t: 14, soll_rh: 80},
    winter: {aussen: 3, schwankung: 2, aussen_rh: 85, soll_t: 16, soll_rh: 85},
    keller: {aussen: 12, schwankung: 1, aussen_rh: 75, soll_t: 12, soll_rh: 80}};
  document.addEventListener('click', ev => {
    const b = ev.target.closest('[data-vorlage]'); if (!b) return;
    ev.preventDefault();
    const v = VORLAGEN[b.dataset.vorlage];
    for (const k in v) { const e = document.querySelector(`#sim-form [name="${k}"]`); if (e) e.value = v[k]; }
    merken(); los();
  });
  // eingegebene Werte im Browser merken; Werte aus den Demo-Einstellungen (demo.js) gelten gleich
  const SIM_KEY = 'piager-demo-sim';
  function merken() {
    const w = {};
    document.querySelectorAll('#sim-form [name]').forEach(e => { w[e.name] = e.type === 'checkbox' ? e.checked : parseFloat(e.value); });
    try { localStorage.setItem(SIM_KEY, JSON.stringify(w)); } catch (e) { /* privat: nicht merken */ }
  }
  function laden() {
    let w;
    try { w = JSON.parse(localStorage.getItem(SIM_KEY) || 'null'); } catch (e) { w = null; }
    if (!w) return false;
    for (const k in w) {
      const e = document.querySelector(`#sim-form [name="${k}"]`); if (!e) continue;
      if (e.type === 'checkbox') { e.checked = !!w[k]; continue; }
      let v = parseFloat(w[k]); if (isNaN(v)) continue;
      if (e.min !== '') v = Math.max(parseFloat(e.min), v);
      if (e.max !== '') v = Math.min(parseFloat(e.max), v);
      e.value = v;
    }
    return w._quelle === 'einstellungen';
  }
  document.addEventListener('DOMContentLoaded', () => {
    const f = $('sim-form'); if (!f) return;
    const ausEinst = laden();
    const hinweis = $('sim-uebernommen');
    if (hinweis) hinweis.hidden = !ausEinst;
    f.addEventListener('submit', ev => { ev.preventDefault(); ev.stopImmediatePropagation(); merken(); los(); }, true);
    f.addEventListener('change', () => { merken(); los(); });
    let tippen; f.addEventListener('input', ev => {          // beim Tippen gleich neu rechnen
      if (ev.target.type === 'checkbox') return;
      clearTimeout(tippen); tippen = setTimeout(() => { if (ev.target.checkValidity()) { merken(); los(); } }, 400);
    });
    const zurueck = $('sim-zuruecksetzen');
    if (zurueck) zurueck.addEventListener('click', () => { try { localStorage.removeItem(SIM_KEY); } catch (e) { /* egal */ } location.reload(); });
    let warte; window.addEventListener('resize', () => { clearTimeout(warte); warte = setTimeout(los, 250); });
    los();
  });
  window.simRechnen = rechnen;
})();
