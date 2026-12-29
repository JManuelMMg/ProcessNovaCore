/*
 * Navegador mínimo para probar la caja y el service worker con node:
 * DOM, IndexedDB, localStorage, red y un servidor de mentira.
 * No sustituye a la prueba en un navegador real.
 */
'use strict';

const vm = require('vm');
const path = require('path');

const ORIGIN = 'http://caja.test';

require(path.join(__dirname, '..', '..', 'static', 'js', 'pos-math.js'));
let serverMath = null;
// El servidor de mentira calcula con el carrito real; se carga al usarlo.
function serverCartLogic() {
    if (!serverMath) {
        require(path.join(__dirname, '..', '..', 'static', 'js', 'pos-cart.js'));
        serverMath = globalThis.PosCart;
    }
    return serverMath;
}

const tick = () => new Promise((resolve) => setImmediate(resolve));
const clone = (value) => (value === undefined ? undefined : JSON.parse(JSON.stringify(value)));

async function settle(ticks = 150) {
    for (let i = 0; i < ticks; i += 1) await tick();
}

// ---------------------------------------------------------------- DOM

class FakeElement {
    constructor(document, tagName) {
        this.ownerDocument = document;
        this.tagName = tagName.toUpperCase();
        this.id = '';
        this.className = '';
        this.children = [];
        this.attributes = {};
        this.dataset = {};
        this.style = {};
        this.value = '';
        this.disabled = false;
        this.listeners = {};
        this.text = '';
        this.scrollTop = 0;
    }

    // Sin diseño real: una prueba puede sustituirlo para dar posiciones.
    getBoundingClientRect() { return { top: 0, bottom: 0 }; }

    get classList() {
        const names = () => this.className.split(/\s+/).filter(Boolean);
        const write = (list) => { this.className = list.join(' '); };
        return {
            contains: (name) => names().includes(name),
            add: (...added) => write([...new Set([...names(), ...added])]),
            remove: (...removed) => write(names().filter((name) => !removed.includes(name))),
            toggle: (name, force) => {
                const on = force === undefined ? !names().includes(name) : force;
                write(on ? [...new Set([...names(), name])] : names().filter((n) => n !== name));
                return on;
            },
        };
    }

    get textContent() {
        return this.text + this.children.map((child) => child.textContent).join(' ');
    }

    set textContent(value) {
        this.children = [];
        this.text = String(value ?? '');
    }

    set innerHTML(value) {
        this.children = [];
        this.text = '';
        this.ownerDocument.htmlWrites.push(String(value));
    }

    appendChild(child) {
        this.children.push(child);
        return child;
    }

    append(...children) {
        children.forEach((child) => {
            if (typeof child === 'string') {
                const text = new FakeElement(this.ownerDocument, '#text');
                text.textContent = child;
                this.children.push(text);
            } else this.children.push(child);
        });
    }

    replaceChildren(...children) {
        this.children = [];
        this.text = '';
        this.append(...children);
    }

    setAttribute(name, value) {
        this.attributes[name] = String(value);
    }

    getAttribute(name) {
        return name in this.attributes ? this.attributes[name] : null;
    }

    addEventListener(type, listener) {
        (this.listeners[type] = this.listeners[type] || []).push(listener);
    }

    dispatch(type, props = {}) {
        const event = {
            type, target: this, repeat: false, defaultPrevented: false,
            preventDefault() { this.defaultPrevented = true; },
            stopPropagation() {},
            ...props,
        };
        (this.listeners[type] || []).forEach((listener) => listener(event));
        return event;
    }

    click() {
        if (this.disabled) return;
        this.focus();
        this.dispatch('click');
    }

    focus(options) {
        this.ownerDocument.activeElement = this;
        this.focusOptions = options ? { ...options } : {};
    }

    blur() {
        if (this.ownerDocument.activeElement === this) {
            this.ownerDocument.activeElement = this.ownerDocument.body;
        }
    }

    select() {}

    findAll(predicate) {
        return this.children.flatMap((child) =>
            [...(predicate(child) ? [child] : []), ...child.findAll(predicate)]);
    }

    inputs() { return this.findAll((element) => element.tagName === 'INPUT'); }

    button(label) {
        const found = this.findAll((element) => element.tagName === 'BUTTON'
            && element.textContent.trim().startsWith(label));
        if (!found.length) throw new Error(`No hay un botón "${label}" en: ${this.textContent}`);
        return found[0];
    }
}

