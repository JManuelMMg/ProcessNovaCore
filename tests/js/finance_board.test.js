'use strict';
// Pruebas de static/js/finance-board-core.js. Se corren con: node --test tests/js/finance_board.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Core = require('../../static/js/finance-board-core.js');

const { summarize, percentChange, toggleFilter, formatMoney, filterRows, sortRows, pageRows, toCsv } = Core;

// Los mismos casos que apps/finance/test_board.py: Python y JavaScript deben dar lo mismo.
const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'board_cases.json'), 'utf8'));

test('shared cases give the same summary as the Python side', () => {
    assert.ok(CASES.length >= 6);
    for (const item of CASES) {
        assert.deepEqual(summarize(item.facts, item.month, item.filters, item.today), item.expected, item.name);
    }
});

test('summarize does not change the facts it receives', () => {
    const item = CASES[0];
    const before = JSON.stringify(item.facts);
    summarize(item.facts, item.month, item.filters, item.today);
    assert.equal(JSON.stringify(item.facts), before);
});

test('summarize without today uses the local date', () => {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, '0');
    const month = `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
    const daily = summarize([], month).daily;
    assert.equal(daily[daily.length - 1].d, `${month}-${pad(now.getDate())}`);
});

test('percentChange compares with the previous period and is null when it cannot', () => {
    assert.equal(percentChange(18000, 8000), 125);
    assert.equal(percentChange(6500, 4000), 62.5);
    assert.equal(percentChange(4000, 8000), -50);
    assert.equal(percentChange(5, 0), null);
    assert.equal(percentChange(0, 0), null);
    assert.equal(percentChange(null, 5), null);
    assert.equal(percentChange(5, null), null);
    assert.equal(percentChange(5, undefined), null);
    // De un saldo negativo a uno positivo se ve como mejora.
    assert.equal(percentChange(1000, -1000), 200);
});

test('toggleFilter removes a repeated choice and keeps category and method apart', () => {
    assert.deepEqual(toggleFilter({}, 'branch', 2), { branch: 2 });
    assert.deepEqual(toggleFilter({ branch: 2 }, 'branch', 2), {});
    assert.deepEqual(toggleFilter({ branch: 2 }, 'branch', 1), { branch: 1 });
    assert.deepEqual(toggleFilter({ method: 'cash' }, 'category', 'rent'), { category: 'rent' });
    assert.deepEqual(toggleFilter({ category: 'rent', branch: 1 }, 'method', 'cash'), { branch: 1, method: 'cash' });
    assert.deepEqual(toggleFilter({ category: 'rent' }, 'category', 'rent'), {});

    const original = { method: 'cash', branch: 1 };
    toggleFilter(original, 'category', 'rent');
    assert.deepEqual(original, { method: 'cash', branch: 1 });
});

test('formatMoney writes pesos from cents like the money filter', () => {
    assert.equal(formatMoney(430000), '$4,300.00');
    assert.equal(formatMoney(-500), '\u2212$5.00');
    assert.equal(formatMoney(0), '$0.00');
    assert.equal(formatMoney(5), '$0.05');
    assert.equal(formatMoney(123456789), '$1,234,567.89');
    assert.equal(formatMoney(null), '$0.00');
});

const ROWS = [
    { kind: 'i', cat: 'sale', branchId: 1, methods: ['cash'], date: '2026-12-05', concept: 'Ventas de la caja', branch: 'Matriz', cents: 10000 },
    { kind: 'i', cat: 'sale', branchId: 2, methods: ['card_debit', 'cash'], date: '2026-12-06', concept: 'Ventas de la caja', branch: 'La Loma', cents: 5000 },
    { kind: 'i', cat: 'service', branchId: 1, methods: [], date: '2026-12-07', concept: 'Servicio', branch: 'Matriz', cents: 3000 },
    { kind: 'e', cat: 'merchandise', branchId: 2, methods: [], date: '2026-12-08', concept: 'Mercancía', branch: 'La Loma', cents: 2500 },
    { kind: 'e', cat: 'rent', branchId: 1, methods: [], date: '2026-12-09', concept: 'Renta', branch: 'Matriz', cents: 4000 },
];
const concepts = (rows) => rows.map((row) => row.concept);

test('filterRows follows the same rules as summarize', () => {
    assert.equal(filterRows(ROWS, {}, '').length, 5);
    assert.deepEqual(concepts(filterRows(ROWS, { branch: 2 }, '')), ['Ventas de la caja', 'Mercancía']);
    assert.deepEqual(concepts(filterRows(ROWS, { category: 'rent' }, '')), ['Renta']);
    // Una forma de pago deja solo ingresos de ventas que la incluyen: ni gastos ni ingresos a mano.
    assert.deepEqual(filterRows(ROWS, { method: 'card_debit' }, ''), [ROWS[1]]);
    assert.deepEqual(filterRows(ROWS, { method: 'cash' }, ''), [ROWS[0], ROWS[1]]);
    assert.deepEqual(concepts(filterRows(ROWS, { branch: 1, method: 'cash' }, '')), ['Ventas de la caja']);
});

test('filterRows searches concept and branch without caring for case or accents', () => {
    assert.deepEqual(concepts(filterRows(ROWS, {}, 'mercancia')), ['Mercancía']);
    assert.deepEqual(concepts(filterRows(ROWS, {}, 'MERCANCÍA')), ['Mercancía']);
    assert.deepEqual(concepts(filterRows(ROWS, {}, ' loma ')), ['Ventas de la caja', 'Mercancía']);
    assert.deepEqual(concepts(filterRows(ROWS, { branch: 2 }, 'caja')), ['Ventas de la caja']);
    assert.deepEqual(filterRows(ROWS, {}, 'no existe'), []);
});

test('sortRows orders by a column, is stable, and does not touch the input', () => {
    const before = ROWS.map((row) => row.cents);
    assert.deepEqual(sortRows(ROWS, 'cents', 'desc').map((row) => row.cents), [10000, 5000, 4000, 3000, 2500]);
    assert.deepEqual(sortRows(ROWS, 'date', 'asc').map((row) => row.date), ROWS.map((row) => row.date));
    assert.deepEqual(sortRows(ROWS, 'date', 'desc')[0], ROWS[4]);
    assert.deepEqual(ROWS.map((row) => row.cents), before);

    // Iguales en la columna: se quedan en el orden en que venían, también al invertir.
    const sameConcept = sortRows(ROWS, 'concept', 'asc').filter((row) => row.concept === 'Ventas de la caja');
    assert.deepEqual(sameConcept, [ROWS[0], ROWS[1]]);
    const reversed = sortRows(ROWS, 'concept', 'desc').filter((row) => row.concept === 'Ventas de la caja');
    assert.deepEqual(reversed, [ROWS[0], ROWS[1]]);

    assert.deepEqual(sortRows(ROWS, 'branch', 'asc').map((row) => row.branch).slice(0, 2), ['La Loma', 'La Loma']);
    assert.deepEqual(sortRows(ROWS, 'kind', 'asc').map((row) => row.kind), ['e', 'e', 'i', 'i', 'i']);
});

test('pageRows slices by page and keeps the page inside the range', () => {
    assert.deepEqual(pageRows(ROWS, 1, 2), { rows: [ROWS[0], ROWS[1]], pages: 3, page: 1 });
    assert.deepEqual(pageRows(ROWS, 3, 2), { rows: [ROWS[4]], pages: 3, page: 3 });
    assert.equal(pageRows(ROWS, 9, 2).page, 3);
    assert.equal(pageRows(ROWS, 0, 2).page, 1);
    assert.deepEqual(pageRows([], 1, 25), { rows: [], pages: 1, page: 1 });
});

test('toCsv writes a file Excel opens: BOM, header, quoted text and signed amounts', () => {
    const csv = toCsv([
        { kind: 'e', date: '2026-12-05', concept: 'Pan, "fresco"', branch: 'Matriz', cents: 4010 },
        { kind: 'i', date: '2026-12-06', concept: 'Ventas de la caja', branch: 'La Loma', cents: 10000 },
        { kind: 'i', date: '2026-12-07', concept: 'Cancelación', branch: 'Matriz', cents: -500 },
    ]);
    assert.ok(csv.startsWith('\uFEFFFecha,Tipo,Concepto,Sucursal,Monto\r\n'));
    assert.deepEqual(csv.slice(1).split('\r\n'), [
        'Fecha,Tipo,Concepto,Sucursal,Monto',
        '2026-12-05,Salió,"Pan, ""fresco""",Matriz,-40.10',
        '2026-12-06,Entró,Ventas de la caja,La Loma,100.00',
        '2026-12-07,Entró,Cancelación,Matriz,-5.00',
    ]);
});

test('toCsv does not let a text cell run as a spreadsheet formula', () => {
    const csv = toCsv([{ kind: 'e', date: '2026-12-05', concept: '=HYPERLINK("http://x")', branch: '+Matriz', cents: 100 }]);
    const [, line] = csv.slice(1).split('\r\n');
    assert.equal(line, `2026-12-05,Salió,"'=HYPERLINK(""http://x"")",'+Matriz,-1.00`);
});

