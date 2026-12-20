/*
 * Ejecuta los <script> propios de una pantalla con el DOM de mentira de la caja.
 * Las peticiones quedan en espera hasta que la prueba las responde.
 */
'use strict';

const vm = require('vm');
const { createDocument, settle } = require('./pos_harness.js');

function createPage({ elements, scripts }) {
    const document = createDocument(elements);
    const requests = [];
    const waiting = [];
    const alerts = [];
    const timers = new Map();
    let nextTimer = 1;
    const sandbox = {
        document,
        window: { location: { search: '' } },
        console: { log() {}, warn() {}, error() {} },
        alert: (message) => alerts.push(message),
        fetch: (url, options = {}) => new Promise((resolve, reject) => {
            requests.push({ url, body: JSON.parse(options.body || 'null') });
            waiting.push({ resolve, reject });
        }),
        setTimeout: (run) => { timers.set(nextTimer, run); return nextTimer++; },
        clearTimeout: (id) => { timers.delete(id); },
        Option: function Option(label, value) {
            const option = document.createElement('option');
            option.textContent = label;
            option.value = value;
            return option;
        },
        URLSearchParams,
    };
    vm.createContext(sandbox);
    scripts.forEach((code) => vm.runInContext(code, sandbox));

    const answer = async (settleRequest) => {
        settleRequest(waiting.shift());
        await settle();
    };
    return {
        document,
        requests,
        alerts,
        el: (id) => document.getElementById(id),
        run: (code) => vm.runInContext(code, sandbox),
        reply: (body, status = 200) => answer((request) => request.resolve({
            ok: status < 300, status, json: async () => body,
        })),
        // Lo que llega cuando la sesión venció o el servidor falló: HTML, no JSON.
        replyHtml: (status = 200) => answer((request) => request.resolve({
            ok: status < 300, status,
            json: async () => { throw new SyntaxError('Unexpected token <'); },
        })),
        offline: () => answer((request) => request.reject(new TypeError('Failed to fetch'))),
        runTimers: () => {
            const due = [...timers.values()];
            timers.clear();
            due.forEach((run) => run());
        },
    };
}

module.exports = { createPage, settle };