function createDocument(elements) {
    const document = {
        cookie: 'csrftoken=token-de-prueba',
        htmlWrites: [],
        listeners: {},
        createElement: (tag) => new FakeElement(document, tag),
        getElementById: (id) => document.byId.get(id) || null,
        querySelector: () => null,
        querySelectorAll: () => [],
        addEventListener: (type, listener) => {
            (document.listeners[type] = document.listeners[type] || []).push(listener);
        },
        dispatch: (type, props = {}) => {
            const event = { type, preventDefault() {}, ...props };
            (document.listeners[type] || []).forEach((listener) => listener(event));
        },
        byId: new Map(),
    };
    document.body = new FakeElement(document, 'body');
    document.activeElement = document.body;
    elements.forEach((spec) => {
        const element = new FakeElement(document, spec.tag);
        element.id = spec.id;
        element.className = spec.class || '';
        element.value = spec.value || '';
        element.text = spec.text || '';
        element.dataset = { ...(spec.dataset || {}) };
        document.byId.set(spec.id, element);
    });
    return document;
}

// ---------------------------------------------------------------- IndexedDB

function createIndexedDB(initial = {}) {
    const stores = new Map();
    const options = { failWrites: false };
    const addStore = (name, keyPath) => {
        stores.set(name, { keyPath, rows: new Map() });
    };
    if (initial.pendingSales) {
        addStore('products', 'id');
        addStore('pendingSales', 'offline_id');
        initial.pendingSales.forEach((row) =>
            stores.get('pendingSales').rows.set(row.offline_id, clone(row)));
        (initial.products || []).forEach((row) =>
            stores.get('products').rows.set(row.id, clone(row)));
    }

    function transaction(name, mode) {
        const store = stores.get(name);
        const tx = { error: null };
        let failed = false;
        const request = (work) => {
            const req = {};
            let result;
            if (mode === 'readwrite' && options.failWrites) {
                failed = true;
                tx.error = new Error('Sin espacio');
            } else result = work();
            setImmediate(() => {
                req.result = result;
                if (failed) {
                    req.error = tx.error;
                    if (req.onerror) req.onerror();
                } else if (req.onsuccess) req.onsuccess();
            });
            return req;
        };
        const put = (row) => request(() => {
            store.rows.set(row[store.keyPath], clone(row));
            return row[store.keyPath];
        });
        tx.objectStore = () => ({
            put,
            add: put,
            get: (key) => request(() => clone(store.rows.get(key))),
            getAll: () => request(() => [...store.rows.values()].map(clone)),
            delete: (key) => request(() => { store.rows.delete(key); }),
            clear: () => request(() => { store.rows.clear(); }),
        });
        setImmediate(() => setImmediate(() => {
            if (failed) {
                if (tx.onerror) tx.onerror();
                else if (tx.onabort) tx.onabort();
            } else if (tx.oncomplete) tx.oncomplete();
        }));
        return tx;
    }

    const db = {
        objectStoreNames: { contains: (name) => stores.has(name) },
        createObjectStore: (name, { keyPath }) => addStore(name, keyPath),
        transaction,
    };
    return {
        options,
        rows: (name) => (stores.has(name) ? [...stores.get(name).rows.values()].map(clone) : []),
        open: (url) => {
            const req = {};
            setImmediate(() => {
                req.result = db;
                if (!stores.size && req.onupgradeneeded) {
                    req.onupgradeneeded({ target: { result: db } });
                }
                req.onsuccess();
            });
            return req;
        },
    };
}

// ---------------------------------------------------------------- Servidor

function jsonResponse(body, status = 200) {
    return {
        ok: status >= 200 && status < 300, status, redirected: false,
        json: async () => clone(body),
    };
}

// Lo que devuelve la sesión vencida: la página de entrada, tras una redirección.
function htmlResponse() {
    return {
        ok: true, status: 200, redirected: true,
        json: async () => { throw new SyntaxError('Unexpected token <'); },
    };
}

