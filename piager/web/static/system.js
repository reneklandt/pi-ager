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
  // auf Einstellungsseiten (Display-Firmware) gibt es keinen Update-Kasten: unsichtbaren Platzhalter nehmen
  const box = document.getElementById('update-status') || document.createElement('div');
  if (!document.getElementById('update-status') && !document.getElementById('display-fortschritt')) return;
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
  const fwLaeuft = document.getElementById('display-fortschritt') && !document.getElementById('display-fortschritt').hidden;
  if (box.dataset.laeuft === '1' || fwLaeuft || ['#update', '#sicherung', '#zubehoer', '#display'].includes(location.hash)) abfragen();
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
      const w = document.createElement('input'); w.type = 'hidden'; w.name = 'weiter'; w.value = location.pathname + '#bluetooth'; f.append(w);
      const b = document.createElement('button'); b.className = 'klein'; b.textContent = T('Übernehmen'); f.append(b);
      aktion = f;
    }
    let werkzeug = '';
    if (g.art === 'mi' || g.art === 'werk') {
      werkzeug = document.createElement('button'); werkzeug.type = 'button'; werkzeug.className = 'klein';
      werkzeug.dataset.miOeffnen = g.mac; werkzeug.dataset.name = g.name || ''; werkzeug.textContent = T('Firmware und Einstellung');
    }
    tr.append(zelle([name, ' ', art]), zelle(mac), zelle(werte), zelle((g.rssi ?? '–') + ' dBm'), zelle([aktion, ' ', werkzeug].filter(x => x !== ''), 'bt-aktionen'));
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

// MiThermometer: prüfen, Werbeformat einstellen, Firmware aktualisieren (läuft im Bluetooth-Dienst des Pi)
(function () {
  const box = document.getElementById('mi-werkzeug'); if (!box) return;
  const $ = s => box.querySelector(s);
  const fort = $('#mi-fortschritt'), info = $('#mi-info');
  let mac = null, timer = null;
  function zeigen(s) {
    $('#mi-text').textContent = T(s.text || '');
    $('#mi-text').className = s.ok === false ? 'fehlertext' : '';
    fort.hidden = s.fortschritt == null;
    if (s.fortschritt != null) { fort.querySelector('progress').value = s.fortschritt; fort.querySelector('span').textContent = s.fortschritt + ' %'; }
    const i = s.info || null;
    info.hidden = !(i && i.version);
    if (i && i.version) {
      info.querySelector('[data-mi-feld=firmware]').textContent = 'pvvx ' + i.version + (i.aktuell ? ' – ' + T('aktuell') : (i.update_moeglich ? ' – ' + T('Update auf {v} möglich', {v: i.firmware_neu}) : ''));
      info.querySelector('[data-mi-feld=hardware]').textContent = i.hardware || '–';
      info.querySelector('[data-mi-feld=werbeformat]').textContent = (i.werbeformat || '–') + (i.werbeformat_ok ? ' ✓' : ' – ' + T('für den Pi-Ager besser pvvx (custom)'));
    }
    if (i && i.werksfirmware) $('#mi-text').textContent = T('Xiaomi-Werksfirmware: einmalig mit dem Browser-Flasher flashen (Anleitung unten), danach geht alles hier.');
    box.querySelector('[data-mi=einstellen]').hidden = !(i && i.pvvx && i.werbeformat_ok === false);
    box.querySelector('[data-mi=flashen]').hidden = !(i && i.update_moeglich);
    box.querySelector('[data-mi=flashen]').textContent = T('Firmware auf {v} aktualisieren', {v: (i && i.firmware_neu) || '5.9'});
    box.querySelectorAll('[data-mi]').forEach(b => { b.disabled = !!s.laeuft; });
  }
  async function abfragen() {
    clearTimeout(timer);
    let s = null;
    try { s = await (await fetch('/api/mi_status', {cache: 'no-store'})).json(); } catch (e) { /* kurz weg */ }
    if (s && s.mac === mac) zeigen(s);
    if (!s || s.laeuft) timer = setTimeout(abfragen, 1000);
  }
  async function auftrag(a) {
    if (!mac) return;
    if (a === 'flashen' && !confirm(T('Firmware jetzt übertragen? Das dauert einige Minuten. Den Sensor dabei nahe am Pi lassen und die Batterie nicht herausnehmen.'))) return;
    zeigen({text: T('Wird gestartet …'), laeuft: true});
    const r = await sende('/sensoren/mi/' + a, {mac});
    if (!r || !r.ok) { zeigen({text: (r && r.fehler) || T('Fehler'), ok: false}); return; }
    abfragen();
  }
  document.addEventListener('click', ev => {
    const o = ev.target.closest('[data-mi-oeffnen]');
    if (o) {
      mac = o.dataset.miOeffnen; box.hidden = false;
      $('#mi-name').textContent = o.dataset.name || ''; $('#mi-mac').textContent = mac;
      info.hidden = true; auftrag('pruefen'); box.scrollIntoView({block: 'nearest', behavior: 'smooth'});
      return;
    }
    const k = ev.target.closest('[data-mi]');
    if (k && box.contains(k)) auftrag(k.dataset.mi);
  });
  fetch('/api/mi_status', {cache: 'no-store'}).then(r => r.json()).then(s => {     // laufender Auftrag nach Neuladen
    if (s && s.mac && (s.laeuft || Date.now() / 1000 - s.zeit < 600)) {
      mac = s.mac; box.hidden = false; $('#mi-mac').textContent = mac; zeigen(s); if (s.laeuft) abfragen();
    }
  }).catch(() => {});
})();

