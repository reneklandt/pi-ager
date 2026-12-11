// Feste Reiter (lokal ergaenzt): der Kopf scrollt weg, die Reiterzeile bleibt oben stehen.
// Liegt die Navigation im Kopf, wird der Kopf mit negativem top "sticky"; hat das
// responsive Skript sie (Handy) aus dem Kopf genommen, wird die Navigation selbst sticky.
(function () {
    function anpassen() {
        var kopf = document.querySelector('header.art-header');
        var nav = document.querySelector('nav.art-nav');
        if (!kopf || !nav) { return; }
        if (kopf.contains(nav)) {
            nav.classList.remove('pa-sticky-solo');
            var navOben = nav.getBoundingClientRect().top - kopf.getBoundingClientRect().top;
            kopf.style.top = (-Math.round(navOben)) + 'px';
        } else {
            kopf.style.top = '';
            nav.classList.add('pa-sticky-solo');
        }
        var feld = kopf.contains(nav) ? kopf : nav;
        feld.classList.toggle('pa-stuck', window.scrollY > 4);
    }
    window.addEventListener('load', function () { anpassen(); setTimeout(anpassen, 300); setTimeout(anpassen, 1500); });
    window.addEventListener('resize', anpassen);
    window.addEventListener('scroll', anpassen, { passive: true });
    document.addEventListener('DOMContentLoaded', anpassen);
})();