function createServer(navigator, {
    products = [], cart = [], syncErrors = {}, script = {}, branchId = null, customers = [],
} = {}) {
    const server = {
        branchId,               // sucursal activa en la sesión del servidor
        products: clone(products),
        customers: clone(customers),   // los que encuentra el buscador de clientes
        newProducts: [],        // aparecen en la caché al consultarlos
        lines: [],
        requests: [],
        sales: [],
        synced: [],
        syncErrors: clone(syncErrors),  // offline_id -> mensaje
        script: clone(script),          // ruta -> respuestas forzadas, en orden
        gates: {},
        open: [],               // peticiones sin responder
        overlaps: [],           // las que salieron mientras otra seguía abierta
        nextId: 1,
    };
    const withId = (line) => ({ ...line, id: line.id || server.nextId++ });
    const find = (id) => server.products.find((product) => product.id === id);
    const cartData = () => ({
        items: server.lines.map((line) => {
            // Lo que el servidor real no envía.
            const { key, unit_factor, whole_base, tax_rate, sale_type, ...fields } = line;
            return fields;
        }),
        ...serverCartLogic().totals(server.lines),
    });
    server.lines = cart.map(withId);

    server.sent = (route) => server.requests
        .filter((request) => request.path.includes(route))
        .map((request) => request.body);
    server.paths = () => server.requests.map((request) => request.path.split('/').slice(-2)[0]);
    server.fail = (route, ...responses) => {
        server.script[route] = [...(server.script[route] || []), ...responses];
    };
    server.hold = (route) => {
        let release;
        server.gates[route] = new Promise((resolve) => { release = resolve; });
        return () => { delete server.gates[route]; release(); };
    };

    const handlers = {
        'products-cache': () => jsonResponse(
            { products: server.products, branch_id: server.branchId }),
        'get-cart': () => jsonResponse(
            server.lines.length ? cartData() : { items: [], total: 0 }),
        'add-to-cart': (body) => {
            const Cart = serverCartLogic();
            try {
                server.lines = Cart.addLine(server.lines, find(body.product_id), {
                    presentationId: body.presentation_id ?? null,
                    quantity: body.quantity,
                    amount: body.amount,
                    saleType: body.sale_type,
                }).map(withId);
            } catch (error) {
                return jsonResponse({ error: error.message }, 400);
            }
            return jsonResponse({ cart: cartData() });
        },
        'update-item-quantity': (body) => {
            const index = server.lines.findIndex((line) => line.id === body.item_id);
            if (index === -1) return jsonResponse({ error: 'La línea no está.' }, 404);
            const next = body.delta === undefined
                ? body.quantity : server.lines[index].quantity + body.delta;
            if (next <= 0) server.lines.splice(index, 1);
            else server.lines = serverCartLogic().setQuantity(server.lines, index, next);
            return jsonResponse({ success: true, cart: cartData() });
        },
        'remove-from-cart': (body) => {
            server.lines = server.lines.filter((line) => line.id !== body.item_id);
            return jsonResponse({ success: true, cart: cartData() });
        },
        'clear-cart': () => {
            server.lines = [];
            return jsonResponse({ success: true });
        },
        checkout: (body) => {
            if (!server.lines.length) {
                return jsonResponse({ error: 'No hay venta activa' }, 400);
            }
            const { total } = cartData();
            const paid = body.amount_paid || total;
            server.sales.push({ lines: server.lines, body });
            server.lines = [];
            return jsonResponse({
                success: true, sale_id: server.sales.length,
                sale_number: `V-${server.sales.length}`, total, amount_paid: paid,
                change: Math.round((paid - total) * 100) / 100,
                customer_id: body.customer_id ? Number(body.customer_id) : null,
            });
        },
        'scan-product': (body) => {
            const found = serverCartLogic().findByCode(
                [...server.products, ...server.newProducts], body.barcode);
            if (!found) return jsonResponse({ error: 'Producto no encontrado' }, 404);
            server.products.push(...server.newProducts.splice(0));
            return jsonResponse({
                product: {
                    id: found.product.id, name: found.product.name,
                    presentation_id: found.presentationId,
                },
            });
        },
        'sync-offline': (body) => jsonResponse({
            results: body.sales.map((sale) => {
                const error = server.syncErrors[sale.offline_id];
                if (error) return { offline_id: sale.offline_id, success: false, error };
                server.synced.push(sale);
                return { offline_id: sale.offline_id, success: true, sale_id: 1 };
            }),
        }),
        'quick-create': (body) => {
            const product = {
                id: 900, name: body.name, sku: body.sku || 'PN-AUTO', barcode: body.barcode,
                price: Number(body.price), wholesale_price: Number(body.price), tax_rate: 16,
                is_taxable: true, base_unit: body.base_unit,
                allows_decimals: ['kg', 'L', 'm', 'm3'].includes(body.base_unit),
                presentations: [],
            };
            server.products.push(product);
            return jsonResponse({ product, created: true });
        },
        'switch-branch': () => jsonResponse({ success: true }),
        // Busca por nombre; responde como el servidor: a lo más cinco y sin montos.
        search: (query) => {
            const wanted = String(query.q || '').toLowerCase();
            return jsonResponse({
                customers: server.customers
                    .filter((customer) => customer.name.toLowerCase().includes(wanted)).slice(0, 5),
            });
        },
    };

    server.fetch = async (url, init = {}) => {
        if (!navigator.onLine) throw new TypeError('Failed to fetch');
        const [path, query] = url.split('?');
        const route = Object.keys(handlers).find((name) => path.endsWith(`/${name}/`));
        if (!route) throw new Error(`Ruta desconocida: ${url}`);
        const body = init.body ? JSON.parse(init.body)
            : query ? Object.fromEntries(new URLSearchParams(query)) : null;
        server.requests.push({
            path: url, method: init.method || 'GET', body, headers: init.headers || {},
        });
        if (server.open.length) server.overlaps.push(`${server.open.join('+')} <- ${route}`);
        server.open.push(route);
        try {
            return await answer(route, body);
        } finally {
            server.open.splice(server.open.indexOf(route), 1);
        }
    };

    async function answer(route, body) {
        if (server.gates[route]) await server.gates[route];
        await tick();
        const forced = (server.script[route] || []).shift();
        if (forced === 'network') throw new TypeError('Failed to fetch');
        if (forced === 'html') return htmlResponse();
        // El servidor hace su trabajo, pero la respuesta no llega.
        if (forced === 'lost') {
            handlers[route](body);
            throw new TypeError('Failed to fetch');
        }
        if (forced) return jsonResponse(forced.body, forced.status);
        return handlers[route](body);
    }

    return server;
}

