'use strict';

const test = require('node:test');
const assert = require('node:assert');

const { press, initialTab, shortcuts } = require('../../static/js/pos-keypad.js');

const DECIMALS = { decimals: true };
const WHOLE = { decimals: false };

test('escribe dígitos y empieza el punto con cero', () => {
    assert.strictEqual(press('', '2', DECIMALS), '2');
    assert.strictEqual(press('2', '5', DECIMALS), '25');
    assert.strictEqual(press('', '.', DECIMALS), '0.');
    assert.strictEqual(press('0', '5', DECIMALS), '5');
});

test('no admite dos puntos, ni más de tres decimales, ni más de nueve caracteres', () => {
    assert.strictEqual(press('1.5', '.', DECIMALS), '1.5');
    assert.strictEqual(press('1.234', '5', DECIMALS), '1.234');
    assert.strictEqual(press('123456789', '1', DECIMALS), '123456789');
});

test('una pieza no admite punto', () => {
    assert.strictEqual(press('2', '.', WHOLE), '2');
});

test('borrar quita el último carácter', () => {
    assert.strictEqual(press('25', 'back', DECIMALS), '2');
    assert.strictEqual(press('', 'back', DECIMALS), '');
});

test('el modo de partida es el monto salvo que se haya elegido medida', () => {
    assert.strictEqual(initialTab(null), 'amount');
    assert.strictEqual(initialTab('cualquier cosa'), 'amount');
    assert.strictEqual(initialTab('measure'), 'measure');
});

test('los atajos dependen de lo que se está capturando', () => {
    const values = (tab, unit) => shortcuts(tab, unit).map((item) => item.value);
    assert.deepStrictEqual(values('amount', 'kg'), ['10', '20', '50']);
    assert.deepStrictEqual(values('measure', 'g'), ['100', '250', '500', '1000']);
    assert.deepStrictEqual(values('measure', 'kg'), ['0.25', '0.5', '1']);
    assert.deepStrictEqual(values('measure', 'm'), []);
});
