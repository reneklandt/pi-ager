// Gemeinsame Funktionen: Befehle senden, Rückfragen, Kennlinien-Zeilen, Experten-Umschalter
'use strict';
// Texte in der gewaehlten Sprache (/sprache.js); Platzhalter {name}
const T = (s, w) => { let r = (window.TEXTE || {})[s] || s; if (w) for (const k in w) r = r.split('{' + k + '}').join(w[k]); return r; };
const DEZ = window.SPRACHE === 'en' ? '.' : ',';
const LOKAL = window.SPRACHE === 'en' ? 'en-GB' : 'de-DE';
const CSRF = document.querySelector('meta[name=csrf]').content;

async function sende(url, werte) {
  const r = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF': CSRF},
                             body: JSON.stringify(werte || {})});
  if (r.status === 401) { location.href = '/anmelden?weiter=' + encodeURIComponent(location.pathname); return null; }
  return r.json().catch(() => ({ok: r.ok}));
}

function meldung(text, fehler) {
  const d = document.createElement('div');
  d.className = 'hinweis' + (fehler ? ' fehler' : '');
  d.textContent = text;
  document.querySelector('main').prepend(d);
  setTimeout(() => d.remove(), 4000);
}

document.addEventListener('click', async ev => {
  const b = ev.target.closest('[data-aktion]');
  if (!b) return;
  if (b.disabled) return;
  if (b.dataset.bestaetigen && !confirm(b.dataset.bestaetigen)) return;
  if (b.dataset.bestaetigen2 && !confirm(b.dataset.bestaetigen2)) return;   // zweite Rueckfrage
  b.disabled = true;
  const r = await sende('/aktion/' + b.dataset.aktion, b.dataset.werte ? JSON.parse(b.dataset.werte) : {});
  if (r) meldung(r.ok ? T('Befehl gesendet: {was}', {was: b.textContent.trim()}) : T('Fehler'), !r.ok);
  // Start/Abbruch von Messungen: Knopf bleibt gesperrt, die Seite zeigt nach dem naechsten Regeltakt den neuen Stand
  if (r && r.ok && b.dataset.neuLaden) { b.dataset.gesendet = '1'; setTimeout(() => location.reload(), 6000); return; }
  // Regelung starten/stoppen: gesperrt lassen, bis die Anzeige (uebersicht.js) den neuen Stand kennt
  if (r && r.ok && (b.dataset.aktion === 'start' || b.dataset.aktion === 'stop')) { b.dataset.gesendet = Date.now(); return; }
  b.disabled = false;
  if (r && r.ok && b.dataset.aktion.startsWith('waage_')) setTimeout(() => waageNeu(b.dataset.werte ? JSON.parse(b.dataset.werte).waage : 0), 2500);
});

// Kalibrierseite: startet oder endet eine Messung, während die Seite offen ist, die Knöpfe mitziehen
if (document.querySelector('[data-aktion=kalibrierung_start]')) {
  const knopf = n => document.querySelector('[data-aktion=' + n + ']');
  const sperre = (b, grund) => { if (!b || b.dataset.gesendet) return; b.disabled = !!grund; b.title = grund || ''; };
  setInterval(async () => {
    if (document.hidden) return;
    let z; try { z = await (await fetch('/api/zustand', {cache: 'no-store'})).json(); } catch (e) { return; }
    if (!z || !z.zeit) return;
    const mf = !!(z.kalibrierung || {}).aktiv, sk = !!(z.schrankkalibrierung || {}).aktiv;
    sperre(knopf('kalibrierung_start'), mf ? T('Messung läuft bereits') : sk ? T('Während der Schrank-Kalibrierung nicht möglich')
      : !z.laeuft ? T('Die Regelung muss laufen') : '');
    sperre(knopf('schrankkalibrierung_start'), mf ? T('Erst wenn die Messung der maximalen Feuchte fertig ist') : sk ? T('Kalibrierung läuft') : '');
    sperre(knopf('kalibrierung_abbruch'), mf ? '' : ' ');
  }, 5000);
}

// im Waagen-Wizard bei der gewaehlten Waage bleiben
function waageNeu(nr) {
  if (location.pathname.endsWith('/system/waage') && nr) location.href = location.pathname + '?waage=' + nr;
  else location.reload();
}
// Waage kalibrieren: Gewicht eingeben (Original calibrate_scale Schritt 2 -> 3)
document.querySelectorAll('form[data-waage-kalib]').forEach(f => f.addEventListener('submit', async ev => {
  ev.preventDefault();
  const r = await sende('/aktion/waage_kalibrieren', {waage: +f.dataset.waageKalib, schritt: 'gewicht', gewicht: +f.gewicht.value});
  if (r) { meldung(r.ok ? T('Wird gemessen …') : T('Fehler'), !r.ok); setTimeout(() => waageNeu(+f.dataset.waageKalib), 4000); }
}));
// laufende Waagen-Schritte: Seite aktuell halten
if (document.querySelector('[data-waage-laeuft]')) setTimeout(() => location.reload(), 4000);
else if (document.querySelector('[data-waage-laeuft-langsam]')) setTimeout(() => location.reload(), 8000);

