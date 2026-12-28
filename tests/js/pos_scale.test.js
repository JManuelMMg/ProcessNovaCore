const test = require('node:test');
const assert = require('node:assert/strict');
const { parseWeight } = require('../../static/js/pos-scale.js');

test('lee kilos y gramos', () => {
    assert.equal(parseWeight('ST,GS,+  0.350kg\r\n'), 0.35);
    assert.equal(parseWeight('350 g\r\n'), 0.35);
    assert.equal(parseWeight('  1.205\r'), 1.205);
});

test('ignora lo inestable, lo negativo y el cero', () => {
    assert.equal(parseWeight('US,GS,+0.200kg\r\n'), null);
    assert.equal(parseWeight('-0.010 kg'), null);
    assert.equal(parseWeight('0.000 kg'), null);
    assert.equal(parseWeight(''), null);
});
