'use strict';
// Pruebas de static/js/pn-install.js. Se corren con: node --test tests/js/pn_install.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const Install = require('../../static/js/pn-install.js');

const CHROME = 'Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile Safari/537.36';
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1';
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15';

function element() {
    const listeners = {};
    return {
        hidden: true,
        opened: false,
        addEventListener(type, fn) { listeners[type] = fn; },
        showModal() { this.opened = true; },
        click() { return listeners.click && listeners.click(); },
    };
}

function page({ userAgent = CHROME, standalone = false, touch = 0 } = {}) {
    const listeners = {};
    const buttons = [element(), element()];
    const help = element();
    const win = {
        navigator: { userAgent, maxTouchPoints: touch },
        matchMedia: query => ({ matches: standalone && query === '(display-mode: standalone)' }),
        addEventListener(type, fn) { listeners[type] = fn; },
        document: {
            querySelectorAll: () => buttons,
            getElementById: id => (id === 'install-help' ? help : null),
        },
    };
    Install.init(win);
    return { buttons, help, emit: (type, event) => listeners[type] && listeners[type](event) };
}

function installPrompt() {
    const event = { prevented: false, prompts: 0 };
    event.preventDefault = () => { event.prevented = true; };
    event.prompt = async () => { event.prompts += 1; };
    return event;
}

const shown = ({ buttons }) => buttons.map(button => !button.hidden);

test('el botón no aparece si el navegador no puede instalar', () => {
    assert.deepEqual(shown(page()), [false, false]);
    assert.deepEqual(shown(page({ userAgent: MAC })), [false, false]);
});

test('cuando el navegador ofrece instalar, aparece y abre su ventana', async () => {
    const view = page();
    const offer = installPrompt();
    view.emit('beforeinstallprompt', offer);
    assert.equal(offer.prevented, true);
    assert.deepEqual(shown(view), [true, true]);
    await view.buttons[1].click();
    assert.equal(offer.prompts, 1);
    // La oferta sirve una sola vez.
    assert.deepEqual(shown(view), [false, false]);
});

test('en iPhone y iPad muestra los pasos', async () => {
    for (const options of [{ userAgent: IPHONE }, { userAgent: MAC, touch: 5 }]) {
        const view = page(options);
        assert.deepEqual(shown(view), [true, true]);
        await view.buttons[0].click();
        assert.equal(view.help.opened, true);
    }
});

test('ya instalada, el botón no aparece', () => {
    const view = page({ userAgent: IPHONE, standalone: true });
    assert.deepEqual(shown(view), [false, false]);
});

test('al terminar de instalar, el botón se quita', () => {
    const view = page();
    view.emit('beforeinstallprompt', installPrompt());
    view.emit('appinstalled', {});
    assert.deepEqual(shown(view), [false, false]);
});
