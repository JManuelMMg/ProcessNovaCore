'use strict';
// Pruebas de static/js/pn-ui.js. Se corren con: node --test tests/js/pn_ui.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const PN = require('../../static/js/pn-ui.js');

function fakeTimers() {
    let now = 0;
    let nextId = 1;
    const tasks = new Map();
    return {
        setTimeout(fn, ms) {
            const id = nextId++;
            tasks.set(id, { at: now + ms, fn });
            return id;
        },
        clearTimeout(id) { tasks.delete(id); },
        advance(ms) {
            const target = now + ms;
            for (;;) {
                let pick = null;
                for (const [id, task] of tasks) {
                    if (task.at <= target && (!pick || task.at < pick.task.at)) pick = { id, task };
                }
                if (!pick) break;
                now = pick.task.at;
                tasks.delete(pick.id);
                pick.task.fn();
            }
            now = target;
        },
        pending() { return tasks.size; },
    };
}

const element = () => ({ style: {} });
const overlay = () => ({ style: {}, hidden: true, innerHTML: '', setAttribute() {} });

// ---------------------------------------------------------------- barra

test('progress sube por tramos', () => {
    const timers = fakeTimers();
    const bar = element();
    const progress = PN.createProgress({ element: bar, timers });
    progress.start();
    timers.advance(30);
    assert.equal(progress.level(), 28);
    progress.start(); // repetido: no reinicia
    timers.advance(470);
    assert.equal(progress.level(), 64);
    timers.advance(1200);
    assert.equal(progress.level(), 84);
    assert.equal(bar.style.width, '84%');
});

test('progress termina y se desvanece', () => {
    const timers = fakeTimers();
    const bar = element();
    const progress = PN.createProgress({ element: bar, timers });
    progress.start();
    timers.advance(40);
    progress.finish();
    assert.equal(progress.level(), 100);
    timers.advance(250);
    assert.equal(bar.style.opacity, '0');
    timers.advance(350);
    assert.equal(progress.level(), 0);
});

test('progress reset a medio camino', () => {
    const timers = fakeTimers();
    const bar = element();
    const progress = PN.createProgress({ element: bar, timers });
    progress.start();
    timers.advance(600);
    progress.reset();
    assert.equal(progress.level(), 0);
    assert.equal(bar.style.opacity, '0');
    assert.equal(timers.pending(), 0);
});

test('progress: empezar durante el desvanecido arranca limpio y el reinicio viejo no lo pisa', () => {
    const timers = fakeTimers();
    const bar = element();
    const progress = PN.createProgress({ element: bar, timers });
    progress.start();
    timers.advance(100);
    progress.finish();
    timers.advance(100);
    progress.start();
    timers.advance(30);
    assert.equal(progress.level(), 28);
    timers.advance(500); // aquí caería el reinicio de la corrida anterior
    assert.equal(progress.level(), 64);
    assert.equal(bar.style.opacity, '1');
});

test('progress: finish sin start no hace nada', () => {
    const timers = fakeTimers();
    const progress = PN.createProgress({ element: element(), timers });
    progress.finish();
    assert.equal(progress.level(), 0);
    assert.equal(timers.pending(), 0);
});

// ---------------------------------------------------------------- enlaces

const HERE = { href: 'https://app.test/inventory/?q=1' };
const anchorOf = (href, extra = {}) => {
    const attrs = new Set(extra.attrs || []);
    return { href, target: extra.target || '', hasAttribute: name => attrs.has(name) };
};
const clickOf = (extra = {}) => ({
    button: 0, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false,
    defaultPrevented: false, ...extra,
});

test('shouldTrackLink sí: enlace del mismo origen con botón principal', () => {
    assert.equal(PN.shouldTrackLink(anchorOf('https://app.test/sales/'), clickOf(), HERE), true);
});

