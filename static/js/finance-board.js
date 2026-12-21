/* Tablero de Finanzas: vuelve interactiva la página que el servidor ya pintó.
 *
 * El servidor escribe las tarjetas, las tablas de texto y el detalle; sin este archivo todo se lee igual.
 * Aquí se leen los hechos del mes (#board-data), se calculan los totales con FinanceBoardCore, se dibujan
 * las gráficas con FinanceCharts y un clic en una porción, barra o fila filtra todo lo demás.
 * Todo texto viene de datos del usuario (nombres de sucursal, conceptos): se escribe con textContent. */
(function () {
    'use strict';

    const Core = window.FinanceBoardCore;
    const Charts = window.FinanceCharts;
    const dataElement = document.getElementById('board-data');
    const root = document.getElementById('board');
    if (!Core || !Charts || !dataElement || !root) return;

    const data = JSON.parse(dataElement.textContent);
    const labels = data.labels;
    const PAGE_SIZE = 25;
    const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
    const FILTER_NAMES = { category: 'Categoría', method: 'Forma de pago', branch: 'Sucursal' };

    let filters = {};
    let query = '';
    let sort = { key: 'date', direction: 'desc' };
    let page = 1;

    const $ = (selector, scope) => (scope || root).querySelector(selector);
    const $$ = (selector, scope) => Array.from((scope || root).querySelectorAll(selector));
    const section = (name) => $(`[data-chart="${name}"]`);
    const money = Core.formatMoney;

    const nameOf = {
        category: (code) => labels.categories[code] || code,
        method: (code) => labels.methods[code] || code,
        branch: (code) => labels.branches[String(code)] || 'Sin sucursal',
    };
    const monthName = (code) => MONTHS[Number(String(code).slice(5, 7)) - 1] || code;

    function without(kind) {
        const next = { ...filters };
        delete next[kind];
        return next;
    }

    function summaryFor(chosen) {
        return Core.summarize(data.facts, data.month, chosen, data.today);
    }

    // ---- Texto -----------------------------------------------------------------------------------------

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function clear(node) {
        while (node.firstChild) node.removeChild(node.firstChild);
    }

    // ---- Tarjetas --------------------------------------------------------------------------------------

    function paintCards(summary) {
        for (const card of Core.cardRows(summary.cards)) {
            const box = $(`[data-kpi="${card.key}"]`);
            if (!box) continue;
            const value = $('[data-value]', box);
            value.textContent = card.value;
            value.classList.toggle('kpi-neg', card.negative);
            value.classList.toggle('kpi-off', card.value === '—');
            const delta = $('[data-delta]', box);
            delta.textContent = card.delta;
            delta.className = `kpi-delta kpi-${card.tone}`;
        }
    }

    // ---- Tablas de texto (lo mismo que dibujan las gráficas) -------------------------------------------

    function fillTable(name, rows, emptyText) {
        const table = $(`[data-table="${name}"]`);
        if (!table) return;
        const heads = $$('thead th', table).map((th) => th.textContent);
        const body = table.tBodies[0];
        clear(body);
        if (!rows.length) {
            const row = el('tr');
            const cell = el('td', null, emptyText);
            cell.colSpan = heads.length;
            row.appendChild(cell);
            body.appendChild(row);
            return;
        }
        for (const cells of rows) {
            const row = el('tr');
            cells.forEach((text, index) => {
                const cell = el('td', index ? 'num' : null, text);
                cell.setAttribute('data-th', heads[index]);
                row.appendChild(cell);
            });
            body.appendChild(row);
        }
    }

    // ---- Filas con barra (categorías, formas de pago, sucursales) --------------------------------------

    function rowButton(kind, code, selectable, active) {
        if (!selectable) return el('div', 'board-row');
        const button = el('button', 'board-row');
        button.type = 'button';
        button.setAttribute('aria-pressed', String(active));
        button.setAttribute('data-code', String(code));
        button.addEventListener('click', () => choose(kind, code));
        return button;
    }

    function bar(fraction, color) {
        const track = el('span', 'hbar');
        const fill = el('i');
        fill.style.width = `${Math.max(0, Math.min(1, fraction)) * 100}%`;
        if (color) fill.style.background = color;
        track.appendChild(fill);
        return track;
    }

    function paintList(name, items, emptyText) {
        const list = $('[data-list]', section(name));
        if (!list) return;
        clear(list);
        for (const item of items) {
            const holder = el('li');
            const button = rowButton(item.kind, item.code, item.selectable, item.active);
            if (item.color) {
                const dot = el('span', 'dot');
                dot.style.background = item.color;
                button.appendChild(dot);
            }
            const main = el('span', 'board-row-main');
            const top = el('span', 'board-row-top');
            top.appendChild(el('span', 'board-row-name', item.name));
            top.appendChild(el('span', 'board-row-value', item.value));
            main.appendChild(top);
            if (item.fraction !== undefined) main.appendChild(bar(item.fraction, item.color));
            if (item.note) main.appendChild(el('span', 'board-row-note', item.note));
            button.appendChild(main);
            holder.appendChild(button);
            list.appendChild(holder);
        }
        if (!items.length) {
            const holder = el('li', 'board-row-empty', emptyText || 'Sin datos con estos filtros.');
            list.appendChild(holder);
        }
    }

    // ---- Gráficas --------------------------------------------------------------------------------------

    function seriesOf(summary) {
        const shown = [];
        // Con un filtro que deja fuera las entradas (o las salidas), esa serie no se dibuja ni se anuncia.
        if (summary.cards.entered.cur !== null) shown.push('entered');
        if (summary.cards.spent.cur !== null) shown.push('spent');
        return shown.length ? shown : ['entered', 'spent'];
    }

    function legend(name, shown) {
        for (const item of $$('[data-series]', section(name))) item.hidden = !shown.includes(item.dataset.series);
    }

    function paintDaily(summary) {
        const shown = seriesOf(summary);
        legend('daily', shown);
        Charts.renderLine($('[data-host]', section('daily')), summary.daily, {
            series: shown, format: money,
        });
        fillTable('daily', summary.daily.map((day) => [
            String(Number(day.d.slice(8, 10))), money(day.entered), money(day.spent)]), '');
    }

    function paintMonths(summary) {
        const shown = seriesOf(summary);
        legend('months', shown);
        Charts.renderBars($('[data-host]', section('months')),
            summary.months.map((month) => ({ c: month.m, values: [month.entered, month.spent] })),
            { series: shown, format: money, labelOf: monthName });
        fillTable('months', summary.months.map((month) => [
            `${monthName(month.m)} ${month.m.slice(0, 4)}`, money(month.entered), money(month.spent)]), '');
    }

    function paintCategories(summary) {
        const host = $('[data-host]', section('categories'));
        const items = summary.categories;
        const total = items.reduce((sum, item) => sum + item.total, 0);
        const colorOf = (index) => Charts.PALETTE[index % Charts.PALETTE.length];
        if (filters.method) {
            clear(host);
            host.appendChild(el('p', 'page-sub', 'Los gastos no tienen forma de pago: quita ese filtro para verlos.'));
        } else {
            Charts.renderDonut(host, items, {
                format: money, labelOf: nameOf.category, colorOf, active: filters.category,
                onSelect: (code) => choose('category', code), totalLabel: 'Gastos',
                title: 'Gastos por categoría',
            });
        }
        paintList('categories', items.map((item, index) => ({
            kind: 'category', code: item.c, selectable: true, active: filters.category === item.c,
            name: nameOf.category(item.c), value: money(item.total), color: colorOf(index),
            note: total ? `${Math.round((item.total * 100) / total)} % del gasto` : '',
        })), filters.method ? 'Los gastos no tienen forma de pago.' : 'Todavía no hay gastos anotados este mes.');
        fillTable('categories', items.map((item) => [nameOf.category(item.c), money(item.total)]),
            'Todavía no hay gastos anotados este mes.');
    }

    function paintMethods(summary) {
        const items = summary.methods;
        const top = Math.max(0, ...items.map((item) => item.total));
        paintList('methods', items.map((item) => ({
            kind: 'method', code: item.c, selectable: true, active: filters.method === item.c,
            name: nameOf.method(item.c), value: money(item.total), fraction: top ? item.total / top : 0,
        })), filters.category ? 'Los gastos no tienen forma de pago: quita ese filtro para verlas.' : 'Todavía no hay cobros de la caja este mes.');
        fillTable('methods', items.map((item) => [nameOf.method(item.c), money(item.total)]),
            'Todavía no hay cobros de la caja este mes.');
    }

    function paintBranches(summary) {
        const block = section('branches');
        if (!block) return;
        const items = summary.branches;
        const top = Math.max(0, ...items.map((item) => item.entered));
        paintList('branches', items.map((item) => ({
            kind: 'branch', code: item.b, selectable: item.b !== null, active: filters.branch === item.b,
            name: nameOf.branch(item.b), value: `Entró ${money(item.entered)}`,
            fraction: top ? item.entered / top : 0,
            note: `Salió ${money(item.spent)} · Quedó ${money(item.entered - item.spent)}`,
        })));
        fillTable('branches', items.map((item) => [
            nameOf.branch(item.b), money(item.entered), money(item.spent), money(item.entered - item.spent)]), '');
    }

    // ---- Filtros ---------------------------------------------------------------------------------------

    function paintChips() {
        const holder = $('#board-chips');
        const hint = $('#board-hint');
        for (const old of $$('.filter-chip', holder)) old.remove();
        const kinds = Object.keys(filters);
        hint.hidden = kinds.length > 0;
        for (const kind of kinds) {
            const chip = el('span', 'filter-chip');
            chip.appendChild(el('span', null, `${FILTER_NAMES[kind]}: ${nameOf[kind](filters[kind])}`));
            const remove = el('button', null, 'Quitar filtro');
            remove.type = 'button';
            remove.setAttribute('aria-label', `Quitar filtro ${FILTER_NAMES[kind]}: ${nameOf[kind](filters[kind])}`);
            remove.addEventListener('click', () => choose(kind, filters[kind]));
            chip.appendChild(remove);
            holder.insertBefore(chip, hint);
        }
    }

    function announce(summary) {
        const kinds = Object.keys(filters);
        const text = kinds.length
            ? `Filtrado por ${kinds.map((kind) => nameOf[kind](filters[kind])).join(', ')}. `
              + Core.cardRows(summary.cards).filter((card) => card.key !== 'sales')
                  .map((card) => `${card.label} ${card.value}`).join(', ') + '.'
            : 'Sin filtros: se muestra todo el mes.';
        $('#board-live').textContent = text;
    }

    // ---- Detalle ---------------------------------------------------------------------------------------

    const detail = $('[data-detail]');
    const detailRows = detail ? $$('#board-detail-table tbody tr', detail).map((row) => ({
        el: row,
        kind: row.dataset.kind,
        cat: row.dataset.cat,
        branchId: row.dataset.branch === '' ? null : Number(row.dataset.branch),
        methods: row.dataset.methods ? row.dataset.methods.split(',') : [],
        date: row.dataset.date,
        cents: Number(row.dataset.cents),
        concept: $('[data-concept]', row).textContent,
        note: ($('[data-note]', row) || { textContent: '' }).textContent,
        branch: $('[data-branch-name]', row).textContent,
    })) : [];

    function currentRows() {
        return Core.sortRows(Core.filterRows(detailRows, filters, query), sort.key, sort.direction);
    }

    function paintDetail() {
        if (!detail) return;
        const matching = currentRows();
        const paged = Core.pageRows(matching, page, PAGE_SIZE);
        page = paged.page;
        const body = $('#board-detail-table tbody', detail);
        const visible = new Set(paged.rows);
        const shown = new Set(matching);
        // Las filas que no se ven se quedan al final, sin salir del documento.
        for (const row of matching) body.appendChild(row.el);
        for (const row of detailRows) {
            if (!shown.has(row)) body.appendChild(row.el);
            row.el.hidden = !visible.has(row);
        }
        $('[data-no-match]', detail).hidden = matching.length > 0 || detailRows.length === 0;
        const pager = $('[data-pager]', detail);
        pager.hidden = matching.length <= PAGE_SIZE;
        const first = matching.length ? (page - 1) * PAGE_SIZE + 1 : 0;
        $('[data-count]', pager).textContent = `Mostrando ${first}–${first + paged.rows.length - (matching.length ? 1 : 0)} de ${matching.length}`;
        $('[data-page]', pager).textContent = `Página ${page} de ${paged.pages}`;
        $('[data-prev]', pager).disabled = page <= 1;
        $('[data-next]', pager).disabled = page >= paged.pages;
        for (const head of $$('[data-sort-head]', detail)) {
            const active = head.dataset.sortHead === sort.key;
            if (active) head.setAttribute('aria-sort', sort.direction === 'desc' ? 'descending' : 'ascending');
            else head.removeAttribute('aria-sort');
        }
        const select = $('#board-sort', detail);
        select.value = `${sort.key}:${sort.direction}`;
        if (select.value !== `${sort.key}:${sort.direction}`) select.selectedIndex = -1;
    }

    function download() {
        const csv = Core.toCsv(currentRows());
        const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
        const link = el('a');
        link.href = url;
        link.download = `finanzas-${data.month}.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    // ---- Todo junto ------------------------------------------------------------------------------------

    function paint() {
        const focused = document.activeElement && root.contains(document.activeElement)
            ? { chart: (document.activeElement.closest('[data-chart]') || {}).dataset, code: document.activeElement.dataset.code }
            : null;
        const filtered = summaryFor(filters);
        paintCards(filtered);
        paintDaily(filtered);
        paintMonths(filtered);
        paintCategories(summaryFor(without('category')));
        paintMethods(summaryFor(without('method')));
        paintBranches(summaryFor(without('branch')));
        paintChips();
        paintDetail();
        announce(filtered);
        if (focused && focused.chart && focused.code !== undefined) {
            const again = $(`[data-chart="${focused.chart.chart}"] [data-code="${focused.code}"]`);
            if (again) again.focus();
        }
    }

    function choose(kind, value) {
        filters = Core.toggleFilter(filters, kind, value);
        page = 1;
        paint();
    }

    function wire() {
        for (const box of $$('details.board-table')) box.open = false;
        $('#board-hint').hidden = false;
        if (detail) {
            $('[data-tools]', detail).hidden = false;
            $('#board-q', detail).addEventListener('input', (event) => {
                query = event.target.value;
                page = 1;
                paintDetail();
            });
            $('#board-sort', detail).addEventListener('change', (event) => {
                const [key, direction] = event.target.value.split(':');
                sort = { key, direction };
                page = 1;
                paintDetail();
            });
            for (const button of $$('[data-sort]', detail)) {
                button.addEventListener('click', () => {
                    const key = button.dataset.sort;
                    const direction = sort.key === key
                        ? (sort.direction === 'asc' ? 'desc' : 'asc')
                        : (key === 'date' || key === 'cents' ? 'desc' : 'asc');
                    sort = { key, direction };
                    page = 1;
                    paintDetail();
                });
            }
            $('[data-prev]', detail).addEventListener('click', () => { page -= 1; paintDetail(); });
            $('[data-next]', detail).addEventListener('click', () => { page += 1; paintDetail(); });
            $('#board-csv', detail).addEventListener('click', download);
        }
        let waiting = false;
        window.addEventListener('resize', () => {
            if (waiting) return;
            waiting = true;
            window.requestAnimationFrame(() => {
                waiting = false;
                paint();
            });
        });
    }

    wire();
    paint();
})();
