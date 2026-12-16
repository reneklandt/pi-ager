// System: Fortschritt eines Updates/Auftrags anzeigen
'use strict';

// Bereiche (Gerät, Kalibrierung, Zubehör, Update) als Reiter; Anker wie #display oder #bluetooth öffnen ihren Bereich.
// Ohne JavaScript stehen alle Bereiche untereinander.
(function () {
  const nav = document.getElementById('system-nav'); if (!nav) return;
  const bereiche = [...document.querySelectorAll('.systembereich')];
  const links = [...nav.querySelectorAll('a[data-bereich]')];
  function zeigen() {
    const h = decodeURIComponent(location.hash.slice(1));
    const ziel = h ? document.getElementById(h) : null;
    const b = (ziel && ziel.closest('.systembereich')) || bereiche[0];
    bereiche.forEach(x => { x.hidden = x !== b; });
    links.forEach(a => a.classList.toggle('aktiv', a.dataset.bereich === b.id));
    if (ziel) { const d = ziel.closest('details'); if (d) d.open = true; }
    if (ziel && !links.some(a => a.getAttribute('href') === '#' + h)) ziel.scrollIntoView();
    else window.scrollTo(0, 0);
  }
  addEventListener('hashchange', zeigen);
  zeigen();
})();
(function () {
  const box = document.getElementById('update-status'); if (!box) return;
  const PHASEN = {pruefen: T('Prüfen'), sichern: T('Sichern'), auspacken: T('Auspacken'), umschalten: T('Umschalten'), laden: T('Laden'), display: T('Display'), fertig: T('Fertig'), fehler: T('Fehler')};
  const balken = document.getElementById('display-fortschritt');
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
        if (balken && s.fortschritt !== undefined) {         // Display-Firmware: Balken wie im Original
          balken.hidden = false;
          balken.querySelector('progress').value = s.fortschritt;
          balken.querySelector('span').textContent = s.text;
        }
        if (zuletzt && zuletzt !== s.phase && (s.phase === 'fertig' || s.phase === 'fehler')) setTimeout(() => location.reload(), 2500);
        zuletzt = s.phase;
      }
      if (j.laeuft || (s && s.ok === null)) setTimeout(abfragen, 2000);
    } catch (e) {               // Weboberfläche startet während des Updates neu
      if (++fehlschlaege < 90) setTimeout(abfragen, 2000);
    }
  }
  if (box.dataset.laeuft === '1' || location.hash === '#update' || location.hash === '#zubehoer') abfragen();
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

// Bluetooth: Suche anfordern und Liste live aktualisieren
(function () {
  const knopf = document.getElementById('bt-suchen'); if (!knopf) return;
  const tbody = document.querySelector('#bt-liste tbody'), stand = document.getElementById('bt-stand');
  const fehler = document.getElementById('bt-fehler');
  const ART = {mi: T('MiThermometer'), werk: T('Werksfirmware – erst flashen'), sonstig: T('anderes Gerät')};
  const zahl = x => (Math.round(x * 10) / 10).toFixed(1).replace('.', DEZ);
  const zelle = (inhalt, klasse) => { const td = document.createElement('td'); if (klasse) td.className = klasse; td.append(...[].concat(inhalt)); return td; };
  function zeile(g) {
    const tr = document.createElement('tr');
    const name = document.createElement('b'); name.textContent = g.name || '–';
    const art = document.createElement('span'); art.className = 'bt-art ' + g.art; art.textContent = ART[g.art] || g.art;
    const mac = document.createElement('code'); mac.textContent = g.mac;
    let werte = '–';
    if (g.temperatur != null) werte = `${zahl(g.temperatur)} °C · ${zahl(g.feuchte)} %` + (g.akku ? ' · ' + T('Akku') + ' ' + g.akku : '');
    let aktion = '';
    if (g.art === 'mi') {
      const f = document.createElement('form'); f.method = 'post'; f.action = '/system/bluetooth/uebernehmen';
      for (const [n, v] of [['csrf', CSRF], ['mac', g.mac], ['name', g.name || '']]) {
        const i = document.createElement('input'); i.type = 'hidden'; i.name = n; i.value = v; f.append(i);
      }
      const b = document.createElement('button'); b.className = 'klein'; b.textContent = T('Übernehmen'); f.append(b);
      aktion = f;
    }
    tr.append(zelle([name, ' ', art]), zelle(mac), zelle(werte), zelle((g.rssi ?? '–') + ' dBm'), zelle(aktion));
    return tr;
  }
  async function abfragen(bis) {
    let j;
    try { j = await (await fetch('/api/bluetooth', {cache: 'no-store'})).json(); } catch (e) { j = null; }
    if (j) {
      if ((j.geraete || []).length) tbody.replaceChildren(...j.geraete.map(zeile));
      fehler.hidden = !j.fehler; fehler.textContent = j.fehler || '';
      const rest = Math.max(0, Math.round(bis - Date.now() / 1000));
      stand.textContent = rest > 0 ? T('Suche läuft … noch {n} s', {n: rest}) : T('Suche beendet, {n} Geräte', {n: (j.geraete || []).length});
    }
    if (Date.now() / 1000 < bis + 3) setTimeout(() => abfragen(bis), 2000);
    else knopf.disabled = false;
  }
  knopf.addEventListener('click', async () => {
    knopf.disabled = true;
    const r = await sende('/system/bluetooth/suchen', {});
    if (!r || !r.ok) { knopf.disabled = false; meldung(T('Fehler'), true); return; }
    abfragen(Date.now() / 1000 + (r.dauer || 30));
  });
})();
