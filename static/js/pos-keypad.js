/* Teclado de la caja: qué texto queda al pulsar una tecla y qué atajos se ofrecen.
   No calcula importes; de eso se encargan pos-math.js y pos-cart.js. */
(function (root) {
    'use strict';

    const MAX_LENGTH = 9;
    const MAX_DECIMALS = 3;

    function press(text, key, { decimals }) {
        if (key === 'back') return text.slice(0, -1);
        if (key === '.') {
            if (!decimals || text.includes('.')) return text;
            return text ? `${text}.` : '0.';
        }
        const next = text === '0' ? key : text + key;
        const [, fraction = ''] = next.split('.');
        return next.length > MAX_LENGTH || fraction.length > MAX_DECIMALS ? text : next;
    }

    // Lo que se vende suelto suele pedirse por dinero: «deme 25 de jamón».
    function initialTab(stored) {
        return stored === 'measure' ? 'measure' : 'amount';
    }

    function shortcuts(tab, unit) {
        const list = (values, label) => values.map((value) => ({
            value: String(value), label: label(value),
        }));
        if (tab === 'amount') return list([10, 20, 50], (value) => `$${value}`);
        if (unit === 'g' || unit === 'ml') {
            return list([100, 250, 500, 1000],
                (value) => (value === 1000 ? `1 ${unit === 'g' ? 'kg' : 'L'}` : `${value} ${unit}`));
        }
        if (unit === 'kg' || unit === 'L') return list([0.25, 0.5, 1], (value) => `${value} ${unit}`);
        return [];
    }

    const api = { press, initialTab, shortcuts };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    root.PosKeypad = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