test('shouldTrackLink no: modificadores, botón, destino y esquemas ajenos', () => {
    const cases = {
        ctrlKey: [anchorOf('https://app.test/x'), clickOf({ ctrlKey: true })],
        metaKey: [anchorOf('https://app.test/x'), clickOf({ metaKey: true })],
        shiftKey: [anchorOf('https://app.test/x'), clickOf({ shiftKey: true })],
        altKey: [anchorOf('https://app.test/x'), clickOf({ altKey: true })],
        'botón 1': [anchorOf('https://app.test/x'), clickOf({ button: 1 })],
        _blank: [anchorOf('https://app.test/x', { target: '_blank' }), clickOf()],
        download: [anchorOf('https://app.test/x.csv', { attrs: ['download'] }), clickOf()],
        'data-no-progress': [anchorOf('https://app.test/x', { attrs: ['data-no-progress'] }), clickOf()],
        'otro origen': [anchorOf('https://otro.test/x'), clickOf()],
        mailto: [anchorOf('mailto:a@b.co'), clickOf()],
        tel: [anchorOf('tel:5512345678'), clickOf()],
        javascript: [anchorOf('javascript:void(0)'), clickOf()],
        'solo ancla': [anchorOf('https://app.test/inventory/?q=1#abajo'), clickOf()],
        'ancla vacía (href="#")': [anchorOf('https://app.test/inventory/?q=1#'), clickOf()],
        defaultPrevented: [anchorOf('https://app.test/x'), clickOf({ defaultPrevented: true })],
        'href vacío': [anchorOf(''), clickOf()],
    };
    for (const [name, [anchor, event]] of Object.entries(cases)) {
        assert.equal(PN.shouldTrackLink(anchor, event, HERE), false, name);
    }
});

test('shouldTrackLink rastrea _self, la misma página sin ancla y otra ruta con ancla', () => {
    assert.equal(PN.shouldTrackLink(anchorOf('https://app.test/x', { target: '_self' }), clickOf(), HERE), true);
    assert.equal(PN.shouldTrackLink(anchorOf('https://app.test/inventory/?q=1'), clickOf(), HERE), true);
    assert.equal(PN.shouldTrackLink(anchorOf('https://app.test/sales/#fin'), clickOf(), HERE), true);
});

// ---------------------------------------------------------------- esqueleto

const markupOf = kind => ({ lista: '<L>', tabla: '<T>', generico: '<G>' }[kind]);

function skeletonKit(extra = {}) {
    const timers = fakeTimers();
    const layer = overlay();
    const calls = { safety: 0 };
    const skeleton = PN.createSkeleton({
        overlay: layer, markup: markupOf, timers, onSafety: () => { calls.safety += 1; }, ...extra,
    });
    return { timers, layer, calls, skeleton };
}

test('skeleton espera 120 ms antes de mostrarse', () => {
    const { timers, layer, skeleton } = skeletonKit();
    skeleton.arm('lista');
    timers.advance(119);
    assert.equal(layer.hidden, true);
    timers.advance(1);
    assert.equal(layer.hidden, false);
    assert.equal(layer.innerHTML, markupOf('lista'));
});

test('skeleton cancelado a tiempo nunca se muestra', () => {
    const { timers, layer, skeleton } = skeletonKit();
    skeleton.arm('lista');
    timers.advance(50);
    skeleton.cancel();
    timers.advance(500);
    assert.equal(layer.hidden, true);
    assert.equal(layer.innerHTML, '');
    assert.equal(timers.pending(), 0);
});

test('skeleton de tipo desconocido usa el genérico', () => {
    const { timers, layer, skeleton } = skeletonKit();
    skeleton.arm('xyz');
    timers.advance(120);
    assert.equal(layer.innerHTML, markupOf('generico'));
});

test('skeleton se oculta solo a los 10 s y avisa una vez', () => {
    const { timers, layer, calls, skeleton } = skeletonKit();
    skeleton.arm('lista');
    timers.advance(120);
    assert.equal(layer.hidden, false);
    timers.advance(9880);
    assert.equal(layer.hidden, true);
    assert.equal(calls.safety, 1);
    timers.advance(20000);
    assert.equal(calls.safety, 1);
});

test('skeleton re-armado antes de 120 ms solo muestra el último', () => {
    const { timers, layer, skeleton } = skeletonKit();
    skeleton.arm('lista');
    timers.advance(60);
    skeleton.arm('tabla');
    timers.advance(60);
    assert.equal(layer.hidden, true);
    timers.advance(60);
    assert.equal(layer.hidden, false);
    assert.equal(layer.innerHTML, markupOf('tabla'));
});

