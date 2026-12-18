// System -> Protokoll: Von/Bis nur beim eigenen Zeitraum zeigen
(() => {
  const s = document.getElementById('protokoll-spanne');
  if (!s) return;
  const zeigen = () => document.querySelectorAll('.protokoll-eigen').forEach(e => { e.hidden = s.value !== 'eigen'; });
  s.addEventListener('change', zeigen); zeigen();
})();