// Los mismos casos que apps/finance/test_board.py (CardViewTests): la tarjeta se ve igual con o sin JavaScript.
const CARD_CASES = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'card_cases.json'), 'utf8'));

test('card view matches the Python side for every shared case', () => {
    assert.ok(CARD_CASES.length >= 9);
    for (const item of CARD_CASES) {
        const card = Core.cardView(item.key, item.cur, item.prev);
        assert.deepEqual(
            { value: card.value, delta: card.delta, tone: card.tone },
            { value: item.value, delta: item.delta, tone: item.tone },
            `${item.key} ${item.cur}/${item.prev}`,
        );
    }
});

test('card view flags a negative left and carries the label', () => {
    assert.equal(Core.cardView('left', -500, 1000).negative, true);
    assert.equal(Core.cardView('left', 0, 1000).negative, false);
    assert.equal(Core.cardView('spent', -500, 1000).negative, false);
    assert.deepEqual(['entered', 'spent', 'left', 'sales'].map((key) => Core.cardView(key, 1, 1).label),
        ['Entró', 'Salió', 'Quedó', 'Ventas']);
});

test('cardRows reads the four cards of a summary in display order', () => {
    const rows = Core.cardRows(CASES[0].expected.cards);
    assert.deepEqual(rows.map((row) => row.key), ['entered', 'spent', 'left', 'sales']);
    assert.equal(rows[0].value, '$180.00');
});

