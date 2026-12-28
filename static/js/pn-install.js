/*
 * Botón «Instalar app». Aparece solo si se puede instalar: cuando el navegador lo ofrece
 * (Chrome, Edge, Android) o en iPhone y iPad, donde se hace a mano con «Compartir».
 * Se prueba con node (tests/js/pn_install.test.js).
 */
(function () {
    'use strict';

    function init(win) {
        const buttons = [...win.document.querySelectorAll('[data-install]')];
        const help = win.document.getElementById('install-help');
        const agent = win.navigator.userAgent;
        // El iPad se presenta como Mac; se distingue por la pantalla táctil.
        const apple = /iPhone|iPad|iPod/.test(agent)
            || (/Macintosh/.test(agent) && win.navigator.maxTouchPoints > 1);
        const installed = win.navigator.standalone === true
            || win.matchMedia('(display-mode: standalone)').matches;
        let offer = null;

        function show(visible) {
            buttons.forEach(button => { button.hidden = !visible; });
        }

        if (installed) return;
        if (apple) show(true);

        win.addEventListener('beforeinstallprompt', event => {
            event.preventDefault();
            offer = event;
            show(true);
        });
        win.addEventListener('appinstalled', () => show(false));

        buttons.forEach(button => button.addEventListener('click', async () => {
            if (!offer) {
                if (help) help.showModal();
                return;
            }
            const current = offer;
            offer = null;
            show(false);
            await current.prompt();
        }));
    }

    if (typeof module !== 'undefined') module.exports = { init };
    else init(window);
})();