// ---------------------------------------------------------------- Página

function createStorage(initial = {}) {
    const values = new Map(Object.entries(initial));
    return {
        values,
        getItem: (key) => (values.has(key) ? values.get(key) : null),
        setItem: (key, value) => { values.set(key, String(value)); },
        removeItem: (key) => { values.delete(key); },
    };
}

/*
 * input: { elements, scripts, online, products, cart, storage, pendingSales, branchId }
 */
async function createPos(input) {
    const document = createDocument(input.elements);
    const navigator = { onLine: input.online !== false };
    const server = createServer(navigator, input);
    const indexedDB = createIndexedDB(input.pendingSales || !navigator.onLine
        ? { pendingSales: input.pendingSales || [], products: input.products }
        : {});
    const storage = createStorage(input.storage);
    const windowListeners = {};
    const printed = [];
    let clock = Date.parse('2026-12-01T12:00:00Z');
    class FakeDate extends Date {
        constructor(...args) {
            if (args.length) super(...args);
            else super(clock);
        }

        static now() { return clock; }
    }

    const log = (...args) => process.stderr.write(`${args.join(' ')}\n`);
    const scanner = { stopped: 0, detect: null };
    const sandbox = {
        document,
        navigator,
        indexedDB,
        localStorage: storage,
        fetch: server.fetch,
        console: { log, warn: log, error: log, info: log },
        setTimeout,
        clearTimeout,
        AbortController,
        Date: FakeDate,
        confirm: () => sandbox.confirmAnswer,
        confirmAnswer: true,
        location: { reloads: 0, reload() { this.reloads += 1; } },
        open: (url) => {
            const win = {
                url, html: '', printed: false,
                document: { write: (html) => { win.html += html; }, close() {} },
                focus() {},
                print() { win.printed = true; },
            };
            printed.push(win);
            return win;
        },
        addEventListener: (type, listener) => {
            (windowListeners[type] = windowListeners[type] || []).push(listener);
        },
        ProcessNovaScanner: {
            start: async (id, onSuccess) => {
                scanner.detect = onSuccess;
                return { id };
            },
            stop: async (active) => { if (active) scanner.stopped += 1; },
        },
    };
    sandbox.window = sandbox;
    const context = vm.createContext(sandbox);
    input.scripts.forEach((source, index) =>
        vm.runInContext(source, context, { filename: `caja-${index}.js` }));

    const pos = {
        server,
        storage,
        indexedDB,
        document,
        printed,
        scanner,
        window: sandbox,
        settle,
        run: (code) => vm.runInContext(code, context),
        el: (id) => {
            const element = document.getElementById(id);
            if (!element) throw new Error(`No existe #${id} en la página`);
            return element;
        },
        text: (id) => pos.el(id).textContent,
        visible: (id) => !pos.el(id).classList.contains('hidden'),
        cartText: () => pos.el('cart-items').textContent.replace(/\s+/g, ' ').trim(),
        advance: (milliseconds) => { clock += milliseconds; },
        pending: () => indexedDB.rows('pendingSales'),
        // Un lector escribe el código y pulsa Enter.
        enter: (id = 'barcode-scan', props = {}) =>
            pos.el(id).dispatch('keydown', { key: 'Enter', ...props }),
        scan: async (code) => {
            pos.advance(1000);
            pos.el('barcode-scan').value = code;
            pos.enter();
            await settle();
        },
        // El cajero escribe en la ventana de línea y pulsa Enter.
        type: (id, value) => {
            pos.el(id).value = value;
            pos.el(id).dispatch('input');
        },
        submit: () => pos.el('line-form').dispatch('submit'),
        change: (input_, value) => {
            input_.value = value;
            input_.dispatch('change');
        },
        setOnline: async (online) => {
            navigator.onLine = online;
            (windowListeners[online ? 'online' : 'offline'] || []).forEach((f) => f({}));
            await settle();
        },
    };

    document.dispatch('DOMContentLoaded');
    await settle();
    return pos;
}

