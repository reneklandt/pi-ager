'use strict';
// Diagrammseite: Zeitraum (Auswahl, benutzerdefiniert, ◀ ▶), Ansicht zusammen/getrennt – im Browser gemerkt
const IDS = {trh: 'diagramm-trh', t: 'diagramm-t', rh: 'diagramm-rh', spuren: 'diagramm-spuren', fl: 'diagramm-fl', wa: 'diagramm-wa'};
const wahl = document.getElementById('zeitraum-wahl'), eigen = document.getElementById('zeitraum-eigen');
const vor = document.getElementById('zeit-vor'), jetztKnopf = document.getElementById('zeit-jetzt');
let Z = {stunden: 24, bis: null, wahl: '24', ansicht: 'zusammen'};
try { Z = Object.assign(Z, JSON.parse(localStorage.getItem('piager-zeitraum') || '{}')); } catch (e) { /* neu */ }
const merken = () => { try { localStorage.setItem('piager-zeitraum', JSON.stringify(Z)); } catch (e) { /* privat */ } };
const datum = t => new Date(t * 1000).toLocaleString(LOKAL, {day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'});
const lokal = t => { const d = new Date(t * 1000); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };

function ansicht() {
  document.querySelectorAll('[data-ansicht]').forEach(b => b.classList.toggle('haupt', b.dataset.ansicht === Z.ansicht));
  document.querySelectorAll('[data-ansicht-bereich]').forEach(x => { x.hidden = x.dataset.ansichtBereich !== Z.ansicht; });
}
function steuerung() {
  if (![...wahl.options].some(o => o.value === Z.wahl)) Z.wahl = 'eigen';
  wahl.value = Z.wahl; eigen.hidden = Z.wahl !== 'eigen';
  const m = Math.round(Z.stunden * 60);
  eigen.tage.value = Math.floor(m / 1440); eigen.stunden.value = Math.floor(m % 1440 / 60); eigen.minuten.value = m % 60;
  eigen.bis.value = Z.bis ? lokal(Z.bis) : '';
  vor.disabled = jetztKnopf.disabled = !Z.bis;
  const csv = document.getElementById('csv-link');
  if (csv) csv.href = '/diagramme/csv?stunden=' + Z.stunden + (Z.bis ? '&bis=' + Math.round(Z.bis) : '');
}
async function neu() {
  const r = await zeichneVerlauf(Z, IDS);
  if (r) document.getElementById('zeitraum-text').textContent =
    datum(r.von) + ' – ' + (Z.bis ? datum(r.bis) : T('jetzt') + ' (' + datum(r.bis) + ')');
}
function setzen(werte) { Object.assign(Z, werte); merken(); steuerung(); neu(); }

wahl.addEventListener('change', () => {
  if (wahl.value === 'eigen') { Z.wahl = 'eigen'; merken(); steuerung(); eigen.tage.focus(); return; }
  setzen({wahl: wahl.value, stunden: +wahl.value});
});
eigen.addEventListener('submit', ev => {
  ev.preventDefault();
  const h = (+eigen.tage.value || 0) * 24 + (+eigen.stunden.value || 0) + (+eigen.minuten.value || 0) / 60;
  const bis = eigen.bis.value ? new Date(eigen.bis.value).getTime() / 1000 : null;
  setzen({wahl: 'eigen', stunden: Math.min(24 * 400, Math.max(0.25, h || 4)), bis: bis && bis < Date.now() / 1000 ? bis : null});
});
document.getElementById('zeit-zurueck').addEventListener('click', () =>
  setzen({bis: (Z.bis || Date.now() / 1000) - Z.stunden * 3600}));
vor.addEventListener('click', () => {
  const b = Z.bis + Z.stunden * 3600; setzen({bis: b >= Date.now() / 1000 - 60 ? null : b});
});
jetztKnopf.addEventListener('click', () => setzen({bis: null}));
document.querySelectorAll('[data-ansicht]').forEach(b => b.addEventListener('click', () => {
  Z.ansicht = b.dataset.ansicht; merken(); ansicht(); neu();
}));

ansicht(); steuerung(); neu();
setInterval(() => { if (!Z.bis) neu(); }, 60000);     // nur „bis jetzt“ läuft mit
window.addEventListener('resize', () => window.diagrammeNeuZeichnen());
