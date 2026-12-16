// Diagramme auf <canvas> ohne fremde Bibliotheken (der Pi-Ager läuft oft offline).
// - Linien lassen sich über die Legende aus- und einblenden (wird im Browser gemerkt)
// - Maus/Finger über einem Diagramm: Fadenkreuz und genaue Werte nur in diesem Diagramm
// - Schaltzustände je Gerät als eigene Spur wie im Original, mit exakten Schaltzeiten
(() => {   // gekapselt: die Handyseite laedt dieses Skript zusammen mit uebersicht.js
'use strict';
const GERAETE_BITS = ['kuehlen', 'heizung', 'befeuchter', 'entfeuchter', 'abluft', 'umluft', 'licht', 'uv'];
const SPUREN = [
  {geraet: 'kuehlen', name: T('Kühlung'), farbe: '#3c6e8f'}, {geraet: 'heizung', name: T('Heizung'), farbe: '#b4552c'},
  {geraet: 'befeuchter', name: T('Befeuchter'), farbe: '#4f7a3a'}, {geraet: 'entfeuchter', name: T('Entfeuchter'), farbe: '#b7861b'},
  {geraet: 'abluft', name: T('Abluft'), farbe: '#7a6a9a'}, {geraet: 'umluft', name: T('Umluft'), farbe: '#5f8f8a'},
  {geraet: 'licht', name: T('Licht'), farbe: '#c9a227'}, {geraet: 'uv', name: T('UV'), farbe: '#8a4fa0'}];
const SERIEN = {
  t: [{feld: 't', name: T('innen'), farbe: '#b4552c', einheit: '°C'},
      {feld: 't_aussen', name: T('außen'), farbe: '#8a7b6c', breite: 1.5, einheit: '°C'},
      {feld: 'soll_t', name: T('Soll'), farbe: '#b4552c', strich: true, breite: 1.5, einheit: '°C'}],
  rh: [{feld: 'rh', name: T('innen'), farbe: '#3c6e8f', einheit: '%'},
       {feld: 'rh_aussen', name: T('außen'), farbe: '#8a7b6c', breite: 1.5, einheit: '%'},
       {feld: 'soll_rh', name: T('Soll'), farbe: '#3c6e8f', strich: true, breite: 1.5, einheit: '%'}],
  // Temperatur (links, °C) und Feuchte (rechts, %) in einem Diagramm wie im Original
  trh: [{feld: 't', name: T('Temperatur innen'), farbe: '#b4552c', einheit: '°C', achse: 'l'},
        {feld: 'soll_t', name: T('Soll-Temperatur'), farbe: '#b4552c', strich: true, breite: 1.5, einheit: '°C', achse: 'l'},
        {feld: 't_aussen', name: T('Temperatur außen'), farbe: '#d9967a', breite: 1.5, einheit: '°C', achse: 'l'},
        {feld: 'rh', name: T('Feuchte innen'), farbe: '#3c6e8f', einheit: '%', achse: 'r'},
        {feld: 'soll_rh', name: T('Soll-Feuchte'), farbe: '#3c6e8f', strich: true, breite: 1.5, einheit: '%', achse: 'r'},
        {feld: 'rh_aussen', name: T('Feuchte außen'), farbe: '#8fb3c9', breite: 1.5, einheit: '%', achse: 'r'}],
  // Okabe-Ito-Farben: auch bei Farbschwäche unterscheidbar, Legende nennt jeden Fühler
  fl: [{feld: 'fleisch1', name: T('Fühler 1'), farbe: '#D55E00', einheit: '°C'},
       {feld: 'fleisch2', name: T('Fühler 2'), farbe: '#0072B2', einheit: '°C'},
       {feld: 'fleisch3', name: T('Fühler 3'), farbe: '#009E73', einheit: '°C'},
       {feld: 'fleisch4', name: T('Fühler 4'), farbe: '#CC79A7', einheit: '°C'},
       {feld: 't', name: T('Schrank'), farbe: '#8a7b6c', breite: 1.5, einheit: '°C'}],
  wa: [{feld: 'waage1', name: T('Waage 1'), farbe: '#D55E00', einheit: 'g'},
       {feld: 'waage2', name: T('Waage 2'), farbe: '#0072B2', einheit: 'g'}]};
const RAND = {L: 88, R: 14, O: 10, U: 26};   // links Platz fuer Spurnamen, alle Diagramme gleich ausgerichtet
const farbe = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const zahl = (v, n = 1) => v == null ? '–' : Number(v).toFixed(n).replace('.', DEZ);
const uhr = t => new Date(t * 1000).toLocaleTimeString(LOKAL, {hour: '2-digit', minute: '2-digit'});
const datumUhr = t => new Date(t * 1000).toLocaleString(LOKAL, {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
const dauerText = s => s < 3600 ? Math.round(s / 60) + ' min' : zahl(s / 3600, 1) + ' h';

let ausgeblendet;
try { ausgeblendet = new Set(JSON.parse(localStorage.getItem('piager-ausgeblendet') || '[]')); } catch (e) { ausgeblendet = new Set(); }
const merken = () => { try { localStorage.setItem('piager-ausgeblendet', JSON.stringify([...ausgeblendet])); } catch (e) { /* privat */ } };

const D = {daten: [], von: 0, bis: 1, intervalle: {}, diagramme: [], hoverZeit: null, hoverId: null};   // hoverId: nur dieses Diagramm zeigt Fadenkreuz/Werte

// Ein-Intervalle je Gerät aus den (ungedünnten) Schaltwechseln
function intervalle(schaltungen, bis) {
  const aus = {};
  GERAETE_BITS.forEach((g, bit) => {
    const liste = []; let start = null;
    schaltungen.forEach(([zeit, maske]) => {
      const an = !!(maske & (1 << bit));
      if (an && start === null) start = zeit;
      if (!an && start !== null) { liste.push([start, zeit]); start = null; }
    });
    if (start !== null) liste.push([start, bis, true]);   // läuft noch
    aus[g] = liste;
  });
  return aus;
}

function zustandBei(g, t) {
  const liste = D.intervalle[g] || [];
  for (let i = 0; i < liste.length; i++) {
    const [a, b, offen] = liste[i];
    if (t >= a && t <= b) return {an: true, von: a, bis: b, offen};
    if (a > t) return {an: false, von: i ? liste[i - 1][1] : D.von, bis: a};
  }
  return {an: false, von: liste.length ? liste[liste.length - 1][1] : D.von, bis: D.bis, offen: true};
}

function naechster(t) {
  const d = D.daten; if (!d.length) return null;
  let lo = 0, hi = d.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (d[m].zeit < t) lo = m; else hi = m; }
  const n = Math.abs(d[lo].zeit - t) <= Math.abs(d[hi].zeit - t) ? d[lo] : d[hi];
  return Math.abs(n.zeit - t) <= Math.max(300, (D.bis - D.von) / 150) ? n : null;   // in Datenluecken nichts anzeigen
}

function vorbereiten(canvas, hoehe) {
  if (hoehe) canvas.style.height = hoehe + 'px';
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight || 300;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const c = canvas.getContext('2d'); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
  return {c, w, h};
}
const xVon = (w, t) => RAND.L + (t - D.von) / Math.max(1, D.bis - D.von) * (w - RAND.L - RAND.R);
const zeitVon = (w, x) => D.von + (x - RAND.L) / (w - RAND.L - RAND.R) * (D.bis - D.von);

function zeitachse(c, w, h) {
  c.fillStyle = farbe('--leise'); c.font = '12px sans-serif';
  const dauer = D.bis - D.von;
  const n = w < 520 ? 2 : 4;
  for (let i = 0; i <= n; i++) {
    const t = D.von + dauer * i / n, txt = dauer > 2 * 86400 ? datumUhr(t) : uhr(t), tw = c.measureText(txt).width;
    c.fillText(txt, Math.min(w - RAND.R - tw, Math.max(RAND.L, xVon(w, t) - tw / 2)), h - 6);
  }
}

function fadenkreuz(dg, c, w, oben, unten) {
  if (D.hoverZeit == null || D.hoverId !== dg.id) return;
  const x = xVon(w, D.hoverZeit);
  c.strokeStyle = farbe('--leise'); c.lineWidth = 1; c.setLineDash([3, 3]);
  c.beginPath(); c.moveTo(x, oben); c.lineTo(x, unten); c.stroke(); c.setLineDash([]);
}

function skala(werte, h) {
  let lo = Math.min(...werte), hi = Math.max(...werte);
  const r = Math.max(0.5, (hi - lo) * 0.1); lo -= r; hi += r;
  const grob = Math.pow(10, Math.floor(Math.log10((hi - lo) / 4)));
  const st = [1, 2, 5, 10].map(f => f * grob).find(s => (hi - lo) / s <= 6) || grob * 10;
  return {lo, hi, st, y: v => RAND.O + (1 - (v - lo) / (hi - lo)) * (h - RAND.O - RAND.U)};
}

function zeichneLinien(dg) {
  const {c, w, h} = vorbereiten(dg.canvas);
  const serien = dg.serien.filter(s => !ausgeblendet.has(dg.id + ':' + s.feld));
  const achsen = {};                      // l (links) und bei Bedarf r (rechts), je mit eigener Skala
  serien.forEach(s => { const a = s.achse || 'l'; (achsen[a] = achsen[a] || []);
    D.daten.forEach(d => { if (d[s.feld] != null) achsen[a].push(d[s.feld]); }); });
  Object.keys(achsen).forEach(a => { if (!achsen[a].length) delete achsen[a]; });
  if (!Object.keys(achsen).length) {
    c.fillStyle = farbe('--leise'); c.font = '16px sans-serif';
    c.fillText(T(D.daten.length && serien.length ? 'Alle Linien ausgeblendet' : 'Noch keine Messwerte'), RAND.L, h / 2); return;
  }
  const sk = {};
  for (const a in achsen) sk[a] = skala(achsen[a], h);
  c.lineWidth = 1; c.font = '12px sans-serif';
  // Gitter nur zur ersten Achse, damit es ruhig bleibt; Beschriftung je Achse in der Farbe der Hauptlinie
  const erste = sk.l ? 'l' : 'r';
  for (const a in sk) {
    const {lo, hi, st, y} = sk[a];
    const einheit = (dg.serien.find(s => (s.achse || 'l') === a) || {}).einheit || '';
    const zwei = !!(sk.l && sk.r);
    c.fillStyle = zwei ? (dg.serien.find(s => (s.achse || 'l') === a) || {}).farbe : farbe('--leise');
    for (let v = Math.ceil(lo / st) * st; v <= hi; v += st) {
      if (a === erste) { c.strokeStyle = farbe('--linie'); c.beginPath(); c.moveTo(RAND.L, y(v)); c.lineTo(w - RAND.R, y(v)); c.stroke(); }
      const txt = zahl(v, st < 1 ? 1 : 0) + ' ' + einheit;
      c.fillText(txt, a === 'l' ? 2 : w - c.measureText(txt).width - 2, y(v) + 4);
    }
  }
  zeitachse(c, w, h);
  serien.forEach(s => {
    const y = (sk[s.achse || 'l'] || {}).y; if (!y) return;
    c.strokeStyle = s.farbe; c.globalAlpha = s.strich ? 0.6 : 1; c.lineWidth = s.breite || 2; c.setLineDash(s.strich ? [6, 5] : []);
    c.beginPath(); let an = false;
    D.daten.forEach(d => { const v = d[s.feld]; if (v == null) { an = false; return; }
      const xx = xVon(w, d.zeit); if (!an) { c.moveTo(xx, y(v)); an = true; } else c.lineTo(xx, y(v)); });
    c.stroke();
  });
  c.setLineDash([]); c.globalAlpha = 1;
  fadenkreuz(dg, c, w, RAND.O, h - RAND.U);
  if (D.hoverZeit != null && D.hoverId === dg.id) {
    const d = naechster(D.hoverZeit);
    if (d) serien.forEach(s => { const y = (sk[s.achse || 'l'] || {}).y; if (!y || d[s.feld] == null) return;
      c.fillStyle = s.farbe; c.strokeStyle = farbe('--karte'); c.lineWidth = 2;
      c.beginPath(); c.arc(xVon(w, d.zeit), y(d[s.feld]), 4.5, 0, 2 * Math.PI); c.fill(); c.stroke(); });
  }
}

const SPUR_H = 30;
function zeichneSpuren(dg) {
  const spuren = SPUREN.filter(s => !ausgeblendet.has(dg.id + ':' + s.geraet));
  const {c, w, h} = vorbereiten(dg.canvas, Math.max(1, spuren.length) * SPUR_H + RAND.U + 6);
  if (!spuren.length) { c.fillStyle = farbe('--leise'); c.font = '16px sans-serif'; c.fillText(T('Alle Spuren ausgeblendet'), RAND.L, 20); return; }
  c.font = '12px sans-serif';
  spuren.forEach((s, i) => {
    const oben = 4 + i * SPUR_H, an = oben + 5, aus = oben + SPUR_H - 7;
    c.strokeStyle = farbe('--linie'); c.lineWidth = 1;
    c.beginPath(); c.moveTo(RAND.L, aus + 0.5); c.lineTo(w - RAND.R, aus + 0.5); c.stroke();
    c.fillStyle = farbe('--text'); c.fillText(s.name, 2, oben + SPUR_H / 2 + 3);
    // Ein-Phasen gefüllt, Kante als Stufenlinie wie im Original
    c.fillStyle = s.farbe + '55'; c.strokeStyle = s.farbe; c.lineWidth = 1.5;
    c.beginPath(); c.moveTo(RAND.L, aus);
    (D.intervalle[s.geraet] || []).forEach(([a, b]) => {
      const xa = xVon(w, Math.max(a, D.von)), xb = Math.max(xa + 1, xVon(w, Math.min(b, D.bis)));
      c.fillRect(xa, an, xb - xa, aus - an);
      c.lineTo(xa, aus); c.lineTo(xa, an); c.lineTo(xb, an); c.lineTo(xb, aus);
    });
    c.lineTo(w - RAND.R, aus); c.stroke();
  });
  zeitachse(c, w, h);
  fadenkreuz(dg, c, w, 0, h - RAND.U);
}

function tooltip(dg, ev) {
  const tip = dg.tip; if (!tip) return;
  if (D.hoverZeit == null) { tip.hidden = true; return; }
  const zeilen = [];
  const kopf = document.createElement('b'); kopf.textContent = datumUhr(D.hoverZeit); zeilen.push(kopf);
  if (dg.art === 'spuren') {
    SPUREN.filter(s => !ausgeblendet.has(dg.id + ':' + s.geraet)).forEach(s => {
      const z = zustandBei(s.geraet, D.hoverZeit), el = document.createElement('div');
      const punkt = document.createElement('i'); punkt.style.background = z.an ? s.farbe : 'transparent'; punkt.style.borderColor = s.farbe;
      const ende = z.offen ? T('jetzt') : uhr(z.bis);
      el.append(punkt, `${s.name}: ${T(z.an ? 'ein' : 'aus')} ${uhr(z.von)}–${ende} (${dauerText(z.bis - z.von)})`);
      zeilen.push(el);
    });
  } else {
    const d = naechster(D.hoverZeit);
    dg.serien.filter(s => !ausgeblendet.has(dg.id + ':' + s.feld)).forEach(s => {
      const el = document.createElement('div'), punkt = document.createElement('i'); punkt.style.background = s.farbe;
      el.append(punkt, `${s.name}: ${d && d[s.feld] != null ? zahl(d[s.feld], s.einheit === '%' ? 1 : 2) + ' ' + s.einheit : T('keine Messwerte')}`); zeilen.push(el);
    });
    const laufen = SPUREN.filter(s => zustandBei(s.geraet, D.hoverZeit).an).map(s => s.name);
    const el = document.createElement('div'); el.className = 'leise'; el.textContent = T('läuft: {was}', {was: laufen.join(', ') || T('nichts')}); zeilen.push(el);
  }
  tip.replaceChildren(...zeilen); tip.hidden = false;
  const box = dg.canvas.parentElement.getBoundingClientRect(), cb = dg.canvas.getBoundingClientRect();
  const x = ev.clientX - box.left, links = x + 16 + tip.offsetWidth > box.width ? x - 16 - tip.offsetWidth : x + 16;
  tip.style.left = Math.max(0, links) + 'px'; tip.style.top = (cb.top - box.top + 8) + 'px';
}

function alleZeichnen() {
  const sichtbar = D.diagramme.filter(d => d.canvas.offsetParent !== null);    // ausgeblendete Ansicht nicht zeichnen
  RAND.L = sichtbar.some(d => d.art === 'spuren') ? 88 : 52;
  RAND.R = sichtbar.some(d => d.serien && d.serien.some(s => s.achse === 'r')) ? 50 : 14;   // Platz für die %-Achse
  sichtbar.forEach(dg => dg.art === 'spuren' ? zeichneSpuren(dg) : zeichneLinien(dg)); }

function legende(dg) {
  const box = document.querySelector(`.legende[data-fuer="${dg.id}"]`); if (!box) return;
  const eintraege = dg.art === 'spuren' ? SPUREN.map(s => ({key: s.geraet, name: s.name, farbe: s.farbe}))
                                         : dg.serien.map(s => ({key: s.feld, name: s.name, farbe: s.farbe, strich: s.strich}));
  box.replaceChildren(...eintraege.map(e => {
    const b = document.createElement('button'), i = document.createElement('i');
    b.type = 'button'; b.className = 'legende-knopf'; i.style.background = e.farbe; if (e.strich) i.classList.add('strich');
    b.append(i, e.name); b.title = T('Ein-/ausblenden');
    const k = dg.id + ':' + e.key;
    b.classList.toggle('aus', ausgeblendet.has(k)); b.setAttribute('aria-pressed', String(!ausgeblendet.has(k)));
    b.addEventListener('click', () => {
      if (ausgeblendet.has(k)) ausgeblendet.delete(k); else ausgeblendet.add(k);
      merken(); b.classList.toggle('aus', ausgeblendet.has(k)); b.setAttribute('aria-pressed', String(!ausgeblendet.has(k)));
      alleZeichnen();
    });
    return b;
  }));
}

function anmelden(id, art, serien) {
  const canvas = document.getElementById(id); if (!canvas) return;
  let dg = D.diagramme.find(x => x.id === id);
  if (dg) return;
  dg = {id, art, serien, canvas, tip: canvas.parentElement.querySelector(`.tooltip[data-fuer="${id}"]`)};
  D.diagramme.push(dg); legende(dg);
  const bewegen = ev => {
    const r = canvas.getBoundingClientRect(), x = ev.clientX - r.left;
    D.hoverZeit = (x < RAND.L || x > r.width - RAND.R) ? null : zeitVon(r.width, x);
    D.hoverId = D.hoverZeit == null ? null : id;
    alleZeichnen(); D.diagramme.forEach(o => { if (o.tip) o.tip.hidden = true; }); tooltip(dg, ev);
  };
  canvas.addEventListener('pointermove', bewegen);
  canvas.addEventListener('pointerdown', bewegen);
  canvas.addEventListener('pointerleave', () => { if (D.hoverId !== id) return; D.hoverZeit = null; D.hoverId = null; alleZeichnen(); if (dg.tip) dg.tip.hidden = true; });
}

// zeitraum: {stunden, bis (Unixzeit oder null = jetzt)}; ids: {trh, t, rh, spuren, fl, wa}
async function zeichneVerlauf(zeitraum, ids) {
  let r;
  const q = 'stunden=' + zeitraum.stunden + (zeitraum.bis ? '&bis=' + Math.round(zeitraum.bis) : '');
  try { r = await (await fetch('/api/verlauf?' + q)).json(); } catch (e) { return null; }
  D.daten = r.daten || []; D.bis = r.bis || (Date.now() / 1000); D.von = r.von || (D.bis - zeitraum.stunden * 3600);
  D.intervalle = intervalle(r.schaltungen || [], D.bis);
  if (ids.trh) anmelden(ids.trh, 'linien', SERIEN.trh);
  if (ids.t) anmelden(ids.t, 'linien', SERIEN.t);
  if (ids.rh) anmelden(ids.rh, 'linien', SERIEN.rh);
  if (ids.spuren) anmelden(ids.spuren, 'spuren', null);
  // Fuehler und Waagen: nur, was im Zeitraum Werte hat (nicht angeschlossene erscheinen nicht in der Legende)
  const belegt = serien => serien.filter(s => s.feld === 't' || D.daten.some(d => d[s.feld] != null));
  if (ids.fl) anmelden(ids.fl, 'linien', belegt(SERIEN.fl));
  if (ids.wa) anmelden(ids.wa, 'linien', belegt(SERIEN.wa));
  alleZeichnen();
  return {von: D.von, bis: D.bis};
}
window.diagrammeNeuZeichnen = alleZeichnen;
window.zeichneVerlauf = zeichneVerlauf;
})();