document.addEventListener('submit', ev => {
  const f = ev.target;
  // Rueckfrage am Knopf (z. B. „Zeile löschen“ mit formaction) vor der des Formulars
  const frage = (ev.submitter && ev.submitter.dataset.bestaetigen) || f.dataset.bestaetigen;
  if (frage && !confirm(frage)) ev.preventDefault();
});

// Kennlinien: Stützpunkte ein-/ausblenden
document.querySelectorAll('table.kennlinie').forEach(t => {
  const knopf = t.nextElementSibling;
  knopf.addEventListener('click', () => {
    const leer = t.querySelector('tr.leer[hidden]');
    if (leer) { leer.hidden = false; leer.classList.remove('leer'); }
  });
  t.addEventListener('click', ev => {
    if (!ev.target.classList.contains('zeile-weg')) return;
    const tr = ev.target.closest('tr');
    tr.querySelectorAll('input').forEach(i => i.value = '');
    tr.hidden = true; tr.classList.add('leer');
  });
});

// Experten-Ansicht merken
const ex = document.getElementById('experte-umschalten');
if (ex) ex.addEventListener('click', () => { document.cookie = 'experte=' + ex.dataset.alle + '; path=/; max-age=31536000; SameSite=Lax'; });

// breite Tabellen auf dem Handy waagerecht wischbar statt die ganze Seite zu verbreitern
document.querySelectorAll('main table').forEach(t => {
  if (t.closest('.tabelle-scroll')) return;
  const h = document.createElement('div'); h.className = 'tabelle-scroll';
  t.parentNode.insertBefore(h, t); h.append(t);
});

// Layout nur fuer dieses Geraet (Cookie, ein Jahr); leer = Einstellung fuer alle
const layoutWahl = document.getElementById('layout-geraet');
if (layoutWahl) layoutWahl.addEventListener('change', () => {
  const w = layoutWahl.value;
  document.cookie = 'layout=' + encodeURIComponent(w) + '; path=/; SameSite=Lax; max-age=' + (w ? 31536000 : 0);
  location.reload();
});

// Sprache nur fuer dieses Geraet (Cookie, ein Jahr); leer = Einstellung fuer alle
const spracheWahl = document.getElementById('sprache-geraet');
if (spracheWahl) spracheWahl.addEventListener('change', () => {
  const w = spracheWahl.value;
  document.cookie = 'sprache=' + encodeURIComponent(w) + '; path=/; SameSite=Lax; max-age=' + (w ? 31536000 : 0);
  location.reload();
});

// Schaltzustand von Licht, UV und Umluft live (Einstellungen → Betrieb und Licht und UV)
const liveFelder = document.querySelectorAll('[data-live]');
if (liveFelder.length) {
  let liveWartet = false;
  const liveLaden = async () => {
    if (document.hidden) { liveWartet = true; return; }   // verdeckter Tab: pausieren
    try {
      const z = await (await fetch('/api/zustand', {cache: 'no-store'})).json();
      const r = z.relais || {}, hand = z.handbetrieb || {};
      liveFelder.forEach(e => {
        const n = e.dataset.live;
        e.textContent = T(r[n] ? 'an' : 'aus') + (n in hand ? T(' (von Hand)') : '');
      });
    } catch (e) { /* Regeldienst antwortet nicht */ }
    setTimeout(liveLaden, 5000);
  };
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && liveWartet) { liveWartet = false; liveLaden(); }
  });
  liveLaden();
}

// Einstellungen: abhängige Felder nur zeigen, wenn ihre Bedingung erfüllt ist (gleiche Regeln wie schema.bedingung_erfuellt)
//   'a'  = a ist an bzw. gesetzt · 'a=x,y' / 'a!=x' · '&' = und · '|' = oder
const bedingtForm = document.querySelector('form[data-bedingt]');
if (bedingtForm) {
  const wert = name => {
    const els = bedingtForm.querySelectorAll('[name="' + name + '"]');
    for (const e of els) {
      if (e.type === 'checkbox') { if (e.checked) return '1'; continue; }
      if (e.type === 'radio') { if (e.checked) return e.value; continue; }
      return e.value;
    }
    return '';
  };
  const teile = wenn => wenn.split('|').map(t => t.split('&').map(a => a.trim()).filter(Boolean).map(a => {
    for (const op of ['!=', '=']) {
      const i = a.indexOf(op);
      if (i >= 0) return [a.slice(0, i).trim(), op, a.slice(i + op.length).split(',').map(x => x.trim())];
    }
    return [a, null, null];
  })).filter(u => u.length);
  const erfuellt = wenn => !wenn || teile(wenn).some(und => und.every(([n, op, w]) => {
    const v = wert(n);
    if (op === null) return !!v && !['0', 'aus', 'false', 'False'].includes(v);
    return op === '=' ? w.includes(v) : !w.includes(v);
  }));
  const aktualisieren = () => {
    bedingtForm.querySelectorAll('.feld[data-wenn]').forEach(f => {
      // Felder mit Fehlermeldung bleiben sichtbar, damit man den Fehler sieht
      f.hidden = !erfuellt(f.dataset.wenn) && !f.querySelector('.fehler');
    });
    bedingtForm.querySelectorAll('[data-abschnitt]').forEach(a => {
      const sichtbar = [...a.querySelectorAll('.feld')].some(f => !f.hidden);
      const hinweis = a.querySelector('.abschnitt-hinweis');
      if (hinweis) hinweis.hidden = sichtbar;
      else a.hidden = !sichtbar;
    });
  };
  bedingtForm.addEventListener('change', aktualisieren);
  bedingtForm.addEventListener('input', ev => { if (ev.target.matches('select, input[type=checkbox]')) aktualisieren(); });
  aktualisieren();
}

