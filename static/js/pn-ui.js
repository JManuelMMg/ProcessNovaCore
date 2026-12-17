/*
 * Esperas y respuesta de la interfaz: barra de progreso, esqueleto, cambios optimistas,
 * fetch con barra y CSRF, presentación del logo y panel «Más».
 *
 * Las fábricas no tocan window ni document: reciben lo que necesitan (temporizadores,
 * elementos, almacenamiento), así se prueban con node sin navegador (tests/js/pn_ui.test.js).
 * Solo PN.init(window) conecta todo con la página.
 */
(function () {
    'use strict';

    const defaultTimers = {
        setTimeout: (fn, ms) => setTimeout(fn, ms),
        clearTimeout: id => clearTimeout(id),
    };

    // ------------------------------------------------------------------ barra

    // Sube por tramos (28 % a los 30 ms, 64 % a los 500 ms, 84 % a los 1700 ms) y nunca
    // llega sola al final; finish() la cierra al 100 %, la desvanece y la reinicia.
    function createProgress({ element, timers = defaultTimers }) {
        let level = 0;
        let running = false;
        let handles = [];

        function later(fn, ms) { handles.push(timers.setTimeout(fn, ms)); }
        function clearAll() {
            handles.forEach(handle => timers.clearTimeout(handle));
            handles = [];
        }
        function setLevel(value) {
            level = value;
            element.style.width = value + '%';
        }

        function start() {
            if (running) return;
            clearAll();                       // un desvanecido pendiente de la corrida anterior
            running = true;
            setLevel(0);
            element.style.opacity = '1';
            later(() => setLevel(28), 30);
            later(() => setLevel(64), 500);
            later(() => setLevel(84), 1700);
        }
        function finish() {
            if (!running) return;
            clearAll();
            running = false;
            setLevel(100);
            later(() => { element.style.opacity = '0'; }, 250);
            later(() => { setLevel(0); }, 600);
        }
        function reset() {
            clearAll();
            running = false;
            setLevel(0);
            element.style.opacity = '0';
        }
        return { start, finish, reset, level: () => level };
    }

    // ------------------------------------------------------------------ enlaces

    // ¿Este clic en un enlace es una navegación propia que merece barra y esqueleto?
    function shouldTrackLink(anchor, event, location) {
        if (!anchor || event.defaultPrevented) return false;
        if (event.button !== undefined && event.button !== 0) return false;
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return false;
        if (anchor.target && anchor.target !== '_self') return false;
        if (anchor.hasAttribute('download') || anchor.hasAttribute('data-no-progress')) return false;
        let target;
        let here;
        try {
            target = new URL(anchor.href);
            here = new URL(location.href);
        } catch (error) {
            return false;
        }
        if (target.protocol !== 'http:' && target.protocol !== 'https:') return false;
        if (target.origin !== here.origin) return false;
        // `href="#"` deja `hash` vacío en URL, por eso se mira el texto original.
        const hasFragment = String(anchor.href).indexOf('#') !== -1;
        if (hasFragment && target.pathname === here.pathname && target.search === here.search) return false;
        return true;
    }

    // ------------------------------------------------------------------ esqueleto

    // Capa que cubre la página sin destruirla: aparece tras `delay` ms y, pase lo que pase,
    // se retira sola a los `safety` ms (navegación que nunca termina).
    function createSkeleton({ overlay, markup, delay = 120, safety = 10000, timers = defaultTimers, onSafety }) {
        let showHandle = null;
        let safetyHandle = null;

        function clearTimers() {
            if (showHandle !== null) timers.clearTimeout(showHandle);
            if (safetyHandle !== null) timers.clearTimeout(safetyHandle);
            showHandle = null;
            safetyHandle = null;
        }
        function hide() {
            overlay.hidden = true;
            overlay.innerHTML = '';
            overlay.setAttribute('aria-busy', 'false');
        }
        function arm(kind) {
            clearTimers();
            showHandle = timers.setTimeout(() => {
                showHandle = null;
                overlay.innerHTML = markup(kind) || markup('generico') || '';
                overlay.hidden = false;
                overlay.setAttribute('aria-busy', 'true');
            }, delay);
            safetyHandle = timers.setTimeout(() => {
                safetyHandle = null;
                clearTimers();
                hide();
                if (onSafety) onSafety();
            }, safety);
        }
        function cancel() {
            clearTimers();
            hide();
        }
        return { arm, cancel };
    }

    // ------------------------------------------------------------------ optimista

    let idCounter = 0;
    function newClientId() {
        const webCrypto = typeof crypto !== 'undefined' ? crypto : null;
        if (webCrypto && typeof webCrypto.randomUUID === 'function') return webCrypto.randomUUID();
        idCounter += 1;
        return 'pn-' + Date.now().toString(36) + '-' + idCounter;
    }

    // Aplica el cambio ya, lo envía y, si el servidor lo rechaza, lo revierte una sola vez.
    // Pasar el mismo `clientId` al reintentar permite que el servidor no duplique.
    // Nunca se usa para cobrar, cancelar ventas, facturas, pagos, movimientos de stock o permisos.
    async function optimistic({ apply, send, settle, revert, fail, clientId }) {
        const id = clientId || newClientId();
        let result;
        try {
            if (apply) apply(id);
            result = await send(id);
        } catch (error) {
            try {
                if (revert) revert();
            } finally {
                if (fail) fail(error);
            }
            return { ok: false, error, clientId: id };
        }
        // Un fallo al asentar es de la pantalla, no del servidor: no se revierte lo aceptado.
        if (settle) settle(result);
        return { ok: true, result, clientId: id };
    }

    // ------------------------------------------------------------------ fetch

    const SAFE_METHODS = ['GET', 'HEAD', 'OPTIONS', 'TRACE'];

    function headersToObject(headers) {
        if (typeof Headers !== 'undefined' && headers instanceof Headers) {
            return Object.fromEntries(headers.entries());
        }
        return Object.assign({}, headers || {});
    }

    function createFetch({ fetchImpl, progress, getCookie }) {
        let pending = 0;     // la barra se cierra cuando termina la última petición en curso
        return async function pnFetch(url, options = {}) {
            const { track, ...rest } = options;
            const method = String(rest.method || 'GET').toUpperCase();
            const headers = headersToObject(rest.headers);
            headers['X-Requested-With'] = 'XMLHttpRequest';
            if (SAFE_METHODS.indexOf(method) === -1 && !headers['X-CSRFToken']) {
                const token = getCookie('csrftoken');
                if (token) headers['X-CSRFToken'] = token;
            }
            const tracked = track !== false;
            if (tracked) {
                pending += 1;
                if (pending === 1) progress.start();
            }
            try {
                return await fetchImpl(url, Object.assign({ credentials: 'same-origin' }, rest, { headers }));
            } finally {
                if (tracked) {
                    pending -= 1;
                    if (pending === 0) progress.finish();
                }
            }
        };
    }

    // ------------------------------------------------------------------ presentación

    const INTRO_KEY = 'pn-intro';

    // Una vez por pestaña, en línea, fuera de la caja y sin movimiento reducido. Si el
    // almacenamiento no se puede leer no se reproduce (si no, saldría en cada página).
    function shouldPlayIntro({ storage, pathname, online, reducedMotion }) {
        if (!storage || reducedMotion || online === false) return false;
        if (String(pathname || '').indexOf('/sales/pos') === 0) return false;
        try {
            if (storage.getItem(INTRO_KEY)) return false;
        } catch (error) {
            return false;
        }
        try {
            storage.setItem(INTRO_KEY, '1');
        } catch (error) {
            // no se pudo recordar: se reproduce esta vez y ya
        }
        return true;
    }

    // ------------------------------------------------------------------ panel «Más»

    function createMorePanel({ button, panel, document }) {
        let isOpen = false;

        function onKey(event) {
            if (event.key !== 'Escape') return;
            close();
            if (button.focus) button.focus();
        }
        function onClick(event) {
            const node = event.target;
            if (panel.contains(node) || button.contains(node)) return;
            close();
        }
        function open() {
            if (isOpen) return;
            isOpen = true;
            panel.hidden = false;
            button.setAttribute('aria-expanded', 'true');
            document.addEventListener('keydown', onKey);
            document.addEventListener('click', onClick);
        }
        function close() {
            if (!isOpen) return;
            isOpen = false;
            panel.hidden = true;
            button.setAttribute('aria-expanded', 'false');
            document.removeEventListener('keydown', onKey);
            document.removeEventListener('click', onClick);
        }
        function toggle() {
            if (isOpen) close(); else open();
        }
        return { open, close, toggle };
    }

    // ------------------------------------------------------------------ conexión con la página

    const connected = new WeakSet();
    const idleProgress = { start() {}, finish() {}, reset() {}, level: () => 0 };
    const idleSkeleton = { arm() {}, cancel() {} };

    function init(win) {
        if (connected.has(win)) return;
        connected.add(win);
        const doc = win.document;
        const timers = {
            setTimeout: (fn, ms) => win.setTimeout(fn, ms),
            clearTimeout: id => win.clearTimeout(id),
        };

        const bar = doc.getElementById('pn-bar');
        const layer = doc.getElementById('pn-skeleton');
        const progress = bar ? createProgress({ element: bar, timers }) : idleProgress;
        const skeleton = layer ? createSkeleton({
            overlay: layer,
            timers,
            markup: kind => {
                const template = doc.querySelector('template[data-skeleton="' + String(kind).replace(/[^\w-]/g, '') + '"]');
                return template ? template.innerHTML : '';
            },
            onSafety: () => progress.reset(),
        }) : idleSkeleton;

        function getCookie(name) {
            const parts = String(doc.cookie || '').split(';');
            for (let i = 0; i < parts.length; i += 1) {
                const pieces = parts[i].trim().split('=');
                if (pieces.shift() === name) return decodeURIComponent(pieces.join('='));
            }
            return null;
        }
        PN.fetch = createFetch({ fetchImpl: (...args) => win.fetch(...args), progress, getCookie });

        // En la fase de burbujeo, para respetar a quien ya manejó el clic o el envío
        // (preventDefault): si no hay navegación real, no debe quedar una barra pegada.
        doc.addEventListener('click', event => {
            const anchor = event.target && event.target.closest ? event.target.closest('a[href]') : null;
            if (!anchor || !shouldTrackLink(anchor, event, win.location)) return;
            progress.start();
            if (anchor.hasAttribute('data-no-skeleton')) return;
            skeleton.arm((anchor.dataset && anchor.dataset.skeleton) || 'generico');
        });
        doc.addEventListener('submit', event => {
            if (event.defaultPrevented) return;
            const form = event.target;
            if (form && typeof form.hasAttribute === 'function') {
                if (form.hasAttribute('data-no-progress')) return;
                if (form.target && form.target !== '_self') return;
            }
            progress.start();
        });
        // Volver con «atrás» puede traer la página de la caché con la barra a medias.
        win.addEventListener('pageshow', () => {
            skeleton.cancel();
            progress.reset();
        });

        const moreButton = doc.getElementById('more-button');
        const morePanel = doc.getElementById('more-panel');
        if (moreButton && morePanel) {
            const more = createMorePanel({ button: moreButton, panel: morePanel, document: doc });
            moreButton.addEventListener('click', () => more.toggle());
        }

        const intro = doc.getElementById('pn-intro');
        if (intro) {
            let storage = null;
            try {
                storage = win.sessionStorage;
            } catch (error) {
                storage = null;
            }
            const reduced = !!(win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches);
            const play = shouldPlayIntro({
                storage,
                pathname: win.location.pathname,
                online: win.navigator ? win.navigator.onLine !== false : true,
                reducedMotion: reduced,
            });
            if (play) {
                let handle = null;
                const close = () => {
                    if (intro.hidden) return;
                    if (handle !== null) timers.clearTimeout(handle);
                    intro.hidden = true;
                    doc.removeEventListener('click', close);
                    doc.removeEventListener('keydown', close);
                };
                intro.hidden = false;
                handle = timers.setTimeout(close, 2400);
                doc.addEventListener('click', close);
                doc.addEventListener('keydown', close);
            }
        }
    }

    const PN = {
        createProgress, shouldTrackLink, createSkeleton, newClientId, optimistic,
        createFetch, shouldPlayIntro, createMorePanel, init, fetch: undefined,
    };

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = PN;
    } else if (typeof window !== 'undefined') {
        window.PN = PN;
    }
})();