// Webcam suchen (Einstellungen → MQTT, Webcam, Display): „Übernehmen“ füllt die Felder oben, gespeichert wird mit „Speichern“
(function () {
  const knopf = document.getElementById('kamera-suchen'); if (!knopf) return;
  const tabelle = document.getElementById('kamera-liste'), leer = document.getElementById('kamera-leer');
  const ARTEN = {usb: T('USB-Webcam'), picam: T('Kameramodul')};
  function setzen(name, wert) {
    const f = document.querySelector('form [name="' + name + '"]'); if (!f) return;
    if (f.type === 'checkbox') f.checked = !!wert; else f.value = wert;
    f.dispatchEvent(new Event('change', {bubbles: true}));
  }
  knopf.addEventListener('click', async () => {
    knopf.disabled = true; knopf.textContent = T('Suche läuft …');
    let liste = [];
    try { liste = (await (await fetch('/api/kameras', {cache: 'no-store'})).json()).kameras || []; } catch (e) { /* leer lassen */ }
    knopf.disabled = false; knopf.textContent = T('Erneut suchen');
    const tb = tabelle.querySelector('tbody'); tb.replaceChildren();
    for (const k of liste) {
      const tr = document.createElement('tr');
      const b = document.createElement('button'); b.type = 'button'; b.className = 'klein'; b.textContent = T('Übernehmen');
      b.addEventListener('click', () => {
        setzen('webcam_aktiv', true); setzen('webcam_art', k.art); setzen('webcam_geraet', k.geraet);
        meldung(T('Eingetragen – zum Übernehmen oben speichern.'));
        document.querySelector('form [name="webcam_art"]').scrollIntoView({block: 'center', behavior: 'smooth'});
      });
      for (const t of [k.name, ARTEN[k.art] || k.art, k.geraet]) { const td = document.createElement('td'); td.textContent = t; tr.append(td); }
      const td = document.createElement('td'); td.append(b); tr.append(td); tb.append(tr);
    }
    tabelle.hidden = !liste.length; leer.hidden = !!liste.length;
  });
})();

