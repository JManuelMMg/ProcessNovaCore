/*
 * Captura de una compra: buscar o escanear productos, sus renglones y el total.
 * Los datos llegan en los <script type="application/json"> de la plantilla y el
 * envío lleva los renglones en el campo oculto «lines»; el servidor vuelve a validar todo.
 */
(() => {
    'use strict';
    const products = JSON.parse(document.getElementById('products-data').textContent);
    const initial = JSON.parse(document.getElementById('lines-data').textContent);
    const byId = new Map(products.map(product => [String(product.id), product]));
    const form = document.querySelector('[data-purchase]');
    const $ = (selector, root = form) => root.querySelector(selector);
    const list = $('[data-lines]');
    const template = document.getElementById('line-template');
    const find = $('#find');
    const results = $('[data-results]');
    const money = new Intl.NumberFormat('es-MX', {style: 'currency', currency: 'MXN'});

    // Igual que en el servidor: «1,200» es mil doscientos y «2,5» es dos y medio.
    const num = value => {
        let text = String(value).replaceAll('$', '').trim();
        text = /^\d{1,3}(,\d{3})+(\.\d*)?$/.test(text) ? text.replaceAll(',', '') : text.replace(',', '.');
        const number = Number(text);
        return Number.isFinite(number) ? number : 0;
    };
    const plain = value => String(value || '').trim().toLowerCase()
        .normalize('NFD').replace(/[̀-ͯ]/g, '');

    function addLine(product, presentationId, values = {}) {
        const line = template.content.firstElementChild.cloneNode(true);
        const select = $('[data-presentation]', line);
        const choices = product.presentations.filter(item => item.active || String(item.id) === presentationId);
        line.dataset.product = product.id;
        $('[data-name]', line).textContent = product.name;
        // Los nombres los escribe el usuario: new Option los trata como texto.
        select.replaceChildren(
            ...choices.map(item => new Option(`${item.name} (${item.factor} ${product.unit})`, item.id)),
            new Option(`Por ${product.unit_label}`, ''));
        select.value = presentationId;
        $('[data-presentation-box]', line).hidden = !choices.length;
        $('[data-qty]', line).value = values.quantity || '';
        $('[data-cost]', line).value = values.cost || '';
        if (values.price) {
            $('[data-price]', line).value = values.price;
            $('[data-reprice]', line).hidden = false;
        }
        line.addEventListener('input', () => paint(line));
        // Otra presentación cuesta otra cosa: el costo se vuelve a escribir.
        select.addEventListener('change', () => { $('[data-cost]', line).value = ''; paint(line); });
        $('[data-remove]', line).addEventListener('click', () => { line.remove(); total(); });
        $('[data-ask]', line).addEventListener('click', () => {
            $('[data-reprice]', line).hidden = false;
            paint(line);
            $('[data-price]', line).focus();
        });
        list.append(line);
        paint(line);
        return line;
    }

    function paint(line) {
        const product = byId.get(line.dataset.product);
        const choice = product.presentations.find(item => String(item.id) === $('[data-presentation]', line).value);
        const factor = choice ? num(choice.factor) : 1;
        const one = choice ? choice.name.toLowerCase() : product.unit_label;
        const quantity = num($('[data-qty]', line).value);
        const cost = num($('[data-cost]', line).value);
        const before = product.cost === '' ? null : Number(product.cost);
        const price = num($('[data-price]', line).value) || Number(product.price);
        const flag = $('[data-flag]', line);

        $('[data-qty-label]', line).textContent = `Cantidad (${one})`;
        $('[data-cost-label]', line).textContent = `Costo por ${one}`;
        $('[data-price-label]', line).textContent = `Nuevo precio de venta por ${product.unit_label}`;
        $('[data-cost]', line).placeholder = before === null ? '0.00' : `antes ${(before * factor).toFixed(2)}`;
        $('[data-sum]', line).textContent = money.format(quantity * cost);

        const unit = cost / factor;
        const same = before !== null && Math.abs(unit - before) < 0.005;
        const up = before !== null && !same && unit > before;
        const loses = price > 0 && unit >= price;
        flag.hidden = true;
        let hint = '';
        if (cost > 0) {
            const word = loses ? 'Pierdes' : before === null ? '' : same ? 'Igual' : up ? 'Subió' : 'Bajó';
            flag.hidden = !word;
            flag.textContent = word;
            flag.className = `pill ${loses ? 'pill-err' : up ? 'pill-warn' : 'pill-ok'}`;
            hint = (before !== null && !same ? `Antes ${money.format(before)}, ahora ` : '')
                + `${money.format(unit)} por ${product.unit_label}.`;
            if (price > 0) {
                const rest = !loses ? ` y ganas ${money.format(price - unit)}.`
                    : unit > price ? ` y pierdes ${money.format(unit - price)}.` : ' y no ganas nada.';
                hint += ` Vendes a ${money.format(price)}${rest}`;
            }
        } else if (before !== null) {
            hint = `Antes costaba ${money.format(before * factor)} por ${one}.`;
        }
        $('[data-hint]', line).textContent = hint;
        $('[data-ask]', line).hidden = !(cost > 0 && (up || loses) && $('[data-reprice]', line).hidden);
        total();
    }

    function total() {
        let sum = 0;
        for (const line of list.children) {
            sum += Math.round(num($('[data-qty]', line).value) * num($('[data-cost]', line).value) * 100) / 100;
        }
        $('[data-total]').textContent = money.format(sum);
        $('[data-no-lines]').hidden = list.children.length > 0;
        $('[data-problem]').hidden = true;
    }

    function problem(message) {
        const box = $('[data-problem]');
        box.textContent = message;
        box.hidden = false;
    }

    // Agrega el producto; si ya estaba con la misma presentación, solo lo señala.
    function pick(product, presentationId, scanned) {
        const chosen = presentationId
            ?? String((product.presentations.find(item => item.active) || {id: ''}).id);
        const found = [...list.children].find(item => item.dataset.product === String(product.id)
            && $('[data-presentation]', item).value === chosen);
        const line = found || addLine(product, chosen);
        // Pasar otra vez el lector sobre lo mismo cuenta una pieza más.
        if (scanned) {
            const quantity = $('[data-qty]', line);
            quantity.value = found ? String((num(quantity.value) || 1) + 1) : '1';
            paint(line);
        }
        find.value = '';
        show([]);
        // Con lector de códigos el cursor se queda en el buscador para el siguiente.
        if (scanned) find.focus(); else $('[data-qty]', line).focus();
        line.scrollIntoView({block: 'nearest'});
    }

    // Primero el código de una presentación, luego el código o SKU del producto.
    function matchCode(code) {
        const wanted = plain(code);
        if (!wanted) return null;
        for (const product of products) {
            const presentation = product.presentations.find(item => plain(item.barcode) === wanted);
            if (presentation) return [product, String(presentation.id)];
        }
        const product = products.find(item => plain(item.barcode) === wanted || plain(item.sku) === wanted);
        return product ? [product, null] : null;
    }

    function search(text) {
        const wanted = plain(text);
        if (!wanted) return [];
        return products.filter(product => [product.name, product.sku, product.barcode]
            .some(value => plain(value).includes(wanted))).slice(0, 8);
    }

    function show(matches) {
        results.replaceChildren(...matches.map(product => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-secondary w-full justify-start';
            button.textContent = product.sku ? `${product.name} (${product.sku})` : product.name;
            button.addEventListener('click', () => pick(product, null, false));
            return button;
        }));
        results.hidden = !matches.length;
        $('[data-not-found]').hidden = true;
    }

    function enter() {
        const exact = matchCode(find.value);
        if (exact) return pick(exact[0], exact[1], true);
        const matches = search(find.value);
        if (matches.length) return pick(matches[0], null, false);
        $('[data-not-found]').hidden = !find.value.trim();
    }

    find.addEventListener('input', () => show(search(find.value)));
    // Enter nunca guarda la compra por accidente.
    form.addEventListener('keydown', event => {
        if (event.key !== 'Enter' || event.target.tagName !== 'INPUT') return;
        event.preventDefault();
        if (event.target === find) enter();
    });

    let scanner = null;
    const reader = document.getElementById('camera-reader');
    async function stopCamera() {
        if (scanner) await ProcessNovaScanner.stop(scanner);
        scanner = null;
        reader.hidden = true;
    }
    $('[data-camera]').addEventListener('click', async () => {
        if (!reader.hidden) return stopCamera();
        reader.hidden = false;
        try {
            scanner = await ProcessNovaScanner.start('camera-reader', async text => {
                await stopCamera();
                find.value = text;
                enter();
            });
        } catch (error) {
            reader.hidden = true;
            problem('No se pudo abrir la cámara: ' + error.message);
        }
    });

    const readRows = () => [...list.children].map(line => ({
        product: line.dataset.product,
        presentation: $('[data-presentation]', line).value,
        quantity: $('[data-qty]', line).value,
        cost: $('[data-cost]', line).value,
        price: $('[data-reprice]', line).hidden ? '' : $('[data-price]', line).value,
    }));

    // «Darlo de alta» sale de la pantalla: lo capturado se aparta y vuelve al regresar.
    const draftKey = `compra-borrador-${$('[name="order"]').value}`;
    const headerFields = ['supplier', 'new_supplier', 'branch', 'date', 'notes', 'paid'];
    const dropDraft = () => { try { sessionStorage.removeItem(draftKey); } catch { /* sin almacén */ } };
    $('[data-not-found] a').addEventListener('click', () => {
        if (!list.children.length) return;
        const header = {};
        for (const name of headerFields) {
            const input = $(`[name="${name}"]`);
            if (input) header[name] = input.value;
        }
        try { sessionStorage.setItem(draftKey, JSON.stringify({header, rows: readRows()})); } catch { /* sin almacén */ }
    });
    let draft = null;
    try { draft = JSON.parse(sessionStorage.getItem(draftKey)); } catch { /* sin almacén */ }
    dropDraft();
    for (const [name, value] of Object.entries(draft?.header || {})) {
        const input = $(`[name="${name}"]`);
        if (input) input.value = value;
    }
    // Si el navegador devuelve la página tal como estaba, el apartado sobra.
    window.addEventListener('pageshow', event => { if (event.persisted) dropDraft(); });

    const supplier = $('[name="supplier"]');
    const newSupplier = () => { $('[data-new-supplier]').hidden = supplier.value !== 'new'; };
    supplier.addEventListener('change', newSupplier);
    newSupplier();

    const paid = $('[name="paid"]');
    const buttons = form.querySelectorAll('[data-paid]');
    const choose = () => buttons.forEach(button => {
        const on = button.dataset.paid === paid.value;
        button.className = `btn ${on ? 'btn-primary' : 'btn-secondary'}`;
        button.setAttribute('aria-pressed', String(on));
    });
    buttons.forEach(button => button.addEventListener('click', () => { paid.value = button.dataset.paid; choose(); }));
    choose();

    // Un doble toque no debe guardar dos veces.
    const save = $('[data-save]');
    form.addEventListener('submit', event => {
        const rows = readRows();
        if (!rows.length || form.dataset.sent) {
            event.preventDefault();
            if (!rows.length) problem('Agrega al menos un producto.');
            return;
        }
        $('[name="lines"]').value = JSON.stringify(rows);
        form.dataset.sent = '1';
        dropDraft();
        save.textContent = 'Guardando…';
    });
    window.addEventListener('pageshow', () => { delete form.dataset.sent; save.textContent = 'Guardar compra'; });

    for (const row of draft?.rows || initial) {
        const product = byId.get(row.product);
        if (product) addLine(product, row.presentation, row);
    }
    total();
})();
