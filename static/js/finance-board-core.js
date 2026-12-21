/*
 * Tablero de Finanzas, parte que piensa: resumen del mes, filtros, tabla y CSV.
 *
 * Todo es puro: no toca window ni document, así se prueba con node sin navegador
 * (tests/js/finance_board.test.js). `summarize` hace lo mismo que `summarize` de
 * apps/finance/board.py; las dos se comprueban con los mismos casos de tests/board_cases.json.
 * El dinero va siempre en centavos enteros.
 */
(function () {
    'use strict';

    const WINDOW_MONTHS = 6;
    const MINUS = '\u2212';

    function pad2(value) {
        return String(value).padStart(2, '0');
    }

    function localToday() {
        const now = new Date();
        return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
    }

    // El mes 'AAAA-MM' que queda `by` meses antes (negativo) o después.
    function shiftMonth(month, by) {
        const total = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + by;
        return `${String(Math.floor(total / 12)).padStart(4, '0')}-${pad2((total % 12) + 1)}`;
    }

    // Si el hecho cuenta con estos filtros: una categoría deja solo gastos; una forma de pago, solo ventas.
    function isWanted(row, branch, category, method) {
        if (branch !== null && row.b !== branch) return false;
        if (category) return row.k === 'e' && row.c === category;
        if (method) {
            if (row.k === 'e') return false;
            if (row.k === 'p') return row.c === method;
            return row.m.includes(method);
        }
        return true;
    }

    function totalOf(kind) {
        if (kind === 'i') return 'entered';
        if (kind === 'e') return 'spent';
        if (kind === 'v') return 'sales';
        return null;
    }

    function addPair(map, key, side, amount) {
        if (!map.has(key)) map.set(key, [0, 0]);
        map.get(key)[side] += amount;
    }

    function addAmount(map, key, amount) {
        map.set(key, (map.get(key) || 0) + amount);
    }

    function ranked(map) {
        return [...map.entries()]
            .sort((a, b) => (b[1] - a[1]) || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
            .map(([c, total]) => ({ c, total }));
    }

    function summarize(facts, month, filters, today) {
        const wanted = filters || {};
        const branch = wanted.branch === undefined ? null : wanted.branch;
        const category = wanted.category || '';
        const method = wanted.method || '';
        const now = today || localToday();
        const current = now.slice(0, 7) === month;
        // El mes en curso se compara con los mismos días del anterior; uno ya pasado, con el anterior completo.
        const through = current ? Number(now.slice(8, 10)) : 31;
        const before = shiftMonth(month, -1);

        const totals = {
            entered: { cur: 0, prev: 0 },
            spent: { cur: 0, prev: 0 },
            sales: { cur: 0, prev: 0 },
        };
        const byDay = new Map();
        const byMonth = new Map();
        for (let n = 1 - WINDOW_MONTHS; n <= 0; n += 1) byMonth.set(shiftMonth(month, n), [0, 0]);
        const byCategory = new Map();
        const byMethod = new Map();
        const byBranch = new Map();
        let empty = true;

        for (const row of facts) {
            if (!isWanted(row, branch, category, method)) continue;
            const day = row.d;
            const rowMonth = day.slice(0, 7);
            const total = totalOf(row.k);
            const side = row.k === 'i' ? 0 : 1;
            if ((row.k === 'i' || row.k === 'e') && byMonth.has(rowMonth)) byMonth.get(rowMonth)[side] += row.a;
            if (rowMonth === month) {
                if (total) {
                    empty = false;
                    totals[total].cur += row.a;
                }
                if (row.k === 'i' || row.k === 'e') {
                    addPair(byDay, day, side, row.a);
                    addPair(byBranch, row.b, side, row.a);
                }
                if (row.k === 'e') addAmount(byCategory, row.c, row.a);
                if (row.k === 'p') addAmount(byMethod, row.c, row.a);
            } else if (total && rowMonth === before && Number(day.slice(8, 10)) <= through) {
                totals[total].prev += row.a;
            }
        }

        const card = (values, hidden) => (hidden ? { cur: null, prev: null } : { cur: values.cur, prev: values.prev });
        const cards = {
            entered: card(totals.entered, Boolean(category)),
            spent: card(totals.spent, Boolean(method)),
            left: card({
                cur: totals.entered.cur - totals.spent.cur,
                prev: totals.entered.prev - totals.spent.prev,
            }, Boolean(category || method)),
            sales: card(totals.sales, Boolean(category)),
        };

        const [year, number] = [Number(month.slice(0, 4)), Number(month.slice(5, 7))];
        let days = new Date(Date.UTC(year, number, 0)).getUTCDate();
        if (current) days = Math.min(days, through);
        const daily = [];
        for (let day = 1; day <= days; day += 1) {
            const key = `${month}-${pad2(day)}`;
            const [entered, spent] = byDay.get(key) || [0, 0];
            daily.push({ d: key, entered, spent });
        }

        return {
            cards,
            daily,
            categories: ranked(byCategory),
            methods: ranked(byMethod),
            months: [...byMonth.entries()].map(([m, [entered, spent]]) => ({ m, entered, spent })),
            branches: [...byBranch.entries()]
                .sort((a, b) => (a[0] === null) - (b[0] === null) || (a[0] || 0) - (b[0] || 0))
                .map(([b, [entered, spent]]) => ({ b, entered, spent })),
            empty,
        };
    }

    // Cuánto cambió contra el período anterior, en %. Null si no hay con qué comparar.
    function percentChange(cur, prev) {
        if (cur === null || cur === undefined || prev === null || prev === undefined || prev === 0) return null;
        return ((cur - prev) * 100) / Math.abs(prev);
    }

    // Elegir lo mismo otra vez lo quita. Categoría y forma de pago no van juntas.
    function toggleFilter(filters, kind, value) {
        const next = { ...filters };
        if (next[kind] === value) {
            delete next[kind];
            return next;
        }
        next[kind] = value;
        if (kind === 'category') delete next.method;
        if (kind === 'method') delete next.category;
        return next;
    }

    function formatMoney(cents) {
        const rounded = Math.round(cents || 0);
        const abs = Math.abs(rounded);
        const pesos = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
        return `${rounded < 0 ? MINUS : ''}$${pesos}.${pad2(abs % 100)}`;
    }

    const CARD_LABELS = { entered: 'Entró', spent: 'Salió', left: 'Quedó', sales: 'Ventas' };

    // Una tarjeta como se ve: título, cifra, cambio y tono. Es la misma regla que card_view en board.py.
    function cardView(key, cur, prev) {
        const view = { key, label: CARD_LABELS[key], value: '—', delta: '', tone: 'flat', negative: false };
        if (cur === null || cur === undefined) return view;
        view.value = key === 'sales' ? String(cur) : formatMoney(cur);
        view.negative = key === 'left' && cur < 0;
        const change = percentChange(cur, prev);
        if (change === null) {
            view.delta = '—';
            return view;
        }
        const shown = Math.floor(Math.abs(change) + 0.5);
        if (shown === 0) {
            view.delta = 'Sin cambio contra el mes anterior';
            return view;
        }
        const up = change > 0;
        view.delta = `${up ? '▲' : '▼'} ${shown} % contra el mes anterior`;
        // Gastar más es malo; en lo demás, subir es bueno.
        view.tone = up !== (key === 'spent') ? 'good' : 'bad';
        return view;
    }

    function cardRows(cards) {
        return ['entered', 'spent', 'left', 'sales'].map((key) => cardView(key, cards[key].cur, cards[key].prev));
    }

    function plain(text) {
        return String(text === null || text === undefined ? '' : text)
            .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    }

    // Mismas reglas que summarize, para los renglones del detalle, más la búsqueda por texto
    // (sin acentos ni mayúsculas) sobre concepto, nota y sucursal.
    function filterRows(rows, filters, query) {
        const wanted = filters || {};
        const needle = plain(query).trim();
        return rows.filter((row) => {
            if (wanted.branch !== undefined && wanted.branch !== null && row.branchId !== wanted.branch) return false;
            if (wanted.category && !(row.kind === 'e' && row.cat === wanted.category)) return false;
            if (wanted.method && !(row.kind === 'i' && row.methods.includes(wanted.method))) return false;
            return !needle || plain(`${row.concept} ${row.note || ''} ${row.branch}`).includes(needle);
        });
    }

    const collator = new Intl.Collator('es', { sensitivity: 'base' });

    function compareBy(key) {
        if (key === 'cents') return (a, b) => a.cents - b.cents;
        if (key === 'concept' || key === 'branch') return (a, b) => collator.compare(a[key] || '', b[key] || '');
        return (a, b) => (a[key] < b[key] ? -1 : a[key] > b[key] ? 1 : 0);
    }

    // Estable: lo que empata se queda en el orden en que venía, también al invertir.
    function sortRows(rows, key, direction) {
        const compare = compareBy(key);
        const sign = direction === 'desc' ? -1 : 1;
        return [...rows].sort((a, b) => sign * compare(a, b));
    }

    function pageRows(rows, page, size) {
        const pages = Math.max(1, Math.ceil(rows.length / size));
        const current = Math.min(Math.max(1, page), pages);
        return { rows: rows.slice((current - 1) * size, current * size), pages, page: current };
    }

    // Una celda de texto que empieza con = + - @ se abriría como fórmula en la hoja de cálculo.
    function csvText(value) {
        let text = String(value === null || value === undefined ? '' : value);
        if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
        return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
    }

    function csvAmount(cents) {
        const rounded = Math.round(cents);
        const abs = Math.abs(rounded);
        return `${rounded < 0 ? '-' : ''}${Math.floor(abs / 100)}.${pad2(abs % 100)}`;
    }

    function toCsv(rows) {
        const lines = [['Fecha', 'Tipo', 'Concepto', 'Sucursal', 'Monto'].join(',')];
        for (const row of rows) {
            lines.push([
                csvText(row.date),
                row.kind === 'e' ? 'Salió' : 'Entró',
                csvText(row.note ? `${row.concept} - ${row.note}` : row.concept),
                csvText(row.branch),
                csvAmount(row.kind === 'e' ? -row.cents : row.cents),
            ].join(','));
        }
        return `\uFEFF${lines.join('\r\n')}`;
    }

    const FinanceBoardCore = {
        summarize, percentChange, toggleFilter, formatMoney, cardView, cardRows, filterRows, sortRows, pageRows, toCsv,
    };

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = FinanceBoardCore;
    } else if (typeof window !== 'undefined') {
        window.FinanceBoardCore = FinanceBoardCore;
    }
})();