test('skeleton: cancelar después de mostrarse lo oculta y vacía', () => {
    const { timers, layer, calls, skeleton } = skeletonKit();
    skeleton.arm('lista');
    timers.advance(200);
    skeleton.cancel();
    assert.equal(layer.hidden, true);
    assert.equal(layer.innerHTML, '');
    timers.advance(20000);
    assert.equal(calls.safety, 0);
});

// ---------------------------------------------------------------- optimista

test('optimistic éxito: apply, send, settle en orden', async () => {
    const log = [];
    const outcome = await PN.optimistic({
        apply: id => log.push(['apply', id]),
        send: async id => { log.push(['send', id]); return { saved: 7 }; },
        settle: result => log.push(['settle', result]),
        revert: () => log.push(['revert']),
        fail: () => log.push(['fail']),
    });
    assert.deepEqual(log.map(entry => entry[0]), ['apply', 'send', 'settle']);
    assert.deepEqual(log[2][1], { saved: 7 });
    assert.equal(outcome.ok, true);
    assert.deepEqual(outcome.result, { saved: 7 });
});

test('optimistic fallo: revierte una vez, avisa una vez y no lanza', async () => {
    const boom = new Error('sin red');
    let reverted = 0;
    const failures = [];
    const outcome = await PN.optimistic({
        apply: () => {},
        send: async () => { throw boom; },
        settle: () => assert.fail('no debe llamarse'),
        revert: () => { reverted += 1; },
        fail: error => failures.push(error),
    });
    assert.equal(reverted, 1);
    assert.deepEqual(failures, [boom]);
    assert.equal(outcome.ok, false);
    assert.equal(outcome.error, boom);
});

test('optimistic identificador: mismo en apply y send, distinto por llamada, reutiliza el recibido', async () => {
    const seen = [];
    const run = clientId => PN.optimistic({
        clientId,
        apply: id => seen.push(['apply', id]),
        send: async id => { seen.push(['send', id]); return {}; },
        settle: () => {}, revert: () => {}, fail: () => {},
    });
    const first = await run();
    const second = await run();
    assert.equal(seen[0][1], seen[1][1]);
    assert.equal(seen[0][1], first.clientId);
    assert.notEqual(first.clientId, second.clientId);
    const retry = await run('mi-id');
    assert.equal(retry.clientId, 'mi-id');
    assert.deepEqual(seen.slice(-2), [['apply', 'mi-id'], ['send', 'mi-id']]);
});

test('optimistic: un fallo al asentar no revierte lo que el servidor ya aceptó', async () => {
    let reverted = 0;
    await assert.rejects(PN.optimistic({
        apply: () => {},
        send: async () => ({}),
        settle: () => { throw new Error('bug de pantalla'); },
        revert: () => { reverted += 1; },
        fail: () => {},
    }), /bug de pantalla/);
    assert.equal(reverted, 0);
});

test('newClientId da identificadores distintos', () => {
    const ids = new Set(Array.from({ length: 50 }, () => PN.newClientId()));
    assert.equal(ids.size, 50);
});

// ---------------------------------------------------------------- fetch

function fetchKit({ reject = false } = {}) {
    const log = [];
    const progress = { start: () => log.push('start'), finish: () => log.push('finish') };
    const calls = [];
    const fetchImpl = async (url, options) => {
        log.push('fetch');
        calls.push({ url, options });
        if (reject) throw new TypeError('network');
        return { ok: true };
    };
    const getCookie = name => (name === 'csrftoken' ? 'tok123' : null);
    return { log, calls, pn: PN.createFetch({ fetchImpl, progress, getCookie }) };
}

test('fetch con barra: start antes y finish después, también si falla', async () => {
    const ok = fetchKit();
    await ok.pn('/api/x/');
    assert.deepEqual(ok.log, ['start', 'fetch', 'finish']);
    const bad = fetchKit({ reject: true });
    await assert.rejects(bad.pn('/api/x/'), /network/);
    assert.deepEqual(bad.log, ['start', 'fetch', 'finish']);
});