// ---------------------------------------------------------------- Service worker

class FakeRequest {
    constructor(input, init = {}) {
        this.url = new URL(input.url || input, ORIGIN).href;
        this.mode = init.mode || input.mode || 'cors';
        this.method = init.method || input.method || 'GET';
    }
}

function createResponse(body, { status = 200, type = 'basic', redirected = false } = {}) {
    const response = {
        body, status, type, redirected,
        ok: status >= 200 && status < 300,
        clone: () => response,
        text: async () => String(body),
    };
    return response;
}

/* Carga static/sw.js. `routes`: url -> {body, ...} o 'fail'. */
function createServiceWorker(source, routes = {}) {
    const listeners = {};
    const stores = new Map();
    const state = { online: true, fetched: [] };
    const key = (request) => new URL(request.url || request, ORIGIN).href;
    const openCache = (name) => {
        if (!stores.has(name)) stores.set(name, new Map());
        const rows = stores.get(name);
        return {
            put: async (request, response) => { rows.set(key(request), response); },
            match: async (request) => rows.get(key(request)),
            // Como el real: o se guardan todos o ninguno.
            addAll: async (requests) => {
                const responses = await Promise.all(requests.map((item) => sandbox.fetch(item)));
                if (responses.some((response) => !response.ok)) {
                    throw new TypeError('addAll');
                }
                requests.forEach((item, index) => rows.set(key(item), responses[index]));
            },
        };
    };
    const caches = {
        open: async (name) => openCache(name),
        keys: async () => [...stores.keys()],
        delete: async (name) => stores.delete(name),
        match: async (request) => {
            const found = [...stores.values()].find((rows) => rows.has(key(request)));
            return found ? found.get(key(request)) : undefined;
        },
    };
    const sandbox = {
        caches,
        URL,
        Request: FakeRequest,
        Response: { error: () => createResponse(null, { status: 0, type: 'error' }) },
        console: { log() {}, warn() {}, error() {} },
        fetch: async (input, init) => {
            const request = new FakeRequest(input, init);
            state.fetched.push(request);
            const route = routes[request.url];
            if (!state.online || route === 'fail') throw new TypeError('Failed to fetch');
            if (!route) return createResponse('no existe', { status: 404 });
            // Sin CORS, otro dominio solo se puede leer como respuesta opaca.
            if (route.type === 'opaque' && request.mode !== 'no-cors') {
                throw new TypeError('CORS');
            }
            return createResponse(route.body, {
                status: route.type === 'opaque' ? 0 : route.status || 200,
                type: route.type, redirected: route.redirected,
            });
        },
        self: {
            location: new URL(`${ORIGIN}/sw.js`),
            addEventListener: (type, listener) => { listeners[type] = listener; },
            skipWaiting() {},
            clients: { claim() {} },
        },
    };
    vm.runInContext(source, vm.createContext(sandbox));

    const lifecycle = async (type) => {
        let work = Promise.resolve();
        listeners[type]({ waitUntil: (promise) => { work = promise; } });
        await work;
        await settle(20);
    };
    return {
        state,
        caches,
        stores,
        install: () => lifecycle('install'),
        activate: () => lifecycle('activate'),
        // Devuelve la respuesta, o 'sin interceptar' si la atiende el navegador.
        request: async (url, init = {}) => {
            let answer = null;
            listeners.fetch({
                request: new FakeRequest(url, init),
                respondWith: (promise) => { answer = promise; },
            });
            if (answer === null) return 'sin interceptar';
            const response = await answer;
            await settle(20);
            return response && { body: response.body, type: response.type };
        },
    };
}

module.exports = { ORIGIN, createDocument, createPos, createServiceWorker, settle };
