const test = require('node:test');
const assert = require('node:assert');
const PosTicket = require('../../static/js/pos-ticket.js');

const header = { name: 'Mi <Tienda>', lines: ['Sucursal Centro'], cashier: 'Ana', footer: 'Gracias', logo: '', paper: '58', show_customer: true };
const sale = {
  date: '26/12/2026 10:00', customer: 'Luis', total: 46, paid: 50, change: 4, method: 'Efectivo',
  lines: [{ name: 'Refresco <b>', quantity: '2 pza', unit_price: 23, total: 46 }],
};

test('el ticket sin conexión lleva negocio, renglones e importes, y escapa el texto', () => {
  const html = PosTicket.html(header, sale);
  for (const text of ['Mi &lt;Tienda&gt;', 'Sucursal Centro', 'Refresco &lt;b&gt;', '2 pza x $23.00', '$46.00', 'Efectivo', '$50.00', '$4.00',
    'Le atendió: Ana', 'Cliente: Luis', 'Gracias', 'sin conexión', 'no es una factura', 'window.print()']) {
    assert.ok(html.includes(text), text);
  }
  assert.ok(html.includes('class="ticket w58"'));
  assert.ok(!html.includes('<b>'));
});

test('lo que el diseño oculta no sale', () => {
  const html = PosTicket.html({ ...header, cashier: '', show_customer: false, paper: '80' }, sale);
  assert.ok(!html.includes('Le atendió'));
  assert.ok(!html.includes('Cliente:'));
  assert.ok(!html.includes('w58"'));
});
