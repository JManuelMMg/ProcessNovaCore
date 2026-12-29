/*
 * App instalada: avisa al servidor para que la sesión dure más. En el navegador no hace nada.
 * Se prueba con node (tests/js/pn_app.test.js).
 */
(function () {
    'use strict';

    const MARK = 'pn-app-session';

    async function init(win) {
        const installed = win.navigator.standalone === true
            || win.matchMedia('(display-mode: standalone)').matches;
        if (!installed) return;

        // El token CSRF cambia en cada inicio de sesión: sirve de marca para avisar una vez por cada uno.
        const found = win.document.cookie.match(/(?:^|; )csrftoken=([^;]*)/);
        if (!found) return;
        const token = found[1];

        try {
            if (win.sessionStorage.getItem(MARK) === token) return;
            const response = await win.fetch('/app/session/', {
                method: 'POST',
                headers: { 'X-CSRFToken': token },
            });
            // Solo 204 cuenta: una redirección seguida por fetch termina en 200.
            if (response.status === 204) win.sessionStorage.setItem(MARK, token);
        } catch (error) {
            // Sin red: se intenta en la siguiente pantalla.
        }
    }

    if (typeof module !== 'undefined') module.exports = { init };
    else init(window);
})();