test('fetch cabeceras: el POST lleva CSRF y X-Requested-With, el GET no lleva CSRF', async () => {
    const kit = fetchKit();
    await kit.pn('/api/x/', { method: 'POST', body: '{}' });
    await kit.pn('/api/x/');
    const post = kit.calls[0].options.headers;
    const get = kit.calls[1].options.headers;
    assert.equal(post['X-CSRFToken'], 'tok123');
    assert.equal(post['X-Requested-With'], 'XMLHttpRequest');
    assert.equal(get['X-CSRFToken'], undefined);
    assert.equal(get['X-Requested-With'], 'XMLHttpRequest');
});

test('fetch conserva las cabeceras que pasa quien llama', async () => {
    const kit = fetchKit();
    await kit.pn('/api/x/', { method: 'POST', headers: { 'Content-Type': 'application/json' } });
    assert.equal(kit.calls[0].options.headers['Content-Type'], 'application/json');
});

test('fetch sin rastreo: track false no toca la barra ni llega a fetch', async () => {
    const kit = fetchKit();
    await kit.pn('/api/x/', { track: false });
    assert.deepEqual(kit.log, ['fetch']);
    assert.equal('track' in kit.calls[0].options, false);
});

test('fetch: varias peticiones a la vez cierran la barra al terminar la última', async () => {
    const log = [];
    const progress = { start: () => log.push('start'), finish: () => log.push('finish') };
    const releases = [];
    const fetchImpl = () => new Promise(resolve => releases.push(() => resolve({ ok: true })));
    const pn = PN.createFetch({ fetchImpl, progress, getCookie: () => null });
    const first = pn('/a');
    const second = pn('/b');
    releases[0]();
    await first;
    assert.deepEqual(log, ['start']);
    releases[1]();
    await second;
    assert.deepEqual(log, ['start', 'finish']);
});

// ---------------------------------------------------------------- presentación

const storageOf = (seed = {}) => {
    const data = { ...seed };
    return {
        data,
        getItem: key => (key in data ? data[key] : null),
        setItem: (key, value) => { data[key] = value; },
    };
};
const introArgs = (extra = {}) => ({
    storage: storageOf(), pathname: '/inventory/', online: true, reducedMotion: false, ...extra,
});

test('presentación sí: primera vez, en línea, fuera de la caja', () => {
    const args = introArgs();
    assert.equal(PN.shouldPlayIntro(args), true);
    assert.equal(args.storage.data['pn-intro'], '1');
    assert.equal(PN.shouldPlayIntro(args), false);
});

test('presentación no: ya vista, caja, sin conexión o con movimiento reducido', () => {
    assert.equal(PN.shouldPlayIntro(introArgs({ storage: storageOf({ 'pn-intro': '1' }) })), false);
    assert.equal(PN.shouldPlayIntro(introArgs({ pathname: '/sales/pos/' })), false);
    assert.equal(PN.shouldPlayIntro(introArgs({ pathname: '/sales/pos/x' })), false);
    assert.equal(PN.shouldPlayIntro(introArgs({ online: false })), false);
    assert.equal(PN.shouldPlayIntro(introArgs({ reducedMotion: true })), false);
    assert.equal(PN.shouldPlayIntro(introArgs({ storage: null })), false);
});

test('presentación con almacenamiento bloqueado', () => {
    const noRead = { getItem() { throw new Error('bloqueado'); }, setItem() {} };
    assert.equal(PN.shouldPlayIntro(introArgs({ storage: noRead })), false);
    const noWrite = { getItem: () => null, setItem() { throw new Error('lleno'); } };
    assert.equal(PN.shouldPlayIntro(introArgs({ storage: noWrite })), true);
});

test('presentación no se marca como vista cuando no se reproduce', () => {
    const args = introArgs({ pathname: '/sales/pos/' });
    PN.shouldPlayIntro(args);
    assert.equal('pn-intro' in args.storage.data, false);
});

// ---------------------------------------------------------------- panel «Más»

function panelKit() {
    const registry = {};
    const doc = {
        addEventListener(type, fn) { (registry[type] = registry[type] || []).push(fn); },
        removeEventListener(type, fn) { registry[type] = (registry[type] || []).filter(f => f !== fn); },
    };
    const inside = {};
    const outside = {};
    const panel = { hidden: true, contains: node => node === inside };
    const attributes = {};
    const button = {
        setAttribute: (name, value) => { attributes[name] = value; },
        contains: node => node === button,
        focus() { button.focused = true; },
    };
    const count = () => Object.values(registry).reduce((sum, list) => sum + list.length, 0);
    const fire = (type, event) => (registry[type] || []).slice().forEach(fn => fn(event));
    return { more: PN.createMorePanel({ button, panel, document: doc }), panel, button, attributes, inside, outside, count, fire };
}

