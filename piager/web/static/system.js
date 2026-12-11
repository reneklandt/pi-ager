// System: Fortschritt eines Updates/Auftrags anzeigen
'use strict';
(function () {
  const box = document.getElementById('update-status'); if (!box) return;
  const PHASEN = {pruefen: 'Prüfen', sichern: 'Sichern', auspacken: 'Auspacken', umschalten: 'Umschalten', fertig: 'Fertig', fehler: 'Fehler'};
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
