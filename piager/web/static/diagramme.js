'use strict';
let stunden = 24;
const neu = () => zeichneVerlauf(stunden, 'diagramm-t', 'diagramm-rh', 'diagramm-spuren', 'diagramm-fl', 'diagramm-wa');
document.querySelectorAll('#zeitraum button').forEach(b => b.addEventListener('click', () => {
  stunden = +b.dataset.stunden;
  document.querySelectorAll('#zeitraum button').forEach(x => x.classList.toggle('haupt', x === b));
  const csv = document.getElementById('csv-link'); if (csv) csv.href = '/diagramme/csv?stunden=' + stunden;
  neu();
}));
neu(); setInterval(neu, 60000); window.addEventListener('resize', neu);
