'use strict';
// Pruebas de static/js/pn-app.js. Se corren con: node --test tests/js/pn_app.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const PNApp = require('../../static/js/pn-app.js');

function storage() {
    const data = {};
    return {
        getItem: key => (key in data ? data[key] : null),
        setItem(key, value) { data[key] = String(value); },
    };
}

function page({ standalone = true, iphone = false, status = 204, token = 'abc', store = storage() } = {}) {
    const calls = [];
    const win = {
        navigator: iphone ? { standalone: true } : {},
        matchMedia: query => ({ matches: standalone && query === '(display-mode: standalone)' }),
        sessionStorage: store,
        document: { cookie: `otra=1; csrftoken=${token}` },
        fetch: async (url, options) => {
            calls.push({ url, options });
            if (status === 'offline') throw new TypeError('sin red');
            return { status };
        },
    };
    return { win, calls, store, run: () => PNApp.init(win) };
}

test('en la app instalada avisa al servidor con el token CSRF, una sola vez', async () => {
    const view = page();
    await view.run();
    await view.run();
    assert.equal(view.calls.length, 1);
    assert.equal(view.calls[0].url, '/app/session/');
    assert.equal(view.calls[0].options.method, 'POST');
    assert.equal(view.calls[0].options.headers['X-CSRFToken'], 'abc');
});

test('también en la app instalada de iPhone y iPad', async () => {
    const view = page({ standalone: false, iphone: true });
    await view.run();
    assert.equal(view.calls.length, 1);
});

test('en el navegador normal no avisa', async () => {
    const view = page({ standalone: false });
    await view.run();
    assert.equal(view.calls.length, 0);
});

test('al entrar de nuevo cambia el token y vuelve a avisar', async () => {
    const store = storage();
    await page({ store, token: 'primero' }).run();
    const again = page({ store, token: 'segundo' });
    await again.run();
    assert.equal(again.calls.length, 1);
    assert.equal(again.calls[0].options.headers['X-CSRFToken'], 'segundo');
});

test('si falla, no guarda la marca y lo intenta en la siguiente pantalla', async () => {
    // Sin red, con error del servidor o redirigido a otra página (fetch acaba en 200).
    for (const status of ['offline', 500, 200]) {
        const store = storage();
        await page({ store, status }).run();
        const next = page({ store });
        await next.run();
        assert.equal(next.calls.length, 1, `estado ${status}`);
    }
});
