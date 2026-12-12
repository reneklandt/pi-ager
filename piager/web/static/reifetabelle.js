// Editor für Reifetabellen: Zeilen hinzufügen/entfernen, als JSON absenden
'use strict';
const tab = JSON.parse(document.getElementById('tabelle-json').textContent);
const modi = JSON.parse(document.getElementById('modi-json').textContent);
const tbody = document.querySelector('#schritte tbody');
const feld = (name, wert, attr) => { const i = document.createElement('input'); i.name = name; i.value = wert ?? ''; Object.assign(i, attr || {}); return i; };

function zeile(s) {
  const tr = document.createElement('tr');
  const td = (...el) => { const d = document.createElement('td'); d.append(...el); tr.append(d); };
  td(document.createTextNode(''));
  const sel = document.createElement('select'); sel.name = 'modus';
  const leer = new Option(T('wie vorher'), ''); sel.add(leer);
  Object.entries(modi).forEach(([k, v]) => sel.add(new Option(T(v), k, false, String(s.modus) === k)));
  td(sel);
  td(feld('soll_temperatur', s.soll_temperatur, {type: 'number', step: 0.1, min: -2, max: 30}));
  td(feld('soll_feuchte', s.soll_feuchte, {type: 'number', step: 1, min: 20, max: 95}));
  td(feld('umluft_ein', s.umluft_ein, {type: 'number', min: 0, max: 1440, placeholder: T('ein')}), feld('umluft_aus', s.umluft_aus, {type: 'number', min: 0, max: 1440, placeholder: T('aus')}));
  td(feld('abluft_ein', s.abluft_ein, {type: 'number', min: 0, max: 1440, placeholder: T('ein')}), feld('abluft_aus', s.abluft_aus, {type: 'number', min: 0, max: 1440, placeholder: T('aus')}));
  td(feld('stunden', s.stunden ?? 24, {type: 'number', min: 1, max: 8760, required: true}));
  td(feld('notiz', s.notiz));
  const weg = document.createElement('button'); weg.type = 'button'; weg.textContent = '✕'; weg.className = 'klein';
  weg.addEventListener('click', () => { tr.remove(); nummern(); }); td(weg);
  tbody.append(tr); nummern();
}
function nummern() { [...tbody.rows].forEach((r, i) => r.cells[0].textContent = i + 1); }
(tab.schritte || []).forEach(zeile);
document.getElementById('schritt-dazu').addEventListener('click', () => {
  const letzte = tbody.rows.length ? {} : {modus: 4, soll_temperatur: 12, soll_feuchte: 80};
  zeile(Object.assign({stunden: 24}, letzte));
});
document.getElementById('tabelle-form').addEventListener('submit', () => {
  const schritte = [...tbody.rows].map(r => {
    const s = {};
    r.querySelectorAll('input, select').forEach(i => {
      if (i.value === '') return;
      s[i.name] = i.name === 'notiz' ? i.value : (['modus', 'stunden', 'umluft_ein', 'umluft_aus', 'abluft_ein', 'abluft_aus'].includes(i.name) ? parseInt(i.value, 10) : parseFloat(i.value));
    });
    return s;
  });
  document.getElementById('tabelle-daten').value = JSON.stringify({beschreibung: document.getElementById('beschreibung').value, schritte});
});
