/*
 * Versión nueva: compara la de la página con /version.json y se actualiza sin cerrar sesión.
 * Sola, solo si la página define window.PNIsIdle() y dice que está libre; si no, avisa.
 * window.PNReloadBlocked() puede devolver el motivo por el que todavía no conviene recargar.
 * Se prueba con node (tests/js/pn_update.test.js).
 */
(function () {
    'use strict';

    const MARK = 'pn-auto-reload';
    const POLL_MS = 5 * 60 * 1000;
    const IDLE_MS = 15 * 1000;

    function init(win) {
        const meta = win.document.querySelector('meta[name="pn-version"]');
        if (!meta) return;
        const current = meta.content;
        let notice = null;
        let reason = null;

        const blocked = () => (win.PNReloadBlocked && win.PNReloadBlocked()) || '';

        function showNotice() {
            if (notice) return;
            const doc = win.document;
            notice = doc.createElement('div');
            notice.setAttribute('role', 'status');
            notice.className = 'card fixed inset-x-2 top-2 z-50 mx-auto max-w-sm p-3 shadow-lg';
            const row = doc.createElement('div');
            row.className = 'flex items-center justify-between gap-3';
            const title = doc.createElement('p');
            title.className = 'font-semibold';
            title.textContent = 'Hay una versión nueva';
            const button = doc.createElement('button');
            button.setAttribute('type', 'button');
            button.className = 'btn btn-primary';
            button.textContent = 'Actualizar';
            reason = doc.createElement('p');
            reason.className = 'mt-2 text-sm';
            button.addEventListener('click', () => {
                const why = blocked();
                reason.textContent = why;
                if (!why) win.location.reload();
            });
            row.append(title, button);
            notice.append(row, reason);
            doc.body.append(notice);
        }

        function hideNotice() {
            if (notice) notice.remove();
            notice = null;
        }

        // Una recarga automática por versión: si la página sigue vieja, no hay ciclo.
        function reloadOnce(version) {
            try {
                if (win.sessionStorage.getItem(MARK) === version) return false;
                win.sessionStorage.setItem(MARK, version);
            } catch (error) {
                return false;
            }
            win.location.reload();
            return true;
        }

        async function check() {
            let version;
            try {
                // Sin cookie: consultar no debe mantener viva la sesión.
                const response = await win.fetch('/version.json', { credentials: 'omit', cache: 'no-store' });
                if (!response.ok) return;
                version = (await response.json()).version;
            } catch (error) {
                return; // Sin red: ni aviso ni recarga.
            }
            if (!version) return;
            if (version === current) return hideNotice();
            if (win.PNIsIdle && win.PNIsIdle() === true && !blocked() && reloadOnce(version)) return;
            showNotice();
        }

        win.setInterval(check, POLL_MS);
        // Con el aviso puesto, se vuelve a consultar en cuanto la página queda libre: así
        // tampoco se recarga si mientras tanto se cayó la conexión.
        win.setInterval(() => {
            if (notice && win.PNIsIdle && win.PNIsIdle() === true) return check();
        }, IDLE_MS);
        win.document.addEventListener('visibilitychange', () => {
            if (win.document.visibilityState === 'visible') return check();
        });
    }

    if (typeof module !== 'undefined') module.exports = { init };
    else {
        window.PNUpdate = { init };
        init(window);
    }
})();
