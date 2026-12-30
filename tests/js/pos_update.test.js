'use strict';
// Cuándo la caja se deja recargar (templates/sales/pos.html). Se corren con:
// node --test tests/js/pos_update.test.js

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createPos, settle } = require('./pos_harness.js');

const ROOT = path.join(__dirname, '..', '..');
const HTML = fs.readFileSync(path.join(ROOT, 'templates', 'sales', 'pos.html'), 'utf8');

// Los elementos con id y los scripts de la plantilla, sin pasar por Django.
// Las comillas pueden traer «<» o «>» (un onclick): se leen enteras.
const ELEMENTS = [...HTML.matchAll(/<([a-z][a-z0-9]*)\b((?:[^<>"]|"[^"]*")*)>/g)]
    .map(([, tag, attrs]) => {
        const read = (name) => (attrs.match(new RegExp(`\\s${name}="([^"]*)"`)) || [])[1] || '';
        return { tag, id: read('id'), class: read('class'), value: read('value') };
    })
    .filter((element) => element.id && !element.id.includes('{'));
const VALUES = { 'branch-id': '1', 'branch-name': 'Centro', 'branch-choices': '1', 'payment-method': 'cash' };
ELEMENTS.forEach((element) => {
    if (element.id in VALUES) element.value = VALUES[element.id];
});
ELEMENTS.find((element) => element.id === 'customer-box').dataset = { searchUrl: '/sales/api/customers/search/' };
ELEMENTS.push({ tag: 'section', id: 'nova-panel' }, { tag: 'textarea', id: 'chat-input' });

const SCRIPTS = [...HTML.matchAll(/<script(?:\s+src="\/static\/js\/(pos-[a-z]+\.js)")?>([\s\S]*?)<\/script>/g)]
    .map(([, file, code]) => (file ? fs.readFileSync(path.join(ROOT, 'static', 'js', file), 'utf8') : code));

const product = (id, extra) => ({
    id, name: `Producto ${id}`, sku: `P${id}`, barcode: `code-${id}`, price: 10, wholesale_price: 9,
    tax_rate: 16, is_taxable: true, base_unit: 'pza', allows_decimals: false, presentations: [], ...extra,
});
const PRODUCTS = [product(1), product(2, { base_unit: 'kg', allows_decimals: true })];

async function open(options = {}) {
    const pos = await createPos({
        elements: ELEMENTS, scripts: SCRIPTS, products: PRODUCTS, branchId: 1, ...options,
    });
    pos.el('nova-panel').hidden = true;
    pos.idle = () => pos.window.PNIsIdle();
    pos.blocked = () => pos.window.PNReloadBlocked();
    // La última tecla, el último toque y el último aviso de la caja quedaron atrás.
    pos.rest = () => pos.advance(301000);
    return pos;
}

// Ni sola ni con el botón.
function assertBlocked(pos, reason) {
    pos.rest();
    assert.equal(pos.idle(), false);
    assert.match(pos.blocked(), reason);
}

// Sola no; con «Actualizar» sí: no se pierde nada de una venta.
function assertOnlyByHand(pos) {
    pos.rest();
    assert.equal(pos.idle(), false);
    assert.equal(pos.blocked(), '');
}

function assertFree(pos) {
    pos.rest();
    assert.equal(pos.idle(), true);
    assert.equal(pos.blocked(), '');
}

test('la caja recién abierta está libre', async () => {
    const pos = await open();
    assert.equal(pos.idle(), true);
    assert.equal(pos.blocked(), '');
});

test('con una venta en el servidor no se recarga, y al limpiarla sí', async () => {
    const pos = await open();
    await pos.scan('code-1');
    assertBlocked(pos, /venta en curso/);
    await pos.run('clearCart()');
    await settle();
    assertFree(pos);
});

test('con una venta guardada solo en la caja no se recarga', async () => {
    const pos = await open({ online: false });
    assertFree(pos);
    await pos.scan('code-1');
    assertBlocked(pos, /venta en curso/);
});

test('con un cambio en camino no se recarga', async () => {
    const pos = await open();
    const release = pos.server.hold('add-to-cart');
    await pos.scan('code-1');
    assertBlocked(pos, /cambiando/);
    release();
});

test('con un cambio sin confirmar no se recarga', async () => {
    const pos = await open();
    pos.server.fail('add-to-cart', 'network');
    pos.server.fail('get-cart', 'network');
    await pos.scan('code-1');
    assertBlocked(pos, /no se confirmó/i);
});

test('cobrando no se recarga', async () => {
    const pos = await open();
    await pos.scan('code-1');
    const release = pos.server.hold('checkout');
    pos.run('checkout()');
    await settle();
    assertBlocked(pos, /cobrando/);
    release();
    await settle();
    assertFree(pos);
});

test('con un cobro sin respuesta no se recarga', async () => {
    const pos = await open();
    await pos.scan('code-1');
    pos.server.fail('checkout', 'lost');
    pos.server.fail('get-cart', 'network');
    await pos.run('checkout()');
    await settle();
    assertBlocked(pos, /cobro quedó sin respuesta/);
});

test('con un cliente elegido o a medio capturar no se recarga', async () => {
    const pos = await open();
    pos.el('customer-new').classList.remove('hidden');
    assertBlocked(pos, /cliente nuevo/i);
    pos.el('customer-new-name').value = 'Ana';
    pos.el('customer-new').dispatch('submit');
    assertBlocked(pos, /cliente seleccionado/);
    pos.el('customer-remove').click();
    assertFree(pos);
});

test('con la ventana de cantidad abierta no se recarga', async () => {
    const pos = await open();
    pos.run('addProduct(2)');
    assertBlocked(pos, /ventana/i);
    pos.run('closeLineWindow()');
    assertFree(pos);
});

test('con el alta de producto abierta no se recarga', async () => {
    const pos = await open();
    pos.run('openQuickCreate("999999")');
    assertBlocked(pos, /ventana/i);
    pos.run('closeQuickCreate()');
    assertFree(pos);
});

test('con texto en un campo no se recarga sola', async () => {
    const pos = await open();
    for (const [id, typed, empty] of [
        ['barcode-scan', '750', ''], ['customer-input', 'An', ''], ['scan-quantity', '5', 1],
        ['amount-paid', '200', '0'], ['chat-input', 'hola', ''],
    ]) {
        pos.el(id).value = typed;
        assertOnlyByHand(pos);
        pos.el(id).value = empty;
        assertFree(pos);
    }
});

test('con un diálogo, Nova, la cámara o el mayoreo no se recarga sola', async () => {
    const pos = await open();

    pos.document.querySelector = (query) => (query === 'dialog[open]' ? {} : null);
    assertOnlyByHand(pos);
    pos.document.querySelector = () => null;

    pos.el('nova-panel').hidden = false;
    assertOnlyByHand(pos);
    pos.el('nova-panel').hidden = true;

    await pos.run('toggleCamera()');
    assertOnlyByHand(pos);
    await pos.run('toggleCamera()');

    pos.run('setSaleType("wholesale")');
    assertOnlyByHand(pos);
    pos.run('setSaleType("pos")');
    assertFree(pos);
});

test('espera 30 s desde la última tecla o toque', async () => {
    const pos = await open();
    for (const type of ['keydown', 'pointerdown', 'input']) {
        pos.document.dispatch(type, { key: 'a' });
        pos.advance(29000);
        assert.equal(pos.idle(), false, type);
        pos.advance(1000);
        assert.equal(pos.idle(), true, type);
    }
});

test('con otro método de pago elegido no se recarga sola', async () => {
    const pos = await open();
    for (const method of ['card_debit', 'card_credit', 'transfer', 'fiado']) {
        pos.run(`setPaymentMethod("${method}")`);
        assertOnlyByHand(pos);
        pos.run('setPaymentMethod("cash")');
        assertFree(pos);
    }
});

test('tras un aviso de la caja espera 5 minutos para recargarse sola', async () => {
    const pos = await open();
    await pos.scan('code-1');
    await pos.run('checkout()');
    await settle();
    assert.match(pos.text('scan-feedback'), /Cambio/);
    pos.advance(31000);
    assert.equal(pos.idle(), false);
    assert.equal(pos.blocked(), '');
    pos.advance(268000);
    assert.equal(pos.idle(), false);
    pos.advance(1000);
    assert.equal(pos.idle(), true);
});

test('con una cantidad escrita sin aplicar no se recarga', async () => {
    const pos = await open();
    await pos.scan('code-1');
    const release = pos.server.hold('update-item-quantity');
    pos.run('changeLine(currentLines()[0].key, { quantity: 3 })');
    await settle();
    assert.equal(pos.run('pendingChanges.length'), 0);
    assert.equal(pos.run('typedChanges'), 1);
    assertBlocked(pos, /cambiando/);
    release();
    await settle();
    assertBlocked(pos, /venta en curso/);
});

test('con un cliente existente elegido no se recarga', async () => {
    const pos = await open({ customers: [{ id: 7, name: 'Ana López' }] });
    pos.type('customer-input', 'Ana');
    await new Promise((resolve) => setTimeout(resolve, 260));  // la búsqueda espera a que se deje de escribir
    await settle();
    pos.el('customer-list').children[0].click();
    assert.equal(pos.run('posCustomer.payload().customer_id'), '7');
    assertBlocked(pos, /cliente seleccionado/);
    pos.el('customer-remove').click();
    assertFree(pos);
});
