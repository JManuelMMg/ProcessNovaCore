'use strict';
// Pruebas de la geometría de static/js/finance-charts.js. Se corren con: node --test tests/js/finance_charts.test.js
// El dibujo con el DOM se verifica en el navegador.
const test = require('node:test');
const assert = require('node:assert/strict');
const { niceTicks, linePath, donutArcs, barRects } = require('../../static/js/finance-charts.js');

test('niceTicks starts at zero, reaches the maximum and steps by 1, 2 or 5 times a power of ten', () => {
    const ticks = niceTicks(18000, 4);
    assert.equal(ticks[0], 0);
    assert.ok(ticks[ticks.length - 1] >= 18000);
    const step = ticks[1] - ticks[0];
    ticks.forEach((tick, i) => assert.equal(tick, i * step));
    assert.ok([1, 2, 5].includes(step / 10 ** Math.floor(Math.log10(step))));
    assert.deepEqual(niceTicks(18000, 4), [0, 5000, 10000, 15000, 20000]);
    assert.deepEqual(niceTicks(7, 4), [0, 2, 4, 6, 8]);
    assert.deepEqual(niceTicks(100, 4), [0, 50, 100]);
});

test('niceTicks does not break with no data and never uses a step under one cent', () => {
    assert.deepEqual(niceTicks(0, 4), [0, 1]);
    assert.deepEqual(niceTicks(-5, 4), [0, 1]);
    assert.deepEqual(niceTicks(1, 4), [0, 1]);
    assert.deepEqual(niceTicks(NaN, 4), [0, 1]);
});

test('linePath draws M then L commands from the bottom left, scaled to the maximum', () => {
    const path = linePath([0, 10, 5], 100, 50, 10);
    assert.equal(path, 'M0,50L50,0L100,25');
    assert.ok(path.startsWith('M0,50'));
    assert.ok(path.endsWith('L100,25'));
});

test('linePath handles empty, single and flat data without NaN', () => {
    assert.equal(linePath([], 100, 50, 10), '');
    assert.equal(linePath([4], 100, 50, 10), 'M50,30');
    assert.equal(linePath([0, 0, 0], 100, 50, 0), 'M0,50L50,50L100,50');
    // Un valor que pasa del máximo no se sale de la gráfica.
    assert.equal(linePath([20], 100, 50, 10), 'M50,0');
    assert.ok(!/NaN/.test(linePath([1, 2, 3], 100, 50, 3)));
});

test('donutArcs gives each slice its fraction of the total', () => {
    const arcs = donutArcs([{ c: 'a', total: 3 }, { c: 'b', total: 1 }], 50, 30);
    assert.deepEqual(arcs.map((arc) => [arc.c, arc.fraction]), [['a', 0.75], ['b', 0.25]]);
    assert.equal(arcs.reduce((sum, arc) => sum + arc.fraction, 0), 1);
    arcs.forEach((arc) => {
        assert.ok(arc.d.startsWith('M'));
        assert.ok(!/NaN/.test(arc.d));
    });
});

test('donutArcs fills the whole ring for a single slice and returns nothing without a total', () => {
    const [only] = donutArcs([{ c: 'a', total: 7 }], 50, 30);
    assert.equal(only.fraction, 1);
    assert.equal((only.d.match(/A/g) || []).length, 4);
    assert.ok(!/NaN/.test(only.d));
    assert.deepEqual(donutArcs([], 50, 30), []);
    assert.deepEqual(donutArcs([{ c: 'a', total: 0 }], 50, 30), []);
    // Una porción en cero no dibuja nada y no le quita lugar a las demás.
    assert.deepEqual(donutArcs([{ c: 'a', total: 0 }, { c: 'b', total: 2 }], 50, 30).map((arc) => arc.c), ['b']);
});

test('barRects lays out one group per slot, with the bars side by side', () => {
    const rects = barRects([{ key: 'nov', values: [10, 5] }, { key: 'dic', values: [0, 10] }], 200, 100, 10);
    assert.deepEqual(rects.map((rect) => rect.key), ['nov:0', 'nov:1', 'dic:0', 'dic:1']);
    const [novIn, novOut, decIn, decOut] = rects;
    // Un valor igual al máximo llena la altura; la mitad, la mitad; cero, nada.
    assert.deepEqual([novIn.y, novIn.h], [0, 100]);
    assert.deepEqual([novOut.y, novOut.h], [50, 50]);
    assert.deepEqual([decIn.y, decIn.h], [100, 0]);
    assert.deepEqual([decOut.y, decOut.h], [0, 100]);
    assert.ok(novIn.x < novOut.x && novOut.x < decIn.x && decIn.x < decOut.x);
    rects.forEach((rect) => {
        assert.ok(rect.w > 0);
        assert.ok(rect.x >= 0 && rect.x + rect.w <= 200);
    });
});

test('barRects copes with no groups, a zero maximum and values past the maximum', () => {
    assert.deepEqual(barRects([], 200, 100, 10), []);
    const flat = barRects([{ key: 'a', values: [5] }], 100, 40, 0);
    assert.deepEqual([flat[0].y, flat[0].h], [40, 0]);
    const over = barRects([{ key: 'a', values: [50, -5] }], 100, 40, 10);
    assert.deepEqual([over[0].y, over[0].h], [0, 40]);
    assert.deepEqual([over[1].y, over[1].h], [40, 0]);
});