test('panel Más: toggle abre y deja aria-expanded', () => {
    const kit = panelKit();
    kit.more.toggle();
    assert.equal(kit.panel.hidden, false);
    assert.equal(kit.attributes['aria-expanded'], 'true');
    kit.more.toggle();
    assert.equal(kit.panel.hidden, true);
    assert.equal(kit.attributes['aria-expanded'], 'false');
});

test('panel Más: Escape cierra y devuelve el foco al botón', () => {
    const kit = panelKit();
    kit.more.open();
    kit.fire('keydown', { key: 'Escape' });
    assert.equal(kit.panel.hidden, true);
    assert.equal(kit.button.focused, true);
});

test('panel Más: clic fuera cierra, clic dentro o en el botón no', () => {
    const kit = panelKit();
    kit.more.open();
    kit.fire('click', { target: kit.inside });
    assert.equal(kit.panel.hidden, false);
    kit.fire('click', { target: kit.button });
    assert.equal(kit.panel.hidden, false);
    kit.fire('click', { target: kit.outside });
    assert.equal(kit.panel.hidden, true);
});

test('panel Más: al cerrar no quedan oyentes en el documento', () => {
    const kit = panelKit();
    kit.more.open();
    assert.ok(kit.count() > 0);
    kit.more.close();
    assert.equal(kit.count(), 0);
    kit.more.open();
    kit.more.open(); // abrir dos veces no duplica oyentes
    kit.more.close();
    assert.equal(kit.count(), 0);
});

// ---------------------------------------------------------------- init (con ventana de mentira)

function fakeWindow({ pathname = '/inventory/', online = true, reduced = false, withIntro = false, stored = {} } = {}) {
    const timers = fakeTimers();
    const docListeners = {};
    const winListeners = {};
    const bar = element();
    const layer = overlay();
    const intro = { hidden: true };
    const templates = { lista: { innerHTML: '<LISTA>' }, generico: { innerHTML: '<GEN>' } };
    const byId = { 'pn-bar': bar, 'pn-skeleton': layer };
    if (withIntro) byId['pn-intro'] = intro;
    const add = registry => (type, fn) => { (registry[type] = registry[type] || []).push(fn); };
    const document = {
        cookie: 'otra=1; csrftoken=galleta9',
        getElementById: id => byId[id] || null,
        querySelector: selector => {
            const match = selector.match(/template\[data-skeleton="(.+)"\]/);
            return match ? templates[match[1]] || null : null;
        },
        addEventListener: add(docListeners),
        removeEventListener() {},
    };
    const fetchCalls = [];
    const win = {
        document,
        location: { href: `https://app.test${pathname}`, pathname },
        setTimeout: timers.setTimeout,
        clearTimeout: timers.clearTimeout,
        addEventListener: add(winListeners),
        sessionStorage: storageOf(stored),
        navigator: { onLine: online },
        matchMedia: () => ({ matches: reduced }),
        fetch: async (url, options) => { fetchCalls.push({ url, options }); return { ok: true }; },
    };
    const fireDoc = (type, event) => (docListeners[type] || []).slice().forEach(fn => fn(event));
    const fireWin = (type, event) => (winListeners[type] || []).slice().forEach(fn => fn(event));
    return { win, timers, bar, layer, intro, fetchCalls, fireDoc, fireWin, docListeners };
}

const linkClick = (href, { dataset = {}, prevented = false, attrs = [] } = {}) => {
    const anchor = { ...anchorOf(href, { attrs }), dataset };
    return { target: { closest: () => anchor }, ...clickOf({ defaultPrevented: prevented }) };
};

test('init: un clic en enlace propio arranca la barra y arma el esqueleto de su tipo', () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    kit.fireDoc('click', linkClick('https://app.test/sales/', { dataset: { skeleton: 'lista' } }));
    assert.equal(kit.bar.style.opacity, '1');
    kit.timers.advance(120);
    assert.equal(kit.layer.hidden, false);
    assert.equal(kit.layer.innerHTML, '<LISTA>');
});

