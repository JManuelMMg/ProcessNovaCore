'use strict';
// Pruebas de static/js/pn-app.js. Se corren con: node --test tests/js/pn_app.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const PNApp = require('../../static/js/pn-app.js');

function page({ standalone = true, iphone = false, protocol = 'https:' } = {}) {
    const written = [];
    const win = {
        navigator: iphone ? { standalone: true } : {},
        matchMedia: query => ({ matches: standalone && query === '(display-mode: standalone)' }),
        location: { protocol },
        document: { set cookie(value) { written.push(value); } },
    };
    PNApp.init(win);
    return written;
}

test('en la app instalada deja la marca por mucho tiempo', () => {
    assert.deepEqual(page(), ['pn_app=1; Path=/; Max-Age=31536000; SameSite=Strict; Secure']);
});

test('también en la app instalada de iPhone y iPad', () => {
    assert.match(page({ standalone: false, iphone: true })[0], /^pn_app=1;/);
});

test('sin https (desarrollo) la marca no lleva Secure', () => {
    assert.deepEqual(page({ protocol: 'http:' }), ['pn_app=1; Path=/; Max-Age=31536000; SameSite=Strict']);
});

test('en el navegador normal quita la marca: comparte cookies con la app', () => {
    assert.deepEqual(page({ standalone: false }), ['pn_app=; Path=/; Max-Age=0; SameSite=Strict; Secure']);
});

function store() {
    const kept = {};
    return { getItem: key => kept[key] ?? null, setItem: (key, value) => { kept[key] = value; } };
}

function visit(search, sessionStorage) {
    const written = [];
    PNApp.init({
        navigator: {}, sessionStorage,
        matchMedia: () => ({ matches: false }),
        location: { protocol: 'https:', search },
        document: { set cookie(value) { written.push(value); } },
    });
    return written[0];
}

test('el programa de Windows abre con ?app=1 y la ventana lo recuerda', () => {
    const session = store();
    assert.match(visit('?app=1', session), /^pn_app=1;/);
    assert.match(visit('', session), /^pn_app=1;/);
});

test('también si antes pasa por la pantalla de entrada', () => {
    assert.match(visit('?next=/sales/pos/%3Fapp%3D1', store()), /^pn_app=1;/);
});
