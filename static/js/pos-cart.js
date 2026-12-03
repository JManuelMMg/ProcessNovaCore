/*
 * Carrito de la caja: líneas, totales y lo que se envía al sincronizar.
 * Los importes salen de PosMath (cargar antes pos-math.js) y repiten las reglas de
 * apps/sales/cart.py. Ninguna función modifica el arreglo ni las líneas que recibe.
 * Una entrada no válida lanza PosCart.CartError, con un mensaje para el cajero.
 */
(function () {
    'use strict';

    const MAX_THOUSANDTHS = 999999999999;   // cantidad máxima que acepta el servidor
    const CAPTURE_UNITS = { kg: 'g', L: 'ml' };
    let lastKey = 0;

    class CartError extends Error {}

    function fail(message) {
        throw new CartError(message);
    }

    function normalizeNumber(raw) {
        return String(raw ?? '').trim().replace(',', '.');
    }

    function normalizeCode(code) {
        return String(code || '').trim().toLowerCase();
    }

    // Número no negativo escrito por el cajero, como entero con `places` decimales,
    // redondeando la mitad hacia arriba (null si no lo es). Lee los dígitos: no
    // multiplica flotantes.
    function toScaled(raw, places) {
        const match = /^(\d*)(?:\.(\d*))?$/.exec(normalizeNumber(raw));
        if (!match || !(match[1] || match[2])) return null;
        const [, whole, fraction = ''] = match;
        const scaled = Number(whole + fraction.slice(0, places).padEnd(places, '0'));
        return fraction.charAt(places) >= '5' ? scaled + 1 : scaled;
    }

    // Cantidad en la unidad base (o número de presentaciones). captureUnit: 'g' o 'ml'.
    function readQuantity(raw, { allowsDecimals = false, captureUnit = null } = {}) {
        // Un g es una milésima de kg (y un ml, de litro): ya son milésimas.
        const thousandths = toScaled(raw, captureUnit ? 0 : 3);
        if (thousandths === null) fail('Escribe una cantidad válida.');
        if (!/[1-9]/.test(normalizeNumber(raw))) fail('La cantidad debe ser mayor que cero.');
        if (thousandths === 0) fail('La cantidad mínima es 0.001.');
        if (thousandths > MAX_THOUSANDTHS) fail('La cantidad es demasiado grande.');
        if (!allowsDecimals && thousandths % 1000 !== 0) {
            fail('Solo se admiten cantidades enteras.');
        }
        return thousandths / 1000;
    }

    function captureUnitFor(baseUnit) {
        return CAPTURE_UNITS[baseUnit] || null;
    }

    function unitName(unit) {
        return unit === 'm3' ? 'm³' : unit;
    }

    // 2.000 -> '2', 0.139000 -> '0.139'
    function formatQuantity(value) {
        return Number(value).toFixed(3).replace(/\.?0+$/, '');
    }

    function describeQuantity(line) {
        const quantity = formatQuantity(line.quantity);
        return line.presentation_id === null
            ? `${quantity} ${unitName(line.unit_label)}`
            : `${quantity} × ${line.unit_label}`;
    }

    function findPresentation(product, presentationId) {
        return (product.presentations || []).find((item) => item.id === Number(presentationId));
    }

    // Como el servidor: primero presentaciones, luego código de barras o SKU del producto.
    function findByCode(products, code) {
        const wanted = normalizeCode(code);
        if (!wanted) return null;
        let found = null;
        products.forEach((product) => (product.presentations || []).forEach((presentation) => {
            if (normalizeCode(presentation.barcode) === wanted
                    && (!found || presentation.id < found.presentationId)) {
                found = { product, presentationId: presentation.id };
            }
        }));
        if (found) return found;
        const product = products.find((item) =>
            normalizeCode(item.barcode) === wanted || normalizeCode(item.sku) === wanted);
        return product ? { product, presentationId: null } : null;
    }

    // `source` es un producto o una presentación de la caché: su precio de mayoreo ya
    // considera que una presentación con precio propio no tiene descuento.
    function priceOf(source, saleType) {
        const wholesale = saleType === 'wholesale'
            && source.wholesale_price !== undefined && source.wholesale_price !== null;
        return Number(wholesale ? source.wholesale_price : source.price);
    }

    function taxRateOf(product) {
        return product.is_taxable === false ? 0 : Number(product.tax_rate) || 0;
    }

    // Tipo de precio de una línea del servidor: el que coincide con el catálogo. Si
    // coinciden los dos o ninguno, no se puede saber y se usa `fallback`.
    function saleTypeOf(unitPrice, source, fallback) {
        if (!source) return fallback;
        const retail = priceOf(source, 'pos') === Number(unitPrice);
        const wholesale = priceOf(source, 'wholesale') === Number(unitPrice);
        if (retail === wholesale) return fallback;
        return retail ? 'pos' : 'wholesale';
    }

    // Copia de la línea con sus importes. Con `amount` el total es exactamente ese.
    function priced(line, amount = null) {
        const amounts = PosMath.lineAmounts({
            unitPrice: line.unit_price,
            quantity: line.quantity,
            taxRate: line.tax_rate,
            requestedAmount: amount,
        });
        if (!amounts) fail('El importe es demasiado grande.');
        return {
            ...line,
            subtotal: amounts.subtotal,
            tax_amount: amounts.tax,
            total: amounts.total,
            requested_amount: amount === null ? null : amounts.total,
        };
    }

    // Línea por cantidad. Una presentación fraccionaria no puede partir una pieza.
    function byQuantity(line) {
        if (line.whole_base) {
            const base = Math.round(
                Math.round(line.quantity * 1000) * Math.round(line.unit_factor * 1000) / 1000,
            );
            if (base % 1000 !== 0) fail(`${line.product_name} solo admite unidades enteras.`);
        }
        return priced(line);
    }

    function byAmount(line, amount) {
        const cents = toScaled(amount, 2);
        if (!cents) fail('Escribe un monto válido.');
        if (!(line.unit_price > 0)) {
            fail('El producto no tiene precio: no se puede vender por monto.');
        }
        const money = (cents / 100).toFixed(2);
        const quantity = PosMath.quantityForAmount(money, line.unit_price);
        if (quantity === null) {
            fail(cents > line.unit_price * 100
                ? 'El monto es demasiado grande.'
                : `Con ese monto no alcanza para 0.001 ${unitName(line.unit_label)}.`);
        }
        return priced({ ...line, quantity }, money);
    }

    // Agrega 1 si no se indica cantidad ni monto. Las líneas iguales (producto y
    // presentación) se suman; cada venta por monto es una línea aparte.
    function addLine(lines, product, {
        presentationId = null, quantity, amount, saleType = 'pos',
    } = {}) {
        let presentation = null;
        if (presentationId !== null && presentationId !== '') {
            presentation = findPresentation(product, presentationId);
            if (!presentation) fail(`La presentación de ${product.name} no está disponible.`);
        }
        const allowsDecimals = !presentation && product.allows_decimals === true;
        const line = {
            key: `local-${++lastKey}`,
            product_id: product.id,
            presentation_id: presentation ? presentation.id : null,
            product_name: product.name,
            unit_label: presentation ? presentation.name : product.base_unit || 'pza',
            allows_decimals: allowsDecimals,
            unit_factor: presentation ? Number(presentation.factor) : 1,
            whole_base: product.allows_decimals !== true,
            sale_type: saleType,
            unit_price: priceOf(presentation || product, saleType),
            tax_rate: taxRateOf(product),
            requested_amount: null,
        };

        if (amount !== undefined && amount !== null) {
            if (!allowsDecimals) {
                fail('La venta por monto solo aplica a productos por peso o medida, '
                    + 'sin presentación.');
            }
            if (quantity !== undefined && quantity !== null) {
                fail('Indica una cantidad o un monto, no ambos.');
            }
            return [...lines, byAmount(line, amount)];
        }

        const added = readQuantity(quantity ?? 1, { allowsDecimals });
        const index = lines.findIndex((item) => item.requested_amount === null
            && item.product_id === line.product_id
            && item.presentation_id === line.presentation_id);
        if (index === -1) return [...lines, byQuantity({ ...line, quantity: added })];

        // La línea sumada toma el precio actual, como en el servidor.
        const sum = (Math.round(lines[index].quantity * 1000) + Math.round(added * 1000)) / 1000;
        const copy = lines.slice();
        copy[index] = byQuantity({
            ...line,
            key: lines[index].key,
            quantity: readQuantity(sum, { allowsDecimals }),
        });
        return copy;
    }

    function setQuantity(lines, index, quantity) {
        const line = lines[index];
        if (!line) fail('La línea ya no está en la venta.');
        const next = readQuantity(quantity, { allowsDecimals: line.allows_decimals });
        const copy = lines.slice();
        // La misma cantidad no cambia nada: una línea por monto lo sigue siendo.
        if (next !== line.quantity) copy[index] = byQuantity({ ...line, quantity: next });
        return copy;
    }

    function totals(lines) {
        const sum = (field) => lines.reduce(
            (cents, line) => cents + Math.round(Number(line[field]) * 100), 0,
        ) / 100;
        return { subtotal: sum('subtotal'), tax: sum('tax_amount'), total: sum('total') };
    }

    // Renglones de la venta en cola, con las cantidades en la unidad vendida.
    function toOfflineItems(lines) {
        return lines.map((line) => {
            const item = {
                product_id: line.product_id,
                quantity: line.quantity,
                sale_type: line.sale_type,
            };
            if (line.presentation_id !== null) item.presentation_id = line.presentation_id;
            if (line.requested_amount !== null) item.amount = line.requested_amount;
            return item;
        });
    }

    // Producto o presentación de la caché que corresponde a una línea.
    function sourceOf(line, product) {
        if (!product) return null;
        return line.presentation_id === null
            ? product : findPresentation(product, line.presentation_id);
    }

    // Precios del catálogo, cada línea con su tipo de venta: es lo que registrará el
    // servidor al sincronizar. Las líneas por monto ya están cobradas y no se tocan.
    function reprice(lines, products) {
        return lines.map((line) => {
            if (line.requested_amount !== null) return line;
            const product = products.find((item) => item.id === line.product_id);
            const source = sourceOf(line, product);
            if (!source) return line;
            return priced({
                ...line,
                unit_price: priceOf(source, line.sale_type),
                tax_rate: taxRateOf(product),
            });
        });
    }

    // Línea del carrito del servidor, para seguir esa venta sin conexión. El servidor no
    // dice con qué tipo de venta se agregó: se deduce del precio, o es `saleType`.
    function fromServerLine(line, products, saleType = 'pos') {
        const product = products.find((item) => item.id === line.product_id);
        const presentation = product && line.presentation_id !== null
            ? findPresentation(product, line.presentation_id) : null;
        const subtotal = Number(line.subtotal);
        let taxRate = 0;
        if (product) taxRate = taxRateOf(product);
        else if (subtotal > 0) {
            taxRate = Math.round(Number(line.tax_amount) / subtotal * 10000) / 100;
        }
        return {
            ...line,
            key: `srv-${line.id}`,
            unit_factor: presentation ? Number(presentation.factor) : 1,
            // Sin conocer el factor no se puede comprobar: lo hará el servidor.
            whole_base: Boolean(product) && product.allows_decimals !== true
                && (line.presentation_id === null || Boolean(presentation)),
            tax_rate: taxRate,
            sale_type: saleTypeOf(line.unit_price, sourceOf(line, product), saleType),
        };
    }

    // Línea que conviene dejar a la vista tras un cambio: la última que es nueva o tiene
    // otra cantidad. -1 si ninguna.
    function changedLine(before, after) {
        const known = new Map(before.map((line) => [line.key, line.quantity]));
        for (let index = after.length - 1; index >= 0; index -= 1) {
            if (known.get(after[index].key) !== after[index].quantity) return index;
        }
        return -1;
    }

    globalThis.PosCart = {
        CartError,
        addLine,
        captureUnitFor,
        changedLine,
        describeQuantity,
        findByCode,
        formatQuantity,
        fromServerLine,
        readQuantity,
        reprice,
        setQuantity,
        toOfflineItems,
        totals,
        unitName,
    };
})();
