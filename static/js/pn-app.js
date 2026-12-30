/*
 * App instalada: deja la cookie pn_app para que el servidor dé 30 días a la sesión
 * (apps/users/app_session.py). Se carga también sin sesión, para que viaje al entrar.
 * El navegador normal comparte cookies con la app instalada: ahí se quita la marca.
 * Se prueba con node (tests/js/pn_app.test.js).
 */
(function () {
    'use strict';

    const YEAR = 60 * 60 * 24 * 365;

    // El programa de Windows abre una ventana de Edge con ?app=1 (installer/windows).
    function fromWindows(win) {
        if (/[?&]app=1(&|$)|%3Fapp%3D1/i.test(win.location.search || '')) {
            win.sessionStorage?.setItem('pn-window', '1');
            return true;
        }
        return win.sessionStorage?.getItem('pn-window') === '1';
    }

    function init(win) {
        const installed = win.navigator.standalone === true
            || win.matchMedia('(display-mode: standalone)').matches
            || fromWindows(win);
        const secure = win.location.protocol === 'https:' ? '; Secure' : '';
        const mark = installed ? `1; Path=/; Max-Age=${YEAR}` : '; Path=/; Max-Age=0';
        win.document.cookie = `pn_app=${mark}; SameSite=Strict${secure}`;
    }

    if (typeof module !== 'undefined') module.exports = { init };
    else init(window);
})();
