'use strict';
// Pruebas de static/js/pn-update.js. Se corren con: node --test tests/js/pn_update.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const PNUpdate = require('../../static/js/pn-update.js');

function element(tag) {
    const listeners = {};
    return {
        tag, children: [], attributes: {}, textContent: '', className: '', hidden: false,
        setAttribute(name, value) { this.attributes[name] = value; },
        append(...nodes) { this.children.push(...nodes); },
        remove() { this.removed = true; },
        addEventListener(type, fn) { listeners[type] = fn; },
        click() { return listeners.click(); },
    };
}

function storage() {
    const data = {};
    return {
        getItem: key => (key in data ? data[key] : null),
        setItem(key, value) { data[key] = String(value); },
    };
}

// El servidor de mentira responde `server.version`; 'offline' y un número son fallos.
function page({ version = 'nueva', idle, blocked, store = storage(), meta = 'vieja' } = {}) {
    const server = { version };
    const calls = [];
    const intervals = [];
    const events = {};
    const body = element('body');
    let reloads = 0;
    const win = {
        navigator: { onLine: true },
        sessionStorage: store,
        location: { reload() { reloads += 1; } },
        setInterval: (fn, ms) => { intervals.push({ fn, ms }); return intervals.length; },
        document: {
            visibilityState: 'visible',
            body,
            querySelector: query => (query === 'meta[name="pn-version"]' && meta ? { content: meta } : null),
            createElement: element,
            addEventListener(type, fn) { events[type] = fn; },
        },
        fetch: async (url, options) => {
            calls.push({ url, options });
            if (server.version === 'offline') throw new TypeError('sin red');
            if (typeof server.version === 'number') return { ok: false, status: server.version };
            return { ok: true, status: 200, json: async () => ({ version: server.version }) };
        },
    };
    if (idle !== undefined) win.PNIsIdle = () => idle;
    if (blocked !== undefined) win.PNReloadBlocked = () => blocked;
    PNUpdate.init(win);

    const settle = () => new Promise(resolve => setImmediate(resolve));
    const every = async ms => {
        for (const timer of intervals.filter(t => t.ms === ms)) timer.fn();
        await settle();
    };
    const notices = () => body.children.filter(node => !node.removed);
    const find = (node, match) => (match(node) ? node
        : node.children.map(child => find(child, match)).find(Boolean));
    const texts = node => [node.textContent, ...node.children.flatMap(texts)].filter(Boolean);
    return {
        win, server, calls, store, intervals,
        poll: () => every(5 * 60 * 1000),
        tick: () => every(15 * 1000),
        async visible(state = 'visible') {
            win.document.visibilityState = state;
            events.visibilitychange();
            await settle();
        },
        notices,
        text: () => notices().flatMap(texts),
        async press(label = 'Actualizar') {
            await find(notices()[0], node => node.textContent === label).click();
            await settle();
        },
        find: match => find(notices()[0], match),
        reloads: () => reloads,
    };
}

test('con la misma versión no hace nada', async () => {
    const view = page({ version: 'vieja', idle: true });
    await view.poll();
    assert.equal(view.calls.length, 1);
    assert.equal(view.notices().length, 0);
    assert.equal(view.reloads(), 0);
});

test('consulta /version.json sin la cookie de sesión y sin caché', async () => {
    const view = page();
    await view.poll();
    assert.equal(view.calls[0].url, '/version.json');
    assert.equal(view.calls[0].options.credentials, 'omit');
    assert.equal(view.calls[0].options.cache, 'no-store');
});

test('consulta al volver a la pestaña, no al esconderla', async () => {
    const view = page();
    await view.visible('hidden');
    assert.equal(view.calls.length, 0);
    await view.visible();
    assert.equal(view.calls.length, 1);
});

test('versión distinta sin PNIsIdle: un solo aviso con botón, sin recargar', async () => {
    const view = page();
    await view.poll();
    await view.poll();
    await view.tick();
    assert.equal(view.notices().length, 1);
    assert.deepEqual(view.text(), ['Hay una versión nueva', 'Luego', 'Actualizar']);
    assert.equal(view.reloads(), 0);
});

test('versión distinta y la página libre: recarga', async () => {
    const view = page({ idle: true });
    await view.poll();
    assert.equal(view.reloads(), 1);
});

test('página ocupada: aviso, y recarga cuando se desocupa', async () => {
    const view = page({ idle: false });
    await view.poll();
    await view.tick();
    assert.equal(view.notices().length, 1);
    assert.equal(view.reloads(), 0);
    view.win.PNIsIdle = () => true;
    await view.tick();
    assert.equal(view.reloads(), 1);
});

test('si la petición falla o no hay conexión, ni aviso ni recarga', async () => {
    for (const version of ['offline', 500, '', undefined]) {
        const view = page({ idle: true });
        view.server.version = version;
        await view.poll();
        assert.equal(view.notices().length, 0, `respuesta ${version}`);
        assert.equal(view.reloads(), 0, `respuesta ${version}`);
    }
});