// Webcam-Bild groß anzeigen (Wunsch 18.12.2026, 21.12.2026 wie die Bilder im Handbuch): Klick aufs Bild
// öffnet es groß über der abgedunkelten Seite; ein Klick irgendwohin (daneben oder aufs Bild), ✕, Esc oder
// die Zurück-Taste von Browser/Handy schließen es wieder, die Seite bleibt an derselben Stelle.
(() => {
  let ebene = null;
  function zu(ausVerlauf) {
    if (!ebene) return;
    ebene.remove(); ebene = null;
    document.body.classList.remove('gross-offen');
    if (!ausVerlauf && history.state && history.state.webcamGross) history.back();
  }
  function auf(bild) {
    if (ebene) return;
    ebene = document.createElement('div');
    ebene.className = 'bild-gross';
    const knopf = document.createElement('button');
    knopf.type = 'button'; knopf.className = 'bild-gross-zu'; knopf.textContent = '✕';
    knopf.title = T('Schließen'); knopf.setAttribute('aria-label', T('Schließen'));
    const img = document.createElement('img');
    img.alt = bild.alt || '';
    img.src = bild.src;                                       // dasselbe (letzte) Bild, nur groß
    ebene.append(knopf, img);
    ebene.addEventListener('click', () => zu(false));
    document.body.append(ebene);
    document.body.classList.add('gross-offen');
    history.pushState({webcamGross: true}, '');
    knopf.focus();
  }
  document.addEventListener('click', ev => {
    const b = ev.target.closest('img.webcam');
    if (b && !ebene) auf(b);
  });
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape') zu(false); });
  window.addEventListener('popstate', () => zu(true));
})();

// Einstellungen: Suche über alle Felder und Werkzeuge (Startseite)
(function () {
  const feld = document.getElementById('einstellungen-suche'); if (!feld) return;
  const liste = document.getElementById('suchtreffer'), leer = document.getElementById('suche-leer');
  const bereiche = document.getElementById('bereiche');
  const eintraege = [...liste.children].map(li => ({li, text: li.textContent.toLowerCase()}));
  function filtern() {
    const woerter = feld.value.toLowerCase().split(/\s+/).filter(Boolean);
    let n = 0;
    eintraege.forEach(e => { const ok = woerter.length > 0 && woerter.every(w => e.text.includes(w)); e.li.hidden = !ok; if (ok) n++; });
    liste.hidden = !n; leer.hidden = !woerter.length || n > 0; bereiche.hidden = woerter.length > 0;
  }
  feld.addEventListener('input', filtern);
  feld.addEventListener('keydown', ev => {
    if (ev.key !== 'Enter') return;
    const erster = eintraege.find(e => !e.li.hidden); if (erster) location.href = erster.li.querySelector('a').href;
  });
  filtern();
})();

// schmale Seitennavigation (Handy, waagerecht): aktiven Eintrag ins Bild holen
(function () {
  document.querySelectorAll('.seitennav, nav.reiter').forEach(nav => {
    const a = nav.querySelector('a.aktiv'); if (!a || nav.scrollWidth <= nav.clientWidth) return;
    nav.scrollLeft += a.getBoundingClientRect().left - nav.getBoundingClientRect().left - (nav.clientWidth - a.offsetWidth) / 2;
  });
})();

// Hilfe zu einem Feld: ⓘ neben der Bezeichnung klappt den Text auf
document.addEventListener('click', ev => {
  const k = ev.target.closest('button.info'); if (!k) return;
  const t = document.getElementById(k.getAttribute('aria-controls')); if (!t) return;
  t.hidden = !t.hidden; k.setAttribute('aria-expanded', String(!t.hidden));
});

// Sprung auf ein Feld (Suche): eingeklappten Abschnitt öffnen und das Feld hervorheben
(function () {
  const h = decodeURIComponent(location.hash.slice(1)); if (!h) return;
  const ziel = document.getElementById(h); if (!ziel) return;
  const d = ziel.closest('details'); if (d) d.open = true;
  const f = ziel.closest('.feld');
  if (f) { f.classList.add('gesucht'); f.scrollIntoView({block: 'center'}); }
})();
