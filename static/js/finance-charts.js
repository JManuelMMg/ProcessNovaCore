/*
 * Tablero de Finanzas, parte que dibuja: línea por día, dona y barras de los últimos meses, en SVG.
 *
 * La geometría (niceTicks, linePath, donutArcs, barRects) es pura y se prueba con node
 * (tests/js/finance_charts.test.js). Los render* son delgados: crean el SVG con createElementNS
 * y textContent, nunca con innerHTML, así un nombre de sucursal o una descripción no se ejecutan.
 * Los colores salen de los tokens de la marca (--color-*), con su valor de respaldo.
 * Las series se distinguen también por el trazo (continuo contra punteado, liso contra rayado).
 */
(function () {
    'use strict';

    function round(value) {
        return Math.round(value * 100) / 100;
    }

    // Marcas del eje vertical: de 0 hasta un valor >= max, con pasos de 1, 2 o 5 por potencias de 10.
    function niceTicks(max, count) {
        const top = Number(max);
        if (!(top > 0)) return [0, 1];
        const raw = top / Math.max(1, count || 4);
        const magnitude = 10 ** Math.floor(Math.log10(raw));
        const residual = raw / magnitude;
        // Son centavos: nunca un paso menor a uno.
        const step = Math.max(1, (residual <= 1 ? 1 : residual <= 2 ? 2 : residual <= 5 ? 5 : 10) * magnitude);
        const ticks = [];
        for (let value = 0; ; value += step) {
            ticks.push(value);
            if (value >= top) break;
        }
        return ticks;
    }

    // 'M..L..' de los valores, de izquierda a derecha, con 0 abajo y `max` arriba.
    function linePath(values, width, height, max) {
        if (!values.length) return '';
        const top = max > 0 ? max : 0;
        const x = (index) => (values.length === 1 ? width / 2 : (index * width) / (values.length - 1));
        const y = (value) => (top > 0 ? height - (Math.min(Math.max(value, 0), top) / top) * height : height);
        return values.map((value, index) => `${index ? 'L' : 'M'}${round(x(index))},${round(y(value))}`).join('');
    }

    function polar(center, radius, angle) {
        return [round(center + radius * Math.cos(angle)), round(center + radius * Math.sin(angle))];
    }

    // Una porción por elemento con total mayor a cero, empezando arriba y en el sentido del reloj.
    // El centro queda en (outer, outer). Una sola porción llena el anillo completo.
    function donutArcs(items, outer, inner) {
        const total = items.reduce((sum, item) => sum + Math.max(0, item.total), 0);
        if (!(total > 0)) return [];
        const arcs = [];
        let start = -Math.PI / 2;
        for (const item of items) {
            if (!(item.total > 0)) continue;
            const fraction = item.total / total;
            if (fraction >= 1) {
                const circle = (radius, sweep) => `M${outer - radius},${outer}`
                    + `A${radius},${radius} 0 1 ${sweep} ${outer + radius},${outer}`
                    + `A${radius},${radius} 0 1 ${sweep} ${outer - radius},${outer}Z`;
                arcs.push({ c: item.c, d: circle(outer, 1) + circle(inner, 0), fraction });
                continue;
            }
            const end = start + fraction * 2 * Math.PI;
            const large = fraction > 0.5 ? 1 : 0;
            const [x0, y0] = polar(outer, outer, start);
            const [x1, y1] = polar(outer, outer, end);
            const [x2, y2] = polar(outer, inner, end);
            const [x3, y3] = polar(outer, inner, start);
            arcs.push({
                c: item.c,
                d: `M${x0},${y0}A${outer},${outer} 0 ${large} 1 ${x1},${y1}L${x2},${y2}A${inner},${inner} 0 ${large} 0 ${x3},${y3}Z`,
                fraction,
            });
            start = end;
        }
        return arcs;
    }

    // Un grupo por mes (o lo que sea) con una barra por serie, todas con 0 abajo y `max` arriba.
    // groups: [{key, values: number[]}] -> [{key: 'grupo:serie', group, index, x, y, w, h}]
    function barRects(groups, width, height, max) {
        const rects = [];
        if (!groups.length) return rects;
        const slot = width / groups.length;
        const groupWidth = slot * 0.7;
        const gap = 2;
        groups.forEach((group, groupIndex) => {
            const bars = group.values.length;
            if (!bars) return;
            const barWidth = (groupWidth - gap * (bars - 1)) / bars;
            group.values.forEach((value, index) => {
                const tall = max > 0 ? (Math.min(Math.max(value, 0), max) / max) * height : 0;
                rects.push({
                    key: `${group.key}:${index}`,
                    group: group.key,
                    index,
                    x: round(groupIndex * slot + (slot - groupWidth) / 2 + index * (barWidth + gap)),
                    y: round(height - tall),
                    w: round(barWidth),
                    h: round(tall),
                });
            });
        });
        return rects;
    }

    // ---- Dibujo -----------------------------------------------------------------------------

    const NS = 'http://www.w3.org/2000/svg';
    const token = (name, fallback) => `var(--color-${name}, ${fallback})`;
    const COLORS = {
        ink: token('gray-900', '#1d242c'),
        mute: token('gray-500', '#5c6772'),
        grid: token('gray-200', '#d7e0e1'),
        brand: token('brand-600', '#0a7d74'),
        dark: token('gray-700', '#333d46'),
        paper: '#ffffff',
    };
    // Los colores de la dona: claros y oscuros alternados para que los vecinos se distingan.
    const PALETTE = [
        token('brand-600', '#0a7d74'), token('gray-700', '#333d46'), token('brand-300', '#7dd4ca'),
        token('gray-400', '#8d9aa1'), token('brand-800', '#07524e'), token('brand-400', '#2ec4b6'),
        token('gray-500', '#5c6772'), token('brand-200', '#b2e6df'), token('gray-800', '#252d35'),
    ];
    const SERIES = [
        { name: 'entered', dash: null },
        { name: 'spent', dash: '6 4' },
    ];
    const FONT = 11;
    let patternCount = 0;

    function node(doc, name, attributes, text) {
        const element = doc.createElementNS(NS, name);
        for (const [key, value] of Object.entries(attributes || {})) element.setAttribute(key, String(value));
        if (text !== undefined) element.textContent = text;
        return element;
    }

    function defaults(opts) {
        const settings = opts || {};
        return {
            ...settings,
            format: settings.format || ((cents) => `$${(cents / 100).toFixed(2)}`),
            labelOf: settings.labelOf || ((code) => String(code)),
            colorOf: settings.colorOf || ((index) => PALETTE[index % PALETTE.length]),
            tick: settings.tick || ((cents) => `$${Math.round(cents / 100).toLocaleString('es-MX')}`),
            names: { entered: 'Entró', spent: 'Salió', ...(settings.names || {}) },
        };
    }

    function clear(el) {
        while (el.firstChild) el.removeChild(el.firstChild);
    }

    function frame(el, width, height, title, extraClass) {
        clear(el);
        const doc = el.ownerDocument;
        const root = node(doc, 'svg', {
            viewBox: `0 0 ${width} ${height}`, width: '100%', role: 'img', focusable: 'false',
            class: `chart ${extraClass || ''}`.trim(),
        });
        root.appendChild(node(doc, 'title', {}, title));
        el.appendChild(root);
        return root;
    }

    function widthOf(el, opts) {
        return Math.max(240, Math.round(opts.width || el.clientWidth || 640));
    }

    // Líneas guía y números del eje vertical. Devuelve el margen izquierdo que hizo falta.
    function drawAxis(doc, root, plot, ticks, opts) {
        const labels = ticks.map((tick) => opts.tick(tick));
        const top = ticks[ticks.length - 1];
        const group = node(doc, 'g', { class: 'chart-axis', 'aria-hidden': 'true' });
        ticks.forEach((tick, index) => {
            const y = round(plot.top + plot.height - (tick / top) * plot.height);
            group.appendChild(node(doc, 'line', {
                x1: plot.left, x2: plot.left + plot.width, y1: y, y2: y, stroke: COLORS.grid, 'stroke-width': 1,
            }));
            group.appendChild(node(doc, 'text', {
                x: plot.left - 6, y: y + 4, 'text-anchor': 'end', 'font-size': FONT, fill: COLORS.mute,
            }, labels[index]));
        });
        root.appendChild(group);
    }

    function leftMargin(ticks, opts) {
        const longest = Math.max(...ticks.map((tick) => opts.tick(tick).length));
        return Math.ceil(10 + longest * 6.4);
    }

    function seriesShown(opts) {
        return opts.series || ['entered', 'spent'];
    }

    // «Entró y salió por día»: solo la primera palabra va con mayúscula.
    function seriesTitle(shown, names, suffix) {
        const words = shown.map((name, index) => (index ? names[name].toLowerCase() : names[name]));
        return `${words.join(' y ')} ${suffix}`;
    }

    // Día por día. daily: [{d, entered, spent}]. opts.series elige cuáles se dibujan.
    function renderLine(el, daily, opts) {
        const settings = defaults(opts);
        const doc = el.ownerDocument;
        const shown = seriesShown(settings);
        const width = widthOf(el, settings);
        const height = width < 420 ? 190 : 230;
        const max = Math.max(0, ...daily.flatMap((day) => shown.map((name) => day[name])));
        const ticks = niceTicks(max, 4);
        const top = ticks[ticks.length - 1];
        const plot = { left: leftMargin(ticks, settings), top: 10, height: height - 10 - 24 };
        plot.width = width - plot.left - 8;
        const title = settings.title || seriesTitle(shown, settings.names, 'por día');
        const root = frame(el, width, height, title, 'chart-line');
        drawAxis(doc, root, plot, ticks, settings);

        const every = Math.max(1, Math.ceil(daily.length / Math.max(2, Math.floor(plot.width / 38))));
        const labels = node(doc, 'g', { 'aria-hidden': 'true' });
        daily.forEach((day, index) => {
            if (index % every) return;
            const x = daily.length === 1 ? plot.width / 2 : (index * plot.width) / (daily.length - 1);
            labels.appendChild(node(doc, 'text', {
                x: round(plot.left + x), y: height - 6, 'text-anchor': 'middle', 'font-size': FONT, fill: COLORS.mute,
            }, String(Number(day.d.slice(8)))));
        });
        root.appendChild(labels);

        const drawing = node(doc, 'g', { transform: `translate(${plot.left},${plot.top})`, 'aria-hidden': 'true' });
        shown.forEach((name) => {
            const values = daily.map((day) => day[name]);
            const path = linePath(values, plot.width, plot.height, top);
            const spent = name === 'spent';
            if (!spent && daily.length > 1) {
                drawing.appendChild(node(doc, 'path', {
                    d: `${path}L${plot.width},${plot.height}L0,${plot.height}Z`, fill: COLORS.brand, opacity: 0.1,
                }));
            }
            drawing.appendChild(node(doc, 'path', {
                d: path, fill: 'none', stroke: spent ? COLORS.dark : COLORS.brand, 'stroke-width': 2.5,
                'stroke-linejoin': 'round', 'stroke-linecap': 'round',
                ...(spent ? { 'stroke-dasharray': '6 4' } : {}),
            }));
            if (daily.length === 1) {
                const [cx, cy] = path.slice(1).split(',').map(Number);
                drawing.appendChild(node(doc, 'circle', { cx, cy, r: 4, fill: spent ? COLORS.dark : COLORS.brand }));
            }
        });
        root.appendChild(drawing);

        // Al pasar el cursor o tocar un día, el texto de ese día (también para lector de pantalla).
        const slot = plot.width / Math.max(1, daily.length);
        daily.forEach((day, index) => {
            const text = [settings.labelOf(day.d), ...shown.map((name) => `${settings.names[name]} ${settings.format(day[name])}`)];
            const hit = node(doc, 'rect', {
                x: round(plot.left + index * slot), y: plot.top, width: round(slot), height: plot.height,
                fill: 'transparent', class: 'chart-day',
            });
            hit.appendChild(node(doc, 'title', {}, text.join(' · ')));
            root.appendChild(hit);
        });
        return root;
    }

    function makeSelectable(element, code, opts, label) {
        const pressed = opts.active !== undefined && opts.active !== null && opts.active === code;
        element.setAttribute('role', 'button');
        element.setAttribute('tabindex', '0');
        element.setAttribute('aria-pressed', String(pressed));
        element.setAttribute('aria-label', label);
        element.setAttribute('class', 'chart-hit');
        element.setAttribute('data-code', String(code));
        element.style.cursor = 'pointer';
        const select = () => { if (opts.onSelect) opts.onSelect(code); };
        element.addEventListener('click', select);
        element.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                select();
            }
        });
        return pressed;
    }

    // Dona. items: [{c, total}]. Una porción se puede elegir con clic, Enter o Espacio.
    function renderDonut(el, items, opts) {
        const settings = defaults(opts);
        const doc = el.ownerDocument;
        const size = Math.min(220, widthOf(el, settings));
        const outer = size / 2 - 2;
        const inner = round(outer * 0.62);
        const sum = items.reduce((total, item) => total + Math.max(0, item.total), 0);
        const arcs = donutArcs(items, outer, inner);
        const title = settings.title || `${settings.totalLabel || 'Total'}: ${settings.format(sum)}`;
        const root = frame(el, size, size, title, 'chart-donut');
        root.setAttribute('width', String(size));
        const hasActive = settings.active !== undefined && settings.active !== null && settings.active !== '';
        arcs.forEach((arc) => {
            const index = items.findIndex((item) => item.c === arc.c);
            const percent = Math.round(arc.fraction * 100);
            const slice = node(doc, 'g');
            const pressed = makeSelectable(
                slice, arc.c, settings, `${settings.labelOf(arc.c)}: ${settings.format(items[index].total)}, ${percent} %`);
            slice.appendChild(node(doc, 'path', {
                d: arc.d, 'fill-rule': 'evenodd', fill: settings.colorOf(index),
                stroke: pressed ? COLORS.ink : COLORS.paper, 'stroke-width': pressed ? 3 : 2,
                opacity: hasActive && !pressed ? 0.35 : 1,
            }));
            slice.appendChild(node(doc, 'title', {}, `${settings.labelOf(arc.c)} · ${settings.format(items[index].total)} · ${percent} %`));
            root.appendChild(slice);
        });
        const center = node(doc, 'g', { 'aria-hidden': 'true', 'text-anchor': 'middle' });
        center.appendChild(node(doc, 'text', { x: size / 2, y: size / 2 - 2, 'font-size': 12, fill: COLORS.mute }, settings.totalLabel || 'Total'));
        center.appendChild(node(doc, 'text', {
            x: size / 2, y: size / 2 + 16, 'font-size': 15, 'font-weight': 700, fill: COLORS.ink,
        }, settings.format(sum)));
        root.appendChild(center);
        return root;
    }

    // Barras verticales agrupadas. groups: [{c, values: [entró, salió]}], opts.series elige cuáles.
    function renderBars(el, groups, opts) {
        const settings = defaults(opts);
        const doc = el.ownerDocument;
        const shown = seriesShown(settings);
        const index = (name) => SERIES.findIndex((series) => series.name === name);
        const width = widthOf(el, settings);
        const height = 210;
        const data = groups.map((group) => ({ key: group.c, values: shown.map((name) => group.values[index(name)]) }));
        const max = Math.max(0, ...data.flatMap((group) => group.values));
        const ticks = niceTicks(max, 4);
        const top = ticks[ticks.length - 1];
        const plot = { left: leftMargin(ticks, settings), top: 10, height: height - 10 - 24 };
        plot.width = width - plot.left - 8;
        const title = settings.title || seriesTitle(shown, settings.names, 'por mes');
        const root = frame(el, width, height, title, 'chart-bars');
        drawAxis(doc, root, plot, ticks, settings);

        patternCount += 1;
        const patternId = `chart-hatch-${patternCount}`;
        const defs = node(doc, 'defs');
        const pattern = node(doc, 'pattern', {
            id: patternId, width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)',
        });
        pattern.appendChild(node(doc, 'rect', { width: 6, height: 6, fill: COLORS.paper }));
        pattern.appendChild(node(doc, 'rect', { width: 3, height: 6, fill: COLORS.dark }));
        defs.appendChild(pattern);
        root.appendChild(defs);

        const drawing = node(doc, 'g', { transform: `translate(${plot.left},${plot.top})` });
        const hasActive = settings.active !== undefined && settings.active !== null && settings.active !== '';
        const slot = plot.width / Math.max(1, groups.length);
        const rects = barRects(data, plot.width, plot.height, top);
        groups.forEach((group, groupIndex) => {
            const holder = node(doc, 'g');
            const label = `${settings.labelOf(group.c)}: ${shown.map((name) => `${settings.names[name]} ${settings.format(group.values[index(name)])}`).join(', ')}`;
            let pressed = false;
            if (settings.onSelect) pressed = makeSelectable(holder, group.c, settings, label);
            holder.appendChild(node(doc, 'title', {}, label));
            rects.filter((rect) => rect.group === group.c).forEach((rect) => {
                const spent = shown[rect.index] === 'spent';
                holder.appendChild(node(doc, 'rect', {
                    x: rect.x, y: rect.y, width: rect.w, height: Math.max(rect.h, 0), rx: 3,
                    fill: spent ? `url(#${patternId})` : COLORS.brand,
                    stroke: spent ? COLORS.dark : 'none', 'stroke-width': spent ? 1.5 : 0,
                    opacity: hasActive && !pressed ? 0.35 : 1,
                }));
            });
            drawing.appendChild(holder);
            drawing.appendChild(node(doc, 'text', {
                x: round(groupIndex * slot + slot / 2), y: plot.height + 16, 'text-anchor': 'middle',
                'font-size': FONT, fill: COLORS.mute, 'aria-hidden': 'true',
            }, settings.labelOf(group.c)));
        });
        root.appendChild(drawing);
        return root;
    }

    const FinanceCharts = {
        niceTicks, linePath, donutArcs, barRects, renderLine, renderDonut, renderBars, PALETTE,
    };

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = FinanceCharts;
    } else if (typeof window !== 'undefined') {
        window.FinanceCharts = FinanceCharts;
    }
})();