// Hallazgo del recorrido en navegador: la descripción de un gasto (la nota) también se busca y viaja al CSV.
test('search also reads the note of a row', () => {
    const rows = [
        { kind: 'e', cat: 'rent', branchId: 1, methods: [], date: '2026-12-02', concept: 'Renta', note: 'Local de la esquina', branch: 'Matriz', cents: 100 },
        { kind: 'e', cat: 'rent', branchId: 1, methods: [], date: '2026-12-03', concept: 'Renta', note: '', branch: 'Matriz', cents: 200 },
    ];
    assert.deepEqual(filterRows(rows, {}, 'ESQUINA').map((row) => row.cents), [100]);
    assert.deepEqual(filterRows(rows, {}, 'renta').map((row) => row.cents), [100, 200]);
});

test('csv puts the note after the concept and leaves rows without a note alone', () => {
    const rows = [
        { kind: 'e', concept: 'Renta', note: 'Local, esquina', branch: 'Matriz', date: '2026-12-02', cents: 150000 },
        { kind: 'i', concept: 'Ventas de la caja', note: '', branch: 'Matriz', date: '2026-12-03', cents: 5000 },
        { kind: 'e', concept: 'Otro', note: '=1+1', branch: 'Matriz', date: '2026-12-04', cents: 100 },
    ];
    const lines = toCsv(rows).replace('\uFEFF', '').split('\r\n');
    assert.equal(lines[1], '2026-12-02,Salió,"Renta - Local, esquina",Matriz,-1500.00');
    assert.equal(lines[2], '2026-12-03,Entró,Ventas de la caja,Matriz,50.00');
    // La nota que empieza con = no se vuelve fórmula: la guarda actúa sobre la celda completa.
    assert.equal(lines[3], '2026-12-04,Salió,Otro - =1+1,Matriz,-1.00');
});
