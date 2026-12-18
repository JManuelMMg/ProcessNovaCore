const test = require('node:test');
const assert = require('node:assert/strict');

const { unitToSuggest } = require('../../static/js/pn-unit-suggest.js');

const available = ['pza', 'kg', 'L'];

test('sugiere la unidad de la categoría si nadie ha tocado el selector', () => {
    assert.equal(unitToSuggest({ categoryUnit: 'kg', touched: false, available }), 'kg');
});

test('no pisa la unidad que la persona ya eligió', () => {
    assert.equal(unitToSuggest({ categoryUnit: 'kg', touched: true, available }), null);
});

test('sin unidad en la categoría no sugiere nada', () => {
    assert.equal(unitToSuggest({ categoryUnit: '', touched: false, available }), null);
    assert.equal(unitToSuggest({ categoryUnit: undefined, touched: false, available }), null);
});

test('no sugiere una unidad que el selector no ofrece', () => {
    assert.equal(unitToSuggest({ categoryUnit: 'm3', touched: false, available }), null);
});
