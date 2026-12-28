/* Báscula por puerto serie o USB-serie (Web Serial: Chrome y Edge de escritorio). */
(function (root) {
    'use strict';

    // «ST,GS,+  0.350kg», «0.350 kg», «350 g». Sin lectura estable o sin peso: null.
    function parseWeight(text) {
        const lines = String(text).split(/[\r\n]+/).filter(Boolean);
        for (let i = lines.length - 1; i >= 0; i -= 1) {
            if (/^\s*US/i.test(lines[i])) continue;   // inestable
            const found = lines[i].match(/(-?)\s*(\d+(?:\.\d+)?)\s*(kg|g)?\b/i);
            if (!found || found[1]) continue;
            const value = Number(found[2]) / (String(found[3]).toLowerCase() === 'g' ? 1000 : 1);
            if (value > 0) return Math.round(value * 1000) / 1000;
        }
        return null;
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = { parseWeight };
        return;
    }

    let port = null;

    async function read() {
        if (!port) port = await navigator.serial.requestPort();
        if (!port.readable) await port.open({ baudRate: 9600 });
        const writer = port.writable.getWriter();
        await writer.write(new TextEncoder().encode('P\r\n'));   // muchas básculas contestan a «P»
        writer.releaseLock();
        const reader = port.readable.getReader();
        const timer = setTimeout(() => reader.cancel(), 1500);
        const decoder = new TextDecoder();
        let text = '';
        try {
            while (!/\n|\r/.test(text.trimStart())) {
                const { value, done } = await reader.read();
                if (done) break;
                text += decoder.decode(value, { stream: true });
            }
        } finally {
            clearTimeout(timer);
            reader.releaseLock();
        }
        return parseWeight(text);
    }

    root.PosScale = { parseWeight, read, supported: () => 'serial' in root.navigator };
}(typeof window !== 'undefined' ? window : globalThis));