test('init: data-no-skeleton arranca solo la barra', () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    kit.fireDoc('click', linkClick('https://app.test/sales/', { attrs: ['data-no-skeleton'] }));
    assert.equal(kit.bar.style.opacity, '1');
    kit.timers.advance(500);
    assert.equal(kit.layer.hidden, true);
});

test('init: un clic cancelado por otro código no deja barra ni esqueleto', () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    kit.fireDoc('click', linkClick('https://app.test/sales/', { prevented: true }));
    kit.timers.advance(500);
    assert.equal(kit.bar.style.opacity, undefined);
    assert.equal(kit.layer.hidden, true);
});

test('init: al volver con «atrás» (pageshow persistido) se quitan barra y esqueleto', () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    kit.fireDoc('click', linkClick('https://app.test/sales/'));
    kit.timers.advance(300);
    assert.equal(kit.layer.hidden, false);
    kit.fireWin('pageshow', { persisted: true });
    assert.equal(kit.layer.hidden, true);
    assert.equal(kit.layer.innerHTML, '');
    assert.equal(kit.bar.style.opacity, '0');
    assert.equal(kit.bar.style.width, '0%');
    kit.timers.advance(20000);
    assert.equal(kit.layer.hidden, true);
});

test('init: el esqueleto pegado se retira a los 10 s y la barra también', () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    kit.fireDoc('click', linkClick('https://app.test/sales/'));
    kit.timers.advance(10000);
    assert.equal(kit.layer.hidden, true);
    assert.equal(kit.bar.style.opacity, '0');
});

test('init: un envío de formulario arranca la barra, salvo que otro código lo cancele', () => {
    const cancelled = fakeWindow();
    PN.init(cancelled.win);
    cancelled.fireDoc('submit', { defaultPrevented: true, target: {} });
    assert.equal(cancelled.bar.style.opacity, undefined);

    const kit = fakeWindow();
    PN.init(kit.win);
    kit.fireDoc('submit', { defaultPrevented: false, target: {} });
    assert.equal(kit.bar.style.opacity, '1');
});

test('init: PN.fetch usa la galleta csrftoken y la barra', async () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    await PN.fetch('/api/x/', { method: 'POST' });
    assert.equal(kit.fetchCalls[0].options.headers['X-CSRFToken'], 'galleta9');
    assert.equal(kit.bar.style.width, '100%');
});

test('init llamado dos veces sobre la misma ventana no duplica oyentes', () => {
    const kit = fakeWindow();
    PN.init(kit.win);
    PN.init(kit.win);
    kit.fireDoc('click', linkClick('https://app.test/sales/', { dataset: { skeleton: 'lista' } }));
    kit.timers.advance(120);
    assert.equal(kit.docListeners.click.length, 1);
});

test('init: la presentación sale una vez, se cierra sola a los 2.4 s y no sale en la caja', () => {
    const kit = fakeWindow({ withIntro: true });
    PN.init(kit.win);
    assert.equal(kit.intro.hidden, false);
    kit.timers.advance(2399);
    assert.equal(kit.intro.hidden, false);
    kit.timers.advance(1);
    assert.equal(kit.intro.hidden, true);

    const second = fakeWindow({ withIntro: true, stored: { 'pn-intro': '1' } });
    PN.init(second.win);
    assert.equal(second.intro.hidden, true);

    const pos = fakeWindow({ withIntro: true, pathname: '/sales/pos/' });
    PN.init(pos.win);
    assert.equal(pos.intro.hidden, true);
});

test('init: un clic o una tecla cierran la presentación antes', () => {
    const kit = fakeWindow({ withIntro: true });
    PN.init(kit.win);
    assert.equal(kit.intro.hidden, false);
    kit.fireDoc('keydown', { key: 'Enter' });
    assert.equal(kit.intro.hidden, true);
});

test('init: con el almacenamiento bloqueado la presentación no se repite en cada página', () => {
    const kit = fakeWindow({ withIntro: true });
    Object.defineProperty(kit.win, 'sessionStorage', { get() { throw new Error('SecurityError'); } });
    PN.init(kit.win);
    assert.equal(kit.intro.hidden, true);
});
