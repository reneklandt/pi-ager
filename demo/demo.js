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
                  nur: 'Demo: this page only exists on the Pi-Ager itself.'}
               : {aus: 'Demo: Auf dem Pi-Ager würde das jetzt ausgeführt.', form: 'Demo: Formulare werden nicht gespeichert.',
                  nur: 'Demo: Diese Seite gibt es nur auf dem Pi-Ager selbst.'};
  window.fetch = (url, opt) => {
    const u = String(url);
    if (opt && opt.method && opt.method !== 'GET') {
      hinweis(H.aus);
      return Promise.resolve(new Response(JSON.stringify({ok: true}), {headers: {'Content-Type': 'application/json'}}));
    }
    if (u.startsWith('/api/zustand')) return orig(oben + (en ? 'api/zustand-en.json' : 'api/zustand.json'));
    const m = u.match(/^\/api\/verlauf\?stunden=(\d+)/);
    if (m) return orig(oben + 'api/verlauf-' + m[1] + '.json');
    if (u.startsWith('/system/update/status')) return Promise.resolve(new Response('{"status": null, "laeuft": false}'));
    return orig(u);
  };
  document.addEventListener('submit', ev => {
    if (ev.target.id === 'sim-form') return;               // die Simulation rechnet im Browser
    ev.preventDefault(); ev.stopImmediatePropagation(); hinweis(H.form);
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
