/*
 * Cálculo de líneas con IVA incluido para la caja.
 * Repite las reglas de apps/sales/pricing.py: cualquier cambio se hace en ambos.
 *
 * Se opera con enteros (centavos, milésimas y tasa x 100). Se usa BigInt porque
 * precio x cantidad puede superar el mayor entero exacto de un número.
 * Una entrada no válida devuelve null.
 */
(function () {
    'use strict';

    const MAX_MONEY = 999999999999n;      // centavos
    const MAX_QUANTITY = 999999999999n;   // milésimas
    const MAX_TAX_RATE = 99999n;          // tasa x 100

    // Convierte un número o texto no negativo a entero con `places` decimales,
    // redondeando la mitad hacia arriba. Lee los dígitos: no multiplica flotantes.
    function toScaled(value, places, maximum) {
        if (typeof value !== 'number' && typeof value !== 'string') return null;
        const match = /^\s*([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?\s*$/i.exec(String(value));
        if (!match) return null;
        const [, sign, whole, fraction = '', exponent = '0'] = match;
        const all = whole + fraction;
        if (!all) return null;
        const digits = all.replace(/^0+/, '');
        if (!digits) return 0n;
        if (sign === '-') return null;
        // Cantidad de dígitos significativos que quedan en la parte entera.
        const point = whole.length - (all.length - digits.length) + Number(exponent) + places;
        if (point > 20) return null;
        if (point < 0) return 0n;
        let scaled = BigInt(digits.slice(0, point).padEnd(point, '0') || '0');
        if (digits.charAt(point) >= '5') scaled += 1n;
        return scaled > maximum ? null : scaled;
    }

    // División de enteros no negativos redondeando la mitad hacia arriba.
    function divide(numerator, denominator) {
        return (2n * numerator + denominator) / (2n * denominator);
    }

    function readAmount(value) {
        const cents = toScaled(value, 2, MAX_MONEY);
        return cents === 0n ? null : cents;
    }

    function lineAmounts({ unitPrice, quantity, taxRate, requestedAmount } = {}) {
        const price = toScaled(unitPrice, 2, MAX_MONEY);
        const thousandths = toScaled(quantity, 3, MAX_QUANTITY);
        const rate = toScaled(taxRate, 2, MAX_TAX_RATE);
        if (price === null || thousandths === null || rate === null) return null;

        const total = requestedAmount === undefined || requestedAmount === null
            ? divide(price * thousandths, 1000n)
            : readAmount(requestedAmount);
        if (total === null || total > MAX_MONEY) return null;

        const subtotal = divide(total * 10000n, 10000n + rate);
        return {
            subtotal: Number(subtotal) / 100,
            tax: Number(total - subtotal) / 100,
            total: Number(total) / 100,
        };
    }

    function quantityForAmount(amount, unitPrice) {
        const cents = readAmount(amount);
        const price = toScaled(unitPrice, 2, MAX_MONEY);
        if (cents === null || price === null || price === 0n) return null;
        const thousandths = divide(cents * 1000n, price);
        if (thousandths === 0n || thousandths > MAX_QUANTITY) return null;
        return Number(thousandths) / 1000;
    }

    globalThis.PosMath = { lineAmounts, quantityForAmount };
})();