test('con el aviso puesto y sin conexión no recarga sola', async () => {
    const view = page({ idle: false });
    await view.poll();
    view.win.PNIsIdle = () => true;
    view.server.version = 'offline';
    await view.tick();
    assert.equal(view.reloads(), 0);
});

test('si el servidor vuelve a la versión de la página, quita el aviso', async () => {
    const view = page({ idle: false });
    await view.poll();
    view.server.version = 'vieja';
    await view.poll();
    assert.equal(view.notices().length, 0);
    view.win.PNIsIdle = () => true;
    await view.tick();
    assert.equal(view.reloads(), 0);
});

test('sin el meta de versión no consulta', async () => {
    const view = page({ meta: null });
    assert.equal(view.intervals.length, 0);
});

test('el botón Actualizar recarga', async () => {
    const view = page();
    await view.poll();
    await view.press();
    assert.equal(view.reloads(), 1);
});

test('R1: el botón recarga si PNReloadBlocked no devuelve texto', async () => {
    const view = page({ blocked: '' });
    await view.poll();
    await view.press();
    assert.equal(view.reloads(), 1);
});

test('R1: si PNReloadBlocked devuelve texto, lo muestra y no recarga', async () => {
    const view = page({ blocked: 'Termina la venta antes de actualizar.' });
    await view.poll();
    await view.press();
    assert.equal(view.reloads(), 0);
    assert.ok(view.text().includes('Termina la venta antes de actualizar.'));
});

test('R1: tampoco recarga sola mientras PNReloadBlocked devuelva texto', async () => {
    const view = page({ idle: true, blocked: 'Hay una venta.' });
    await view.poll();
    await view.tick();
    assert.equal(view.reloads(), 0);
    assert.equal(view.notices().length, 1);
});

test('R3: recarga sola una vez por versión; si sigue distinta, solo avisa', async () => {
    const store = storage();
    const first = page({ idle: true, store });
    await first.poll();
    assert.equal(first.reloads(), 1);

    const after = page({ idle: true, store });
    await after.poll();
    await after.tick();
    await after.poll();
    assert.equal(after.reloads(), 0);
    assert.equal(after.notices().length, 1);

    after.server.version = 'otra';
    await after.poll();
    assert.equal(after.reloads(), 1);
});

test('R3: sin sessionStorage no recarga sola, solo avisa', async () => {
    const broken = { getItem() { throw new Error('bloqueado'); }, setItem() { throw new Error('bloqueado'); } };
    const view = page({ idle: true, store: broken });
    await view.poll();
    assert.equal(view.reloads(), 0);
    assert.equal(view.notices().length, 1);
});

const reason = view => view.find(node => node.tag === 'p' && node.className.includes('text-sm'));

test('el aviso flota por debajo de Nova y del ticket (z-30 o más)', async () => {
    const view = page();
    await view.poll();
    const classes = view.notices()[0].className.split(' ');
    assert.ok(classes.includes('z-20'), classes.join(' '));
});

test('el aviso no sale en lo que se imprime', async () => {
    const view = page();
    await view.poll();
    const classes = view.notices()[0].className.split(' ');
    assert.ok(classes.includes('print:hidden'), classes.join(' '));
});

test('el párrafo del motivo no ocupa lugar hasta que tiene texto', async () => {
    const view = page({ blocked: 'Termina la venta.' });
    await view.poll();
    assert.equal(reason(view).hidden, true);
    await view.press();
    assert.equal(reason(view).hidden, false);
    assert.equal(reason(view).textContent, 'Termina la venta.');
});

test('sin conexión el botón no recarga y lo dice', async () => {
    const view = page();
    await view.poll();
    view.win.navigator.onLine = false;
    await view.press();
    assert.equal(view.reloads(), 0);
    assert.equal(reason(view).hidden, false);
    assert.equal(reason(view).textContent, 'Sin conexión. Inténtalo cuando vuelva.');

    view.win.navigator.onLine = true;
    await view.press();
    assert.equal(view.reloads(), 1);
});

test('Luego quita el aviso hasta la siguiente consulta', async () => {
    for (const again of ['poll', 'visible']) {
        const view = page({ idle: false });
        await view.poll();
        await view.press('Luego');
        assert.equal(view.notices().length, 0);
        await view.tick();
        assert.equal(view.notices().length, 0, 'la revisión de 15 s no lo repone');
        await view[again]();
        assert.equal(view.notices().length, 1, again);
        assert.equal(view.reloads(), 0);
    }
});

test('después de Luego, la página libre todavía se actualiza sola', async () => {
    const view = page({ idle: false });
    await view.poll();
    await view.press('Luego');
    view.win.PNIsIdle = () => true;
    await view.tick();
    assert.equal(view.reloads(), 1);
});

test('después de Luego, otra versión más nueva vuelve a avisar', async () => {
    const view = page({ idle: true, blocked: 'Hay una venta.' });
    await view.poll();
    await view.press('Luego');
    view.server.version = 'otra';
    await view.tick();
    assert.equal(view.notices().length, 1);
});
