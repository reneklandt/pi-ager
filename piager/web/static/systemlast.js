// System → Gerät → Systemlast: CPU, RAM und Last als Verlauf, darunter die Prozesse mit der meisten Last.
// Aktualisiert sich nur, solange der Bereich „Gerät“ sichtbar und der Tab im Vordergrund ist.
(function () {
'use strict';
const karte = document.getElementById('systemlast'); if (!karte) return;
const canvas = document.getElementById('diagramm-last'), tip = karte.querySelector('.tooltip[data-fuer="diagramm-last"]');
const wahl = document.getElementById('last-zeitraum'), jetztBox = document.getElementById('last-jetzt');
const tbody = document.getElementById('prozesse'), info = document.getElementById('prozesse-info');
// Okabe-Ito: auch bei Farbschwäche unterscheidbar; die Legende nennt jede Linie
const SERIEN = [{feld: 'cpu', name: T('CPU'), farbe: '#D55E00'},
                {feld: 'ram', name: T('RAM'), farbe: '#0072B2'},
                {feld: 'last', name: T('Last'), farbe: '#009E73'}];
const R = {L: 46, R: 14, O: 10, U: 26};
const farbe = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const zahl = (v, n = 0) => v == null ? '–' : Number(v).toFixed(n).replace('.', DEZ);
const uhr = t => new Date(t * 1000).toLocaleTimeString(LOKAL, {hour: '2-digit', minute: '2-digit'});
const mb = kb => zahl(kb / 1024, 0) + ' MB';
const S = {daten: [], von: 0, bis: 1, hover: null, sort: 'cpu'};
let aus;
try { aus = new Set(JSON.parse(localStorage.getItem('piager-last-aus') || '[]')); } catch (e) { aus = new Set(); }

const sichtbar = () => karte.offsetParent !== null && !document.hidden;
// Verlauf und Prozesse einklappbar; der Zustand wird im Browser gemerkt, eingeklappt wird nichts abgefragt
const teile = {verlauf: document.getElementById('last-verlauf'), prozesse: document.getElementById('last-prozesse')};
const offen = k => !teile[k] || teile[k].open;
try {
  const gemerkt = JSON.parse(localStorage.getItem('piager-last-offen') || '{}');
  for (const k in teile) if (teile[k] && typeof gemerkt[k] === 'boolean') teile[k].open = gemerkt[k];
} catch (e) { /* privat */ }
for (const k in teile) if (teile[k]) teile[k].addEventListener('toggle', () => {
  try { localStorage.setItem('piager-last-offen', JSON.stringify({verlauf: offen('verlauf'), prozesse: offen('prozesse')})); } catch (e) { /* privat */ }
  if (teile[k].open) { if (k === 'verlauf') verlauf(); else prozesse(); }
});

function legende() {
  const box = karte.querySelector('.legende[data-fuer="diagramm-last"]');
  box.replaceChildren(...SERIEN.map(s => {
    const b = document.createElement('button'), i = document.createElement('i');
    b.type = 'button'; b.className = 'legende-knopf'; b.title = T('Ein-/ausblenden'); i.style.background = s.farbe;
    b.append(i, s.name);
    const setzen = () => { b.classList.toggle('aus', aus.has(s.feld)); b.setAttribute('aria-pressed', String(!aus.has(s.feld))); };
    setzen();
    b.addEventListener('click', () => {
      if (aus.has(s.feld)) aus.delete(s.feld); else aus.add(s.feld);
      try { localStorage.setItem('piager-last-aus', JSON.stringify([...aus])); } catch (e) { /* privat */ }
      setzen(); zeichnen();
    });
    return b;
  }));
}

function zeichnen() {
  if (!sichtbar() || !offen('verlauf') || canvas.offsetParent === null) return;
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight || 220;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const c = canvas.getContext('2d'); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
  c.font = '12px sans-serif';
  const serien = SERIEN.filter(s => !aus.has(s.feld));
  if (!S.daten.length || !serien.length) {
    c.fillStyle = farbe('--leise'); c.font = '16px sans-serif';
    c.fillText(T(S.daten.length ? 'Alle Linien ausgeblendet' : 'Noch keine Messwerte – die erste kommt nach 30 Sekunden'), R.L, h / 2);
    return;
  }
  // 0–100 %, die Last darf darüber gehen (dann wächst die Achse mit)
  let hi = 100;
  S.daten.forEach(d => serien.forEach(s => { if (d[s.feld] != null) hi = Math.max(hi, d[s.feld]); }));
  hi = Math.ceil(hi / 25) * 25;
  const x = t => R.L + (t - S.von) / Math.max(1, S.bis - S.von) * (w - R.L - R.R);
  const y = v => R.O + (1 - v / hi) * (h - R.O - R.U);
  c.lineWidth = 1;
  for (let v = 0; v <= hi; v += 25) {
    c.strokeStyle = farbe('--linie'); c.beginPath(); c.moveTo(R.L, y(v)); c.lineTo(w - R.R, y(v)); c.stroke();
    c.fillStyle = farbe('--leise'); c.fillText(v + ' %', 2, y(v) + 4);
  }
  const n = w < 520 ? 2 : 4;
  for (let i = 0; i <= n; i++) {
    const t = S.von + (S.bis - S.von) * i / n, txt = uhr(t), tw = c.measureText(txt).width;
    c.fillText(txt, Math.min(w - R.R - tw, Math.max(R.L, x(t) - tw / 2)), h - 6);
  }
  const luecke = 3 * 30;                                   // ab 90 s ohne Messung: Linie unterbrechen
  serien.forEach(s => {
    c.strokeStyle = s.farbe; c.lineWidth = 2; c.lineJoin = 'round'; c.beginPath();
    let vorher = null;
    S.daten.forEach(d => {
      const v = d[s.feld]; if (v == null) { vorher = null; return; }
      if (vorher === null || d.zeit - vorher > luecke) c.moveTo(x(d.zeit), y(v)); else c.lineTo(x(d.zeit), y(v));
      vorher = d.zeit;
    });
    c.stroke();
  });
  if (S.hover) {
    const d = S.hover, xx = x(d.zeit);
    c.strokeStyle = farbe('--leise'); c.lineWidth = 1; c.setLineDash([3, 3]);
    c.beginPath(); c.moveTo(xx, R.O); c.lineTo(xx, h - R.U); c.stroke(); c.setLineDash([]);
    serien.forEach(s => { if (d[s.feld] == null) return;
      c.fillStyle = s.farbe; c.strokeStyle = farbe('--karte'); c.lineWidth = 2;
      c.beginPath(); c.arc(xx, y(d[s.feld]), 4.5, 0, 2 * Math.PI); c.fill(); c.stroke(); });
  }
}

function naechster(t) {
  const d = S.daten; if (!d.length) return null;
  let best = d[0];
  for (const p of d) if (Math.abs(p.zeit - t) < Math.abs(best.zeit - t)) best = p;
  return Math.abs(best.zeit - t) <= Math.max(90, (S.bis - S.von) / 150) ? best : null;
}

function bewegen(ev) {
  const r = canvas.getBoundingClientRect(), px = ev.clientX - r.left;
  const t = S.von + (px - R.L) / (r.width - R.L - R.R) * (S.bis - S.von);
  S.hover = px < R.L || px > r.width - R.R ? null : naechster(t);
  zeichnen();
  if (!S.hover) { tip.hidden = true; return; }
  const kopf = document.createElement('b'); kopf.textContent = uhr(S.hover.zeit);
  const zeilen = [kopf, ...SERIEN.filter(s => !aus.has(s.feld)).map(s => {
    const el = document.createElement('div'), p = document.createElement('i'); p.style.background = s.farbe;
    el.append(p, `${s.name}: ${zahl(S.hover[s.feld], 1)} %`); return el; })];
  tip.replaceChildren(...zeilen); tip.hidden = false;
  const box = canvas.parentElement.getBoundingClientRect(), xx = ev.clientX - box.left;
  tip.style.left = Math.max(0, xx + 16 + tip.offsetWidth > box.width ? xx - 16 - tip.offsetWidth : xx + 16) + 'px';
  tip.style.top = '8px';
}
canvas.addEventListener('pointermove', bewegen);
canvas.addEventListener('pointerdown', bewegen);
canvas.addEventListener('pointerleave', () => { S.hover = null; tip.hidden = true; zeichnen(); });

function kachel(wert, text) {
  const d = document.createElement('div'), b = document.createElement('b'), s = document.createElement('span');
  b.textContent = wert; s.textContent = text; d.append(b, s); return d;
}

async function verlauf() {
  if (!sichtbar()) return;
  let j;
  const stunden = offen('verlauf') ? wahl.value : '0.25';     // eingeklappt: nur die aktuellen Werte
  try { j = await (await fetch('/api/systemlast?stunden=' + stunden, {cache: 'no-store'})).json(); } catch (e) { return; }
  S.daten = j.daten || []; S.bis = j.bis || Date.now() / 1000; S.von = j.von || S.bis - wahl.value * 3600;
  const a = j.aktuell;
  if (a) {
    const ram = a.ram_gesamt ? 100 * a.ram_belegt / a.ram_gesamt : null;
    const k = [kachel(zahl(a.cpu) + ' %', T('CPU')),
               kachel(zahl(ram) + ' %', T('RAM: {belegt} von {gesamt}', {belegt: mb(a.ram_belegt), gesamt: mb(a.ram_gesamt)})),
               kachel(a.last.map(v => zahl(v, 2)).join(' · '), T('Last 1 · 5 · 15 min ({n} Kerne)', {n: j.kerne}))];
    if (a.swap_gesamt) k.push(kachel(mb(a.swap_belegt), T('Auslagerung von {gesamt}', {gesamt: mb(a.swap_gesamt)})));
    jetztBox.replaceChildren(...k);
  }
  zeichnen();
}

let prozDaten = null;
function tabelle() {
  if (!prozDaten) return;
  const liste = [...prozDaten.prozesse].sort((a, b) => S.sort === 'ram' ? b.ram - a.ram : (b.cpu - a.cpu) || (b.ram - a.ram));
  tbody.replaceChildren(...liste.map(p => {
    const tr = document.createElement('tr');
    const zelle = (t, kl) => { const td = document.createElement('td'); td.textContent = t; if (kl) td.className = kl; return td; };
    const name = zelle(p.name);
    if (p.befehl && p.befehl !== p.name) { const s = document.createElement('div'); s.className = 'befehl'; s.textContent = p.befehl; name.append(s); }
    const ram = zelle(mb(p.ram), 'zahl'), anteil = document.createElement('span');
    anteil.className = 'breit-nur'; anteil.textContent = ' (' + zahl(p.ram_anteil, 1) + ' %)'; ram.append(anteil);
    tr.append(name, zelle(p.dienst || '–', 'breit-nur'), zelle(p.nutzer, 'breit-nur'), zelle(p.pid, 'zahl breit-nur'),
              zelle(zahl(p.cpu, 1) + ' %', 'zahl'), ram);
    return tr;
  }));
  info.textContent = T('{n} Prozesse, CPU-Anteil der letzten {s} s über alle Kerne', {n: prozDaten.anzahl, s: zahl(prozDaten.dauer, 0)});
}
// Klick auf CPU oder RAM sortiert danach
const kopf = karte.querySelectorAll('table.prozesse th');
[[4, 'cpu'], [5, 'ram']].forEach(([i, k]) => {
  const th = kopf[i]; if (!th) return;
  th.dataset.sort = k; th.title = T('Danach sortieren'); th.classList.toggle('sortiert', S.sort === k);
  th.addEventListener('click', () => { S.sort = k; kopf.forEach(x => x.classList.toggle('sortiert', x.dataset.sort === k)); tabelle(); });
});

async function prozesse() {
  if (!sichtbar() || !offen('prozesse')) return;
  try { prozDaten = await (await fetch('/api/prozesse?anzahl=12', {cache: 'no-store'})).json(); } catch (e) { return; }
  tabelle();
}

legende();
wahl.addEventListener('change', verlauf);
addEventListener('resize', zeichnen);
addEventListener('hashchange', () => setTimeout(() => { verlauf(); prozesse(); }, 50));
document.addEventListener('visibilitychange', () => { if (!document.hidden) { verlauf(); prozesse(); } });
verlauf(); prozesse();
setInterval(verlauf, 30000);
setInterval(prozesse, 10000);
})();