// WLAN-Einrichtung (Einstellungen → WLAN): Ändern läuft als Auftrag über den Update-Dienst (root)
(function () {
  const box = document.querySelector('[data-wlan]'); if (!box) return;
  const $ = s => box.querySelector(s);
  const form = $('#wlan-verbinden'), text = $('#wlan-text');
  let timer = null, netze = [];
  const td = (inhalt, klasse) => { const c = document.createElement('td'); if (klasse) c.className = klasse; c.append(...[].concat(inhalt)); return c; };
  const knopf = (t, f, haupt) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'klein' + (haupt ? ' haupt' : ''); b.textContent = t; b.addEventListener('click', f); return b; };
  function nachricht(e) {
    if (!e || !e.text) { text.hidden = true; return; }
    text.hidden = false; text.textContent = e.text; text.className = 'hinweis' + (e.ok === false ? ' fehler' : '');
  }
  function zeigen(e) {
    const z = e.zustand;
    $('#wlan-fehlt').hidden = !!(e.nmcli || z);
    const g = $('#wlan-geraete tbody'); g.replaceChildren();
    for (const d of (z && z.geraete) || []) {
      const tr = document.createElement('tr');
      tr.append(td(d.geraet + (d.zugangspunkt ? ' – ' + T('eigener Zugangspunkt') : '')),
                td(d.ssid ? [Object.assign(document.createElement('b'), {textContent: d.ssid})] : T('nicht verbunden')),
                td(d.ip || '–'), td(d.signal != null ? d.signal + ' %' : '–'));
      g.append(tr);
    }
    if (!g.children.length) {
      const tr = document.createElement('tr'), c = td(z ? T('Kein WLAN-Gerät gefunden.') : '–', 'leise');
      c.colSpan = 4; tr.append(c); g.append(tr);
    }
    const p = $('#wlan-profile tbody'); p.replaceChildren();
    for (const pr of ((z && z.profile) || []).filter(x => !x.zugangspunkt)) {
      const tr = document.createElement('tr');
      tr.append(td(pr.ssid || pr.name), td(pr.name), td(pr.auto ? T('ja') : T('nein')),
                td(pr.geraet ? T('aktiv') : knopf(T('Vergessen'), () => {
                  if (confirm(T('Gespeichertes Netz „{n}“ vergessen?', {n: pr.ssid || pr.name}))) auftrag('vergessen', {name: pr.name});
                })));
      p.append(tr);
    }
    if (e.netze && e.netze.length) netze = e.netze;
    const n = $('#wlan-netze tbody'); n.replaceChildren();
    for (const x of netze) {
      const tr = document.createElement('tr');
      tr.append(td([Object.assign(document.createElement('b'), {textContent: x.ssid})].concat(x.verbunden ? [' ✓'] : [])),
                td(x.signal + ' %'), td(x.sicherheit || T('offen')), td(x.kanal),
                td(knopf(T('Verbinden'), () => oeffnen(x), true)));
      n.append(tr);
    }
    $('#wlan-netze').hidden = !netze.length;
    $('#wlan-netz-hand').hidden = !(e.nmcli || z);
    hotspot(e.hotspot);
    nachricht(e);
    box.querySelectorAll('button').forEach(b => { b.disabled = !!e.laeuft; });
  }
  function hotspot(h) {
    const el = $('#wlan-hotspot');
    el.hidden = !(h && h.modus); if (el.hidden) return;
    const modus = {aus: T('aus'), ersatz: T('Ersatz (nur ohne WLAN)'), dauerhaft: T('dauerhaft')}[h.modus] || h.modus;
    let s = T('Hotspot: {m}', {m: modus}) + ' · ';
    s += h.aktiv ? T('aktiv als „{n}“ auf {d}, Kanal {k}, Adresse http://{a}', {n: h.name, d: h.schnittstelle, k: h.kanal || '?', a: h.adresse})
                   + (h.gaeste ? ' · ' + T('{g} Gerät(e) verbunden', {g: h.gaeste}) : '')
                 : T('derzeit nicht aktiv');
    if (h.zeit && Date.now() / 1000 - h.zeit > 120) s += ' · ' + T('Hotspot-Dienst antwortet nicht');
    if (h.fehler) s += ' · ' + h.fehler;
    el.textContent = s;
    el.className = 'hinweis' + (h.fehler || h.standardkennwort && h.modus !== 'aus' ? ' fehler' : '');
    if (h.standardkennwort && h.modus !== 'aus') el.textContent += ' · ' + T('Bitte das Standard-Kennwort 1234567890 ändern!');
  }
  function oeffnen(x) {
    form.hidden = false; form.dataset.sae = x && /WPA3/.test(x.sicherheit) && !/WPA2/.test(x.sicherheit) ? '1' : '';
    $('#wlan-ziel').textContent = x ? x.ssid : T('verstecktem Netz');
    form.ssid.value = x ? x.ssid : ''; form.querySelector('.wlan-ssid-feld').hidden = !!x;
    form.versteckt.checked = !x; form.versteckt.parentNode.hidden = !!x;
    form.kennwort.value = ''; form.kennwort.parentNode.hidden = !!(x && !x.sicherheit);
    (x && !x.sicherheit ? form.querySelector('button') : (x ? form.kennwort : form.ssid)).focus();
  }
  async function abfragen() {
    clearTimeout(timer);
    let e = null;
    try { e = await (await fetch('/api/wlan', {cache: 'no-store'})).json(); } catch (f) { /* Verbindung kurz weg (WLAN-Wechsel) */ }
    if (e) zeigen(e);
    if (!e || e.laeuft) timer = setTimeout(abfragen, 2000);
  }
  async function auftrag(unter, werte) {
    nachricht({text: T('Wird ausgeführt …')});
    const r = await sende('/wlan/' + unter, werte || {});
    if (!r || !r.ok) { nachricht({text: (r && r.fehler) || T('Fehler'), ok: false}); return; }
    if (r.ergebnis) zeigen(r.ergebnis); else abfragen();
  }
  $('#wlan-suchen').addEventListener('click', () => auftrag('suchen'));
  $('#wlan-netz-hand').addEventListener('click', () => oeffnen(null));
  $('#wlan-abbrechen').addEventListener('click', () => { form.hidden = true; form.kennwort.value = ''; });
  form.addEventListener('submit', ev => {
    ev.preventDefault();
    const w = {ssid: form.ssid.value.trim(), kennwort: form.kennwort.value, versteckt: form.versteckt.checked, sae: form.dataset.sae === '1'};
    if (w.kennwort && (w.kennwort.length < 8 || w.kennwort.length > 64)) { nachricht({text: T('Das WLAN-Kennwort muss 8 bis 63 Zeichen lang sein.'), ok: false}); return; }
    form.hidden = true; form.kennwort.value = '';
    auftrag('verbinden', w);
  });
  abfragen();
})();
