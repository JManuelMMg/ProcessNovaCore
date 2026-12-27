/* Ticket de una venta cobrada sin conexión: el servidor no puede armarlo todavía. */
(function (root) {
    'use strict';

    const escape = (value) => String(value ?? '').replace(/[&<>"']/g,
        (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
    const money = (value) => '$' + Number(value || 0).toFixed(2).replace(/\B(?=(\d{3})+\.)/g, ',');
    const row = (left, right, extra = '') => `<div class="row${extra}"><span>${escape(left)}</span><span>${escape(right)}</span></div>`;

    function html(header, sale) {
        const paper = header.paper === '58' ? ' w58' : '';
        return `<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Ticket sin conexión</title><style>
*{box-sizing:border-box;margin:0;padding:0}body{font:12px/1.4 ui-monospace,Consolas,monospace;color:#000}
.ticket{width:72mm;max-width:100%;margin:0 auto;padding:4mm}.ticket.w58{width:48mm;padding:2mm;font-size:10px}
h1{font-size:1.3em;overflow-wrap:anywhere}.center{text-align:center}img{display:block;max-width:100%;max-height:25mm;margin:0 auto 4px}
.row{display:flex;justify-content:space-between;gap:8px}.row>span:first-child{min-width:0;overflow-wrap:anywhere}.row>span:last-child{white-space:nowrap}
.total{font-size:1.25em;font-weight:700}hr{border:0;border-top:1px dashed #000;margin:6px 0}p{white-space:pre-line;overflow-wrap:anywhere}
@page{margin:0}</style></head><body><main class="ticket${paper}">
<div class="center">${header.logo ? `<img alt="" src="${escape(header.logo)}">` : ''}<h1>${escape(header.name)}</h1>${header.lines.map((line) => `<p>${escape(line)}</p>`).join('')}</div>
<hr><p>Venta sin conexión: el folio se asigna al sincronizar.</p><p>${escape(sale.date)}</p>
${header.cashier ? `<p>Le atendió: ${escape(header.cashier)}</p>` : ''}${header.show_customer && sale.customer ? `<p>Cliente: ${escape(sale.customer)}</p>` : ''}<hr>
${sale.lines.map((line) => `<p>${escape(line.name)}</p>${row(`${line.quantity} x ${money(line.unit_price)}`, money(line.total))}`).join('')}
<hr>${row('Total', money(sale.total), ' total')}${row(sale.method, money(sale.paid))}${row('Cambio', money(sale.change))}<hr>
<div class="center">${header.footer ? `<p>${escape(header.footer)}</p>` : ''}<p>Este ticket no es una factura.</p></div>
</main><script>window.onload = () => window.print();</scr` + `ipt></body></html>`;
    }

    const api = { html };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    root.PosTicket = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
