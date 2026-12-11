// Schlankes Liniendiagramm auf <canvas> ohne fremde Bibliotheken (der Pi-Ager läuft oft offline)
'use strict';
const BIT = {kuehlen: 0, heizung: 1, befeuchter: 2, entfeuchter: 3, abluft: 4};
const farbe = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

function linien(canvas, daten, serien, streifen, einheit) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight || 300;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const c = canvas.getContext('2d'); c.scale(dpr, dpr); c.clearRect(0, 0, w, h);
  const L = 48, R = 12, O = 10, U = 46, sh = 6;
  const werte = []; serien.forEach(s => daten.forEach(d => { if (d[s.feld] != null) werte.push(d[s.feld]); }));
  if (!daten.length || !werte.length) { c.fillStyle = farbe('--leise'); c.font = '16px sans-serif'; c.fillText('Noch keine Messwerte', L, h / 2); return; }
  let lo = Math.min(...werte), hi = Math.max(...werte);
  const rand = Math.max(0.5, (hi - lo) * 0.1); lo -= rand; hi += rand;
  const t0 = daten[0].zeit, t1 = daten[daten.length - 1].zeit || t0 + 1;
  const x = t => L + (t - t0) / Math.max(1, t1 - t0) * (w - L - R);
  const y = v => O + (1 - (v - lo) / (hi - lo)) * (h - O - U);
  c.strokeStyle = farbe('--linie'); c.fillStyle = farbe('--leise'); c.font = '13px sans-serif'; c.lineWidth = 1;
  const schritt = Math.pow(10, Math.floor(Math.log10((hi - lo) / 4)));
  const st = [1, 2, 5, 10].map(f => f * schritt).find(s => (hi - lo) / s <= 6) || schritt * 10;
  for (let v = Math.ceil(lo / st) * st; v <= hi; v += st) {
    c.beginPath(); c.moveTo(L, y(v)); c.lineTo(w - R, y(v)); c.stroke();
    c.fillText(v.toFixed(st < 1 ? 1 : 0).replace('.', ',') + einheit, 2, y(v) + 4);
  }
  const dauer = t1 - t0;
  for (let i = 0; i <= 4; i++) {
    const t = t0 + dauer * i / 4, d = new Date(t * 1000);
    const txt = dauer > 2 * 86400 ? d.toLocaleDateString('de-DE', {day: '2-digit', month: '2-digit'}) + ' ' + d.toLocaleTimeString('de-DE', {hour: '2-digit', minute: '2-digit'})
                                  : d.toLocaleTimeString('de-DE', {hour: '2-digit', minute: '2-digit'});
    c.fillText(txt, Math.min(w - R - c.measureText(txt).width, Math.max(L, x(t) - c.measureText(txt).width / 2)), h - 4);
  }
  // Gerätestreifen
  streifen.forEach((s, i) => {
    c.fillStyle = s.farbe; const yy = h - U + 8 + i * (sh + 2);
    daten.forEach((d, j) => { if (d.relais & (1 << BIT[s.geraet])) { const xa = x(d.zeit), xb = j + 1 < daten.length ? x(daten[j + 1].zeit) : xa + 1; c.fillRect(xa, yy, Math.max(1, xb - xa), sh); } });
  });
  serien.forEach(s => {
    c.strokeStyle = s.farbe; c.lineWidth = s.breite || 2; c.setLineDash(s.strich ? [6, 5] : []);
    c.beginPath(); let an = false;
    daten.forEach(d => { const v = d[s.feld]; if (v == null) { an = false; return; } if (!an) { c.moveTo(x(d.zeit), y(v)); an = true; } else c.lineTo(x(d.zeit), y(v)); });
    c.stroke();
  });
  c.setLineDash([]);
}

async function zeichneVerlauf(stunden, idT, idRH) {
  const r = await (await fetch('/api/verlauf?stunden=' + stunden)).json();
  const d = r.daten || [];
  if (idT) linien(document.getElementById(idT), d, [
      {feld: 'soll_t', farbe: '#b4552c88', strich: true, breite: 1.5},
      {feld: 't_aussen', farbe: '#8a7b6c', breite: 1.5}, {feld: 't', farbe: '#b4552c'}],
    [{geraet: 'kuehlen', farbe: '#3c6e8f99'}, {geraet: 'heizung', farbe: '#b4552c99'}], ' °');
  if (idRH) linien(document.getElementById(idRH), d, [
      {feld: 'soll_rh', farbe: '#3c6e8f88', strich: true, breite: 1.5},
      {feld: 'rh_aussen', farbe: '#8a7b6c', breite: 1.5}, {feld: 'rh', farbe: '#3c6e8f'}],
    [{geraet: 'befeuchter', farbe: '#4f7a3a99'}, {geraet: 'entfeuchter', farbe: '#b7861b99'}], ' %');
}
window.zeichneVerlauf = zeichneVerlauf;
