// System: Fortschritt eines Updates/Auftrags anzeigen
'use strict';
(function () {
  const box = document.getElementById('update-status'); if (!box) return;
  const PHASEN = {pruefen: T('Prüfen'), sichern: T('Sichern'), auspacken: T('Auspacken'), umschalten: T('Umschalten'), laden: T('Laden'), fertig: T('Fertig'), fehler: T('Fehler')};
  let zuletzt = null, fehlschlaege = 0;
  async function abfragen() {
    try {
      const r = await fetch('/system/update/status', {cache: 'no-store'});
      if (!r.ok) throw new Error(r.status);
      const j = await r.json(); fehlschlaege = 0;
      const s = j.status;
      if (s) {
        box.hidden = false; box.className = 'hinweis' + (s.ok === false ? ' fehler' : '');
        const b = document.createElement('b'); b.textContent = (PHASEN[s.phase] || s.phase) + ': ';
        const t = document.createElement('span'); t.textContent = s.text;
        box.replaceChildren(b, t);
        if (zuletzt && zuletzt !== s.phase && (s.phase === 'fertig' || s.phase === 'fehler')) setTimeout(() => location.reload(), 2500);
        zuletzt = s.phase;
      }
      if (j.laeuft || (s && s.ok === null)) setTimeout(abfragen, 2000);
    } catch (e) {               // Weboberfläche startet während des Updates neu
      if (++fehlschlaege < 90) setTimeout(abfragen, 2000);
    }
  }
  if (box.dataset.laeuft === '1' || location.hash === '#update') abfragen();
})();

// Schrank-Kalibrierung: Protokoll und Status live, bei neuer Stufe/Pause/Ende Seite neu laden
(function () {
  const karte = document.getElementById('kalibrierung'); if (!karte) return;
  const stand = karte.dataset.stand;
  const zeitText = t => new Date(t * 1000).toLocaleString(LOKAL, {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}).replace(',', '');
  async function abfragen() {
    let sk;
    try { sk = ((await (await fetch('/api/zustand', {cache: 'no-store'})).json()) || {}).schrankkalibrierung || {}; }
    catch (e) { setTimeout(abfragen, 30000); return; }
    const neu = `${sk.aktiv ? 'True' : 'False'}|${sk.pausiert ? 'True' : (sk.aktiv ? 'False' : '')}|${(sk.fertige || []).length}|${sk.phase || ''}`;
    if (sk.aktiv !== undefined && neu !== stand && !(stand.startsWith('False') && !sk.aktiv) && !(stand === '||0|' && !sk.aktiv)) { location.reload(); return; }
    const seit = karte.querySelector('[data-kal="seit"]'); if (seit && sk.seit_min != null) seit.textContent = sk.seit_min;
    const ph = karte.querySelector('[data-kal="phase"]');
    if (ph && sk.phase_name) ph.textContent = `${sk.phase_name} ${String(sk.ziel).replace('.', DEZ)} °C` + (sk.takte ? ' · ' + T('Takte {n}', {n: sk.takte}) : '');
    const ol = document.getElementById('kal-protokoll');
    if (ol && sk.protokoll) {
      ol.replaceChildren(...sk.protokoll.slice().reverse().map(e => {
        const li = document.createElement('li'), z = document.createElement('span');
        z.className = 'leise'; z.textContent = zeitText(e.zeit); li.append(z, ' ' + e.text); return li;
      }));
      const sum = ol.parentElement.querySelector('summary');
      if (sum) sum.textContent = T('Protokoll ({n} Einträge, neueste oben)', {n: sk.protokoll_alle});
    }
    setTimeout(abfragen, sk.aktiv ? 15000 : 10000);   // auch ohne Lauf: Start per Knopf erkennen
  }
  setTimeout(abfragen, 5000);
})();
