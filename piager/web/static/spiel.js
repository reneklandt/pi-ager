// Osterei: „Fliegenjagd im Reifeschrank“ – Fliegen fangen, bevor sie die Salami erreichen.
// Start: Konami-Code (↑ ↑ ↓ ↓ ← → ← → B A) oder fünfmal schnell auf „MOD“ in der Fußzeile tippen.
// Läuft nur im Browser, fragt nichts beim Pi-Ager ab und ändert nichts an der Regelung.
(() => {
  const TX = (s, w) => (typeof T === 'function' ? T(s, w) : s);
  const REKORD = 'piager-spiel-rekord';
  let offen = null;

  function starten() {
    if (offen) return;
    const huelle = document.createElement('div');
    huelle.className = 'spiel';
    huelle.innerHTML = '<div class="spiel-kasten" role="dialog" aria-modal="true">' +
      '<div class="spiel-kopf"><b></b><span class="spiel-stand"></span>' +
      '<button type="button" class="spiel-zu" aria-label=""></button></div>' +
      '<canvas></canvas><p class="spiel-hilfe"></p></div>';
    document.body.append(huelle);
    huelle.querySelector('b').textContent = TX('Fliegenjagd im Reifeschrank');
    const zu = huelle.querySelector('.spiel-zu');
    zu.textContent = '✕'; zu.setAttribute('aria-label', TX('Schließen'));
    huelle.querySelector('.spiel-hilfe').textContent =
      TX('Fliegen antippen, bevor sie die Salami erreichen. Goldene Fliegen zählen 5 Punkte.');
    const stand = huelle.querySelector('.spiel-stand');
    const cv = huelle.querySelector('canvas'), cx = cv.getContext('2d');
    const farbe = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || '#888';

    let B = 0, H = 0, dpr = 1;
    const groesse = () => {
      const r = cv.getBoundingClientRect();
      dpr = window.devicePixelRatio || 1;
      B = r.width; H = r.height;
      cv.width = Math.round(B * dpr); cv.height = Math.round(H * dpr);
      cx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    let fliegen, kleckse, flecken, punkte, leben, zeit, naechste, vorbei, rekord, letzte, laeuft = true;
    const neu = () => {
      fliegen = []; kleckse = []; flecken = []; punkte = 0; leben = 3; zeit = 0; naechste = 0.8; vorbei = false;
      rekord = +(localStorage.getItem(REKORD) || 0);
    };
    const wurst = () => ({x: B / 2, y: H * 0.56, rx: Math.min(B, H) * 0.11, ry: Math.min(B, H) * 0.24});

    function fliegeNeu() {
      const w = wurst(), seite = Math.floor(Math.random() * 4);
      const x = seite === 0 ? -20 : seite === 1 ? B + 20 : Math.random() * B;
      const y = seite === 2 ? -20 : seite === 3 ? H + 20 : Math.random() * H;
      const gold = Math.random() < 0.08;
      const tempo = (45 + Math.min(zeit, 90) * 1.6) * (gold ? 1.5 : 1) * (0.8 + Math.random() * 0.4);
      fliegen.push({x, y, ziel: {x: w.x + (Math.random() - 0.5) * w.rx, y: w.y + (Math.random() - 0.5) * w.ry * 1.4},
                    tempo, phase: Math.random() * 6, gold});
    }

    function schritt(dt) {
      if (vorbei) return;
      zeit += dt; naechste -= dt;
      if (naechste <= 0) { fliegeNeu(); naechste = Math.max(0.28, 1.1 - zeit * 0.012) * (0.6 + Math.random() * 0.8); }
      const w = wurst();
      for (const f of fliegen) {
        f.phase += dt * 9;
        const dx = f.ziel.x - f.x, dy = f.ziel.y - f.y, d = Math.hypot(dx, dy) || 1;
        f.x += (dx / d) * f.tempo * dt + Math.cos(f.phase) * 40 * dt;
        f.y += (dy / d) * f.tempo * dt + Math.sin(f.phase * 1.3) * 40 * dt;
        if (((f.x - w.x) / w.rx) ** 2 + ((f.y - w.y) / w.ry) ** 2 < 1) {
          f.weg = true; leben -= 1;
          flecken.push({dx: (f.x - w.x) / w.rx, dy: (f.y - w.y) / w.ry, r: 5 + Math.random() * 5});
          if (navigator.vibrate) navigator.vibrate(60);
          if (leben <= 0) {
            vorbei = true;
            if (punkte > rekord) { rekord = punkte; try { localStorage.setItem(REKORD, String(punkte)); } catch (e) { /* privat */ } }
          }
        }
      }
      fliegen = fliegen.filter(f => !f.weg);
      kleckse.forEach(k => { k.t -= dt; }); kleckse = kleckse.filter(k => k.t > 0);
    }

    function zeichnen() {
      cx.clearRect(0, 0, B, H);
      cx.fillStyle = farbe('--karte'); cx.fillRect(0, 0, B, H);
      const w = wurst();
      // Stange und Schnur
      cx.strokeStyle = farbe('--leise'); cx.lineWidth = 4; cx.lineCap = 'round';
      cx.beginPath(); cx.moveTo(B * 0.25, H * 0.12); cx.lineTo(B * 0.75, H * 0.12); cx.stroke();
      cx.lineWidth = 2; cx.beginPath(); cx.moveTo(w.x, H * 0.12); cx.lineTo(w.x, w.y - w.ry); cx.stroke();
      // Salami mit Fettaugen und Edelschimmel-Rand
      cx.fillStyle = '#8c2f2a'; cx.strokeStyle = '#efe9df'; cx.lineWidth = 3;
      cx.beginPath(); cx.ellipse(w.x, w.y, w.rx, w.ry, 0, 0, Math.PI * 2); cx.fill(); cx.stroke();
      cx.fillStyle = '#f4e6d6';
      for (let i = 0; i < 14; i++) {
        const a = i * 2.4, r = 0.25 + (i % 4) * 0.17;
        cx.beginPath(); cx.arc(w.x + Math.cos(a) * w.rx * r, w.y + Math.sin(a) * w.ry * r, 2.2, 0, Math.PI * 2); cx.fill();
      }
      cx.fillStyle = 'rgba(80,110,60,.85)';
      for (const f of flecken) { cx.beginPath(); cx.arc(w.x + f.dx * w.rx, w.y + f.dy * w.ry, f.r, 0, Math.PI * 2); cx.fill(); }
      // Fliegen
      for (const f of fliegen) {
        const flug = Math.sin(f.phase * 3) * 0.5 + 0.5;
        cx.fillStyle = 'rgba(200,220,235,.75)';
        cx.beginPath(); cx.ellipse(f.x - 5, f.y - 5, 6, 3 + flug * 2, -0.6, 0, Math.PI * 2); cx.fill();
        cx.beginPath(); cx.ellipse(f.x + 5, f.y - 5, 6, 3 + flug * 2, 0.6, 0, Math.PI * 2); cx.fill();
        cx.fillStyle = f.gold ? '#d4a017' : '#26221f';
        cx.beginPath(); cx.ellipse(f.x, f.y, 5, 7, 0, 0, Math.PI * 2); cx.fill();
      }
      for (const k of kleckse) {
        cx.globalAlpha = Math.min(1, k.t * 2);
        cx.fillStyle = farbe('--text'); cx.font = 'bold 15px system-ui, sans-serif'; cx.textAlign = 'center';
        cx.fillText(k.text, k.x, k.y - (0.6 - k.t) * 30);
        cx.globalAlpha = 1;
      }
      stand.textContent = TX('Punkte {p} · Leben {l} · Rekord {r}', {p: punkte, l: '♥'.repeat(Math.max(0, leben)) || '–', r: rekord});
      if (vorbei) {
        cx.fillStyle = 'rgba(20,18,16,.72)'; cx.fillRect(0, 0, B, H);
        cx.fillStyle = '#fff'; cx.textAlign = 'center';
        cx.font = 'bold 26px system-ui, sans-serif';
        cx.fillText(TX('Verschimmelt!'), B / 2, H / 2 - 18);
        cx.font = '16px system-ui, sans-serif';
        cx.fillText(TX('{p} Fliegen erwischt – Rekord {r}', {p: punkte, r: rekord}), B / 2, H / 2 + 12);
        cx.fillText(TX('Tippen für ein neues Spiel'), B / 2, H / 2 + 38);
      }
    }

    function treffen(ev) {
      ev.preventDefault();
      if (vorbei) { neu(); return; }
      const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
      let best = null, bd = 30;                    // Trefferfläche größer als die Fliege
      for (const f of fliegen) { const d = Math.hypot(f.x - x, f.y - y); if (d < bd) { bd = d; best = f; } }
      if (best) {
        best.weg = true; const p = best.gold ? 5 : 1; punkte += p;
        kleckse.push({x: best.x, y: best.y, t: 0.6, text: '+' + p});
        fliegen = fliegen.filter(f => !f.weg);
      }
    }

    function schleife(t) {
      if (!offen) return;
      const dt = Math.min(0.05, (t - (letzte || t)) / 1000); letzte = t;
      if (laeuft && !document.hidden) schritt(dt);
      zeichnen();
      requestAnimationFrame(schleife);
    }

    function schliessen() {
      offen = null; huelle.remove();
      window.removeEventListener('resize', groesse); document.removeEventListener('keydown', taste);
    }
    const taste = e => { if (e.key === 'Escape') schliessen(); else if (e.key === ' ' || e.key === 'p') { laeuft = !laeuft; e.preventDefault(); } };

    offen = huelle;
    groesse(); neu();
    cv.addEventListener('pointerdown', treffen);
    zu.addEventListener('click', schliessen);
    huelle.addEventListener('click', e => { if (e.target === huelle) schliessen(); });
    window.addEventListener('resize', groesse);
    document.addEventListener('keydown', taste);
    requestAnimationFrame(schleife);
  }

  // Konami-Code
  const CODE = ['ArrowUp', 'ArrowUp', 'ArrowDown', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ArrowLeft', 'ArrowRight', 'b', 'a'];
  let pos = 0;
  document.addEventListener('keydown', e => {
    if (offen || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName || '')) return;
    const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    pos = k === CODE[pos] ? pos + 1 : (k === CODE[0] ? 1 : 0);
    if (pos === CODE.length) { pos = 0; starten(); }
  });
  // fünfmal „MOD“ in der Fußzeile innerhalb von 3 Sekunden
  const mod = document.getElementById('osterei');
  if (mod) {
    let klicks = [];
    mod.addEventListener('click', () => {
      const t = Date.now(); klicks = klicks.filter(x => t - x < 3000); klicks.push(t);
      if (klicks.length >= 5) { klicks = []; starten(); }
    });
  }
})();
