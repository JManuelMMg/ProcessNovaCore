/* Cliente de la venta en la caja: buscador al escribir, chip del elegido y alta rápida.
   No sabe de importes ni de cobros; la caja le pide `payload()` al cobrar y `reset()` al terminar. */
(function (root) {
    'use strict';

    const MIN_CHARS = 2;
    const DELAY = 200;
    const PHONE_ERROR = 'El celular lleva de 10 a 15 dígitos, con lada.';

    function digitsOf(text) {
        return String(text || '').replace(/\D/g, '');
    }

    function phoneOk(text) {
        const count = digitsOf(text).length;
        return count >= 10 && count <= 15;
    }

    // Lo que se manda al cobrar: ningún cliente, uno elegido o uno nuevo (el servidor lo crea con la venta).
    function payloadOf(state) {
        if (state.chosen) return { customer_id: String(state.chosen.id) };
        if (state.draft) return { new_customer: { name: state.draft.name, phone: state.draft.phone } };
        return { customer_id: '' };
    }

    // «Nuevo cliente» con lo ya escrito: números son el celular; letras, el nombre.
    function prefill(text) {
        const typed = String(text || '').trim();
        const isPhone = digitsOf(typed).length >= 3 && !/[^\d\s()+-]/.test(typed);
        return isPhone ? { name: '', phone: typed } : { name: typed, phone: '' };
    }

    function detail(customer) {
        return [customer.phone, customer.last, customer.segment].filter(Boolean).join(' · ');
    }

    // `request(url)` devuelve { data } o lanza; `focusScanner()` regresa el foco al lector.
    function init({ request, focusScanner = () => {} }) {
        const byId = (id) => document.getElementById(id);
        const box = byId('customer-box');
        if (!box) return null;
        const input = byId('customer-input');
        const list = byId('customer-list');
        const chip = byId('customer-chip');
        const finder = byId('customer-finder');
        const form = byId('customer-new');
        const error = byId('customer-new-error');
        const status = byId('customer-status');
        const url = box.dataset.searchUrl;

        const state = { chosen: null, draft: null };
        let options = [];      // lo que muestra la lista; el último es «Nuevo cliente»
        let active = -1;
        let timer = null;
        let sequence = 0;      // una respuesta tardía de una búsqueda vieja se descarta

        const show = (element, on) => element.classList.toggle('hidden', !on);

        function announce(text) {
            status.textContent = text;
        }

        function closeList() {
            clearTimeout(timer);
            sequence += 1;
            options = [];
            active = -1;
            list.replaceChildren();
            show(list, false);
            input.setAttribute('aria-expanded', 'false');
            input.setAttribute('aria-activedescendant', '');
        }

        function paint() {
            const person = state.chosen || state.draft;
            show(chip, Boolean(person));
            show(finder, !person && form.classList.contains('hidden'));
            byId('customer-chip-name').textContent = state.chosen
                ? state.chosen.name : state.draft ? `${state.draft.name} (nuevo)` : '';
        }

        function setActive(index) {
            active = index;
            options.forEach((option, position) => {
                option.node.setAttribute('aria-selected', position === index ? 'true' : 'false');
                option.node.classList.toggle('bg-brand-50', position === index);
            });
            input.setAttribute('aria-activedescendant', index >= 0 ? options[index].node.id : '');
        }

        function choose(customer) {
            state.chosen = { id: customer.id, name: customer.name };
            state.draft = null;
            input.value = '';
            closeList();
            paint();
            announce(`Cliente: ${customer.name}`);
            focusScanner();
        }

        function openForm(text) {
            const start = prefill(text);
            closeList();
            byId('customer-new-name').value = start.name;
            byId('customer-new-phone').value = start.phone;
            show(error, false);
            error.textContent = '';
            input.value = '';
            show(form, true);
            paint();
            byId(start.name ? 'customer-new-phone' : 'customer-new-name').focus();
        }

        function row(id, className, content) {
            const node = document.createElement('li');
            node.id = id;
            node.className = className;
            node.setAttribute('role', 'option');
            node.setAttribute('aria-selected', 'false');
            content.forEach((child) => node.append(child));
            return node;
        }

        function line(className, text) {
            const node = document.createElement('span');
            node.className = className;
            node.textContent = text;
            return node;
        }

        function render(customers, q) {
            list.replaceChildren();
            options = customers.map((customer, index) => {
                const lines = [line('block truncate font-semibold', customer.name)];
                if (detail(customer)) lines.push(line('block truncate text-xs text-slate-500', detail(customer)));
                const node = row(`customer-opt-${index}`, 'cursor-pointer px-3 py-2 text-sm', lines);
                node.addEventListener('click', () => choose(customer));
                return { node, pick: () => choose(customer) };
            });
            const create = row('customer-opt-new', 'cursor-pointer border-t border-slate-200 px-3 py-2 text-sm font-semibold text-brand-700',
                [line('block truncate', `+ Nuevo cliente «${q}»`)]);
            create.addEventListener('click', () => openForm(q));
            options.push({ node: create, pick: () => openForm(q) });
            options.forEach((option) => list.append(option.node));
            show(list, true);
            input.setAttribute('aria-expanded', 'true');
            setActive(-1);
            announce(customers.length ? `${customers.length} clientes` : 'Ningún cliente coincide');
        }

        function renderMessage(text) {
            list.replaceChildren();
            options = [];
            const node = document.createElement('li');
            node.className = 'px-3 py-2 text-sm text-slate-600';
            node.textContent = text;
            list.append(node);
            show(list, true);
            input.setAttribute('aria-expanded', 'true');
            announce(text);
        }

        async function search(q) {
            sequence += 1;
            const mine = sequence;
            try {
                const { ok, data } = await request(`${url}?q=${encodeURIComponent(q)}`);
                if (mine !== sequence) return;
                if (ok === false || !Array.isArray(data.customers)) throw new Error('búsqueda sin respuesta');
                render(data.customers, q);
            } catch (failure) {
                if (mine !== sequence) return;
                renderMessage('No se pudo buscar. La venta puede ir sin cliente.');
            }
        }

        input.addEventListener('input', () => {
            clearTimeout(timer);
            const q = input.value.trim();
            if (q.length < MIN_CHARS) {
                closeList();
                return;
            }
            timer = setTimeout(() => search(q), DELAY);
        });

        input.addEventListener('keydown', (event) => {
            const open = !list.classList.contains('hidden');
            if (event.key === 'Escape') {
                if (open) {
                    event.preventDefault();
                    closeList();
                }
            } else if (event.key === 'ArrowDown' && options.length) {
                event.preventDefault();
                setActive((active + 1) % options.length);
            } else if (event.key === 'ArrowUp' && options.length) {
                event.preventDefault();
                setActive(active <= 0 ? options.length - 1 : active - 1);
            } else if (event.key === 'Enter' && open) {
                event.preventDefault();
                if (active >= 0) options[active].pick();
            }
        });

        document.addEventListener('click', (event) => {
            if (box.contains && !box.contains(event.target)) closeList();
        });

        function clear() {
            state.chosen = null;
            state.draft = null;
            input.value = '';
            closeList();
            show(form, false);
            paint();
            announce('');
        }

        byId('customer-remove').addEventListener('click', () => {
            clear();
            input.focus();
        });

        byId('customer-new-cancel').addEventListener('click', () => {
            show(form, false);
            paint();
            input.focus();
        });

        form.addEventListener('submit', (event) => {
            event.preventDefault();
            const name = byId('customer-new-name').value.split(/\s+/).filter(Boolean).join(' ');
            const phone = byId('customer-new-phone').value.trim();
            let problem = '';
            if (!name) problem = 'Escribe el nombre para usarlo.';
            else if (phone && !phoneOk(phone)) problem = PHONE_ERROR;
            if (problem) {
                error.textContent = problem;
                show(error, true);
                byId(name ? 'customer-new-phone' : 'customer-new-name').focus();
                return;
            }
            state.chosen = null;
            state.draft = { name, phone };
            show(form, false);
            byId('customer-new-name').blur();
            byId('customer-new-phone').blur();
            paint();
            announce(`Cliente nuevo: ${name}`);
            focusScanner();
        });

        // Quien está escribiendo un cliente no pierde el foco cuando la caja termina otra cosa.
        function busy() {
            const field = document.activeElement;
            if (field === input) return input.value.trim() !== '';
            return field === byId('customer-new-name') || field === byId('customer-new-phone');
        }

        paint();
        return { payload: () => payloadOf(state), reset: clear, busy, label: () => (state.chosen || state.draft || {}).name || '' };
    }

    const api = { init, payloadOf, prefill, phoneOk };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    root.PosCustomer = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
