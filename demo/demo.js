// Demo: Daten aus Dateien, keine Aktionen
'use strict';
(function () {
  const orig = window.fetch.bind(window);
  const en = document.documentElement.lang === 'en';
  const oben = en ? '../' : '';
  const hinweis = text => {
    const d = document.createElement('div'); d.className = 'hinweis'; d.textContent = text;
    document.querySelector('main').prepend(d); setTimeout(() => d.remove(), 3500);
  };
  const H = en ? {aus: 'Demo: The Pi-Ager would do this now.', form: 'Demo: forms are not saved.',
                  nur: 'Demo: this page only exists on the Pi-Ager itself.',
                  sim: 'Demo: {n} values apply to the simulation from now on.', simlink: 'Open simulation →'}
               : {aus: 'Demo: Auf dem Pi-Ager würde das jetzt ausgeführt.', form: 'Demo: Formulare werden nicht gespeichert.',
                  nur: 'Demo: Diese Seite gibt es nur auf dem Pi-Ager selbst.',
                  sim: 'Demo: {n} Werte gelten ab sofort für die Simulation.', simlink: 'Zur Simulation →'};
  // Werte zum Schrank aus Einstellungen und Sollwert-Dialog gelten gleich fuer „Selbst simulieren“ (im Browser gemerkt)
  const SIM_KEY = 'piager-demo-sim';
  const ZUORDNUNG = {soll_temperatur: 'soll_t', soll_feuchte: 'soll_rh', hysterese_primaer: 'hyst',
                     hysterese_befeuchten: 'hyst_bef', hysterese_entfeuchten: 'hyst_ent'};
  const uebernehmen = werte => {
    let sim = {}, n = 0;
    try { sim = JSON.parse(localStorage.getItem(SIM_KEY) || '{}'); } catch (e) { sim = {}; }
    for (const k in ZUORDNUNG) {
      const v = parseFloat(String(werte[k] ?? '').replace(',', '.'));
      if (!isNaN(v)) { sim[ZUORDNUNG[k]] = v; n++; }
    }
    if (werte.entfeuchten_mit !== undefined) { sim.entfeuchter = String(werte.entfeuchten_mit).includes('entfeuchter'); n++; }
    if (n) { sim._quelle = 'einstellungen'; try { localStorage.setItem(SIM_KEY, JSON.stringify(sim)); } catch (e) { n = 0; } }
    return n;
  };
  const simHinweis = n => {
    const d = document.createElement('div'); d.className = 'hinweis';
    const a = document.createElement('a'); a.href = 'simulation.html'; a.textContent = H.simlink;
    d.append(H.sim.replace('{n}', n) + ' ', a);
    document.querySelector('main').prepend(d); setTimeout(() => d.remove(), 8000);
  };
  window.fetch = (url, opt) => {
    const u = String(url);
    if (opt && opt.method && opt.method !== 'GET') {
      let n = 0;
      if (u.startsWith('/aktion/sollwerte')) { try { n = uebernehmen(JSON.parse(opt.body || '{}')); } catch (e) { n = 0; } }
      if (n) simHinweis(n); else hinweis(H.aus);
      return Promise.resolve(new Response(JSON.stringify({ok: true}), {headers: {'Content-Type': 'application/json'}}));
    }
    const sl = u.match(/^\/api\/systemlast\?stunden=([\d.]+)/);
    if (sl) return orig(oben + 'api/systemlast-' + (['1', '6', '24'].includes(sl[1]) ? sl[1] : '1') + '.json');
    if (u.startsWith('/api/prozesse')) return orig(oben + 'api/prozesse.json');
    if (u.startsWith('/api/bluetooth')) return orig(oben + 'api/bluetooth.json');
    if (u.startsWith('/api/zustand')) return orig(oben + (en ? 'api/zustand-en.json' : 'api/zustand.json'));
    const m = u.match(/^\/api\/verlauf\?stunden=(\d+)/);
    if (m) return orig(oben + 'api/verlauf-' + m[1] + '.json');
    if (u.startsWith('/system/update/status')) return Promise.resolve(new Response('{"status": null, "laeuft": false}'));
    return orig(u);
  };
  // Waagen-Wizard: die Schritte als eigene Demo-Seiten durchklicken
  const wizard = document.getElementById('waagen-wizard');
  const weiter = ziel => { hinweis(en ? 'Demo: the scale measures …' : 'Demo: Die Waage misst …'); setTimeout(() => { location.href = ziel; }, 1500); };
  if (wizard) {
    document.addEventListener('click', ev => {
      const b = ev.target.closest('[data-aktion^="waage_kalibrieren"]'); if (!b) return;
      ev.preventDefault(); ev.stopImmediatePropagation();
      const w = JSON.parse(b.dataset.werte || '{}');
      if (w.schritt === 'abbruch') location.href = 'waage.html';
      else weiter('waage-schritt2.html');
    }, true);
  }
  document.addEventListener('submit', ev => {
    if (ev.target.id === 'sim-form') return;               // die Simulation rechnet im Browser
    if (wizard && ev.target.matches('[data-waage-kalib]')) { ev.preventDefault(); ev.stopImmediatePropagation(); weiter('waage-fertig.html'); return; }
    ev.preventDefault(); ev.stopImmediatePropagation();
    const n = ev.target.classList.contains('einstellungen') ? uebernehmen(Object.fromEntries(new FormData(ev.target))) : 0;
    if (n) simHinweis(n); else hinweis(H.form);
  }, true);
  document.addEventListener('click', ev => {
    const a = ev.target.closest('a[href="#demo"]');
    if (a) { ev.preventDefault(); hinweis(H.nur); }
  }, true);
  const lay = (document.cookie.match(/(?:^|; )layout=([a-z]+)/) || [])[1];
  if (lay) document.documentElement.dataset.layout = lay;
  document.addEventListener('change', ev => {
    if (ev.target.id === 'layout-geraet') {             // ohne Server nur als Cookie + sofort anwenden
      ev.stopImmediatePropagation();
      const v = ev.target.value;
      document.cookie = 'layout=' + v + '; path=/; max-age=31536000; SameSite=Lax';
      document.documentElement.dataset.layout = v || 'auto';
    } else if (ev.target.id === 'sprache-geraet') {      // andere Sprachfassung derselben Seite
      ev.stopImmediatePropagation();
      const datei = location.pathname.split('/').pop() || 'index.html';
      const v = ev.target.value || 'de';
      if (v === 'en' && !en) location.href = 'en/' + datei;
      else if (v !== 'en' && en) location.href = '../' + datei;
    }
  }, true);
})();
