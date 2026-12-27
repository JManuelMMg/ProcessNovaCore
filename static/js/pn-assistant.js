// Pantalla del asistente: conversación y resultados. Sin librerías.
// Todo texto que viene de la base o del modelo entra con textContent, nunca como HTML.
(function (win) {
  const doc = win.document;

  function el(tag, classes, text) {
    const node = doc.createElement(tag);
    if (classes) node.className = classes;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  const money = n => '$' + Number(n || 0).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = n => Number(n || 0).toLocaleString('es-MX', { maximumFractionDigits: 3 });

  // Cada vista describe lo que se muestra: cifras, una gráfica, una tabla y consejos.
  const VIEWS = {
    inventario: d => ({
      title: 'Inventario',
      stats: [['Productos', num(d.total_productos_analizados)], ['Con alerta', num(d.productos_con_alerta)], ['Costo de surtir', money(d.costo_total_estimado)]],
      table: [['Producto', 'Hay', 'Mínimo', 'Comprar', 'Costo'], d.sugerencias_compras.map(s => [s.producto_nombre, num(s.stock_actual), num(s.stock_minimo), num(s.cantidad_sugerida), money(s.costo_total)])],
    }),
    cliente: d => ({
      title: 'Clientes',
      stats: [['Clientes', num(d.total_clientes)], ['Interacciones', num(d.total_interacciones)], ['Ventas', num(d.total_ventas)], ['Han comprado', money(d.total_gastado)]],
      table: [['Cliente', 'Compras', 'Total', 'Recomendación'], (d.resumen_por_cliente || []).map(c => [c.cliente_nombre, num(c.total_ventas), money(c.total_gastado), c.recomendacion])],
      tips: d.recomendaciones_generales,
    }),
    finanzas: d => ({
      title: `Finanzas del ${d.periodo.inicio} al ${d.periodo.fin}`,
      stats: [['Ingresos', money(d.resumen.total_ingresos)], ['Gastos', money(d.resumen.total_gastos)], ['Utilidad', money(d.resumen.utilidad)], ['Margen', num(d.resumen.margen_porcentaje) + '%']],
      tips: d.recomendaciones,
    }),
    precios: d => ({
      title: 'Precios sugeridos',
      stats: [['Productos revisados', num(d.total_productos)]],
      table: [['Producto', 'Costo', 'Actual', 'Sugerido', 'Por qué'], d.recomendaciones.map(r => [r.producto_nombre, money(r.precio_costo), money(r.precio_actual), money(r.precio_sugerido), r.justificacion])],
    }),
    rrhh: d => ({
      title: 'Recursos humanos',
      stats: [['Activos', num(d.resumen.empleados_activos)], ['Total', num(d.resumen.total_empleados)], ['Ausencias', num(d.asistencia.ausencias)], ['Permisos pendientes', num(d.permisos.pendientes)]],
      tips: d.recomendaciones,
    }),
    logistica: d => ({
      title: 'Logística',
      stats: [['Envíos', num(d.resumen.total_envios)], ['En camino', num(d.resumen.envios_en_transito)], ['Fallidos', num(d.resumen.envios_fallidos)], ['Pedidos pendientes', num(d.pedidos_pendientes)]],
      tips: d.recomendaciones,
    }),
    obtener_ventas_recientes: d => ({
      title: 'Ventas recientes',
      stats: [['Ventas', num(d.total_ventas)]],
      table: [['Venta', 'Fecha', 'Cliente', 'Total'], d.ventas.map(v => [v.numero, v.fecha, v.cliente, money(v.total)])],
    }),
    obtener_productos_bajo_stock: d => ({
      title: 'Productos con poco stock',
      stats: [['Productos', num(d.total_productos)], ['Por surtir', num(d.productos_bajo_stock.length)]],
      chart: ['Cuánto falta para el mínimo', d.productos_bajo_stock.map(p => ({ label: p.nombre, value: p.diferencia }))],
      table: [['Producto', 'Hay', 'Mínimo'], d.productos_bajo_stock.map(p => [p.nombre, num(p.stock_actual), num(p.stock_minimo)])],
    }),
    obtener_clientes_top: d => ({
      title: 'Tus mejores clientes',
      table: [['Cliente', 'Compras', 'Total'], d.clientes_top.map(c => [c.nombre, num(c.total_compras), money(c.lifetime_value)])],
    }),
    generar_reporte_ventas: d => ({
      title: `Ventas del ${d.fecha_inicio} al ${d.fecha_fin}`,
      stats: [['Vendido', money(d.total_ventas)], ['Tickets', num(d.total_pedidos)], ['Promedio', money(d.promedio_pedido)]],
      table: [['Producto', 'Cantidad', 'Vendido'], d.productos_top.map(p => [p.producto_nombre, num(p.total_cantidad), money(p.total_ventas)])],
    }),
  };

  // El chat nombra la herramienta; los botones, el módulo.
  Object.assign(VIEWS, {
    analizar_inventario_y_sugerir_compras: VIEWS.inventario,
    analizar_cliente_crm: VIEWS.cliente,
    analizar_finanzas: VIEWS.finanzas,
    recomendar_precios: VIEWS.precios,
    analizar_rrhh: VIEWS.rrhh,
    analizar_logistica: VIEWS.logistica,
  });

  let charts = 0;

  // El resultado es un mensaje más de la conversación: no hay que ir a buscarlo abajo.
  function render(log, type, data) {
    if (!VIEWS[type]) return;
    const view = VIEWS[type](data);
    const panel = el('article', 'min-w-0 rounded-2xl border border-line bg-white p-3');
    panel.dataset.result = type;
    panel.append(el('h2', 'card-title mb-3', view.title));
    if (view.stats) {
      const grid = el('div', 'grid grid-cols-2 gap-3 md:grid-cols-4');
      view.stats.forEach(([label, value]) => {
        const box = el('div', 'rounded-xl bg-gray-50 p-3');
        box.append(el('p', 'text-sm text-gray-500', label), el('p', 'text-xl font-bold', value));
        grid.append(box);
      });
      panel.append(grid);
    }
    if (view.chart && view.chart[1].length) {
      const wrap = el('div', 'relative mt-3');
      const canvas = el('canvas', 'block w-full');
      canvas.style.height = Math.min(view.chart[1].length, 8) * 32 + 'px';
      canvas.dataset.chart = 'rows';
      const sourceId = `assistant-chart-${++charts}`;
      canvas.dataset.source = sourceId;
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', view.chart[0]);
      const source = el('script', '', JSON.stringify(view.chart[1].slice(0, 8)));
      source.type = 'application/json';
      source.id = sourceId;
      wrap.append(canvas, source);
      panel.append(el('p', 'mt-3 text-sm text-gray-500', view.chart[0]), wrap);
    }
    if (view.table) {
      const [heads, rows] = view.table;
      if (rows.length) {
        const table = el('table', 'tabla');
        const head = el('tr');
        heads.forEach(h => head.append(el('th', '', h)));
        table.createTHead().append(head);
        const body = table.createTBody();
        rows.forEach(row => {
          const tr = body.insertRow();
          row.forEach((value, i) => { tr.append(el('td', '', value)); tr.lastChild.dataset.th = heads[i]; });
        });
        const scroll = el('div', 'mt-3 max-h-72 overflow-auto');
        scroll.append(table);
        panel.append(scroll);
      } else {
        panel.append(el('p', 'empty mt-3', 'No hay datos para mostrar todavía.'));
      }
    }
    if (view.tips && view.tips.length) {
      const list = el('ul', 'mt-3 list-disc space-y-1 pl-5 text-sm');
      view.tips.forEach(tip => list.append(el('li', '', tip)));
      panel.append(list);
    }
    log.append(panel);
    win.PNModules.init(panel);
    // Se ve desde su título, con el mensaje que lo anuncia encima.
    const top = panel.previousElementSibling || panel;
    log.scrollTop += top.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
  }

  function cookie(name) {
    const found = doc.cookie.split('; ').find(c => c.startsWith(name + '='));
    return found ? decodeURIComponent(found.slice(name.length + 1)) : '';
  }

  async function post(url, body) {
    try {
      const response = await win.fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') },
        body: JSON.stringify(body),
      });
      return await response.json();
    } catch (error) {
      return { error: 'No hubo respuesta del servidor. Revisa tu conexión o vuelve a iniciar sesión.' };
    }
  }

  // storeKey guarda la conversación mientras dure la pestaña, para que siga al cambiar de pantalla.
  function init(chatUrl, storeKey) {
    const log = doc.getElementById('chat-log'), form = doc.getElementById('chat-form');
    const input = doc.getElementById('chat-input');
    const start = doc.getElementById('chat-start'), send = form.querySelector('button');
    const root = log.closest('[data-chat]');
    let history = [], busy = false;

    // Lo que quedara de otra persona en esta pestaña se borra.
    Object.keys(win.sessionStorage)
      .filter(key => key.startsWith('pn-chat:') && key !== storeKey)
      .forEach(key => win.sessionStorage.removeItem(key));

    function say(text, mine, failed) {
      start.hidden = true;
      const row = el('div', mine ? 'flex justify-end' : 'flex justify-start');
      const bubble = el('p', 'max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2 '
        + (mine ? 'bg-brand-600 text-white' : failed ? 'alert alert-error' : 'bg-gray-100'), text);
      row.append(bubble);
      log.append(row);
      log.scrollTop = log.scrollHeight;
      return row;
    }

    function typing() {
      const row = say('', false);
      const dots = row.firstChild;
      dots.setAttribute('aria-label', 'Nova está escribiendo');
      for (let i = 0; i < 3; i++) {
        const still = win.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const dot = el('span', 'mx-0.5 inline-block size-2 rounded-full bg-brand-600' + (still ? '' : ' animate-bounce'));
        dot.style.animationDelay = i * 0.15 + 's';
        dots.append(dot);
      }
      return row;
    }

    async function run(work) {
      if (busy) return;
      busy = true;
      send.disabled = true;
      const dots = typing();
      await work(() => dots.remove());
      busy = false;
      send.disabled = false;
    }

    function ask(message) {
      if (busy) return;
      say(message, true);
      input.value = '';
      run(async done => {
        const data = await post(chatUrl, { message: message, history: history });
        done();
        if (data.response && !data.error) {
          say(data.response, false);
          history.push({ role: 'user', content: message }, { role: 'assistant', content: data.response });
          history = history.slice(-20);
          win.sessionStorage.setItem(storeKey, JSON.stringify(history));
          if (data.tool_result) render(log, data.function_called, data.tool_result);
        } else {
          say(data.error || 'No hubo respuesta.', false, true);
        }
      });
    }

    form.addEventListener('submit', event => {
      event.preventDefault();
      const message = input.value.trim();
      if (message) ask(message);
    });
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); form.requestSubmit(); }
    });
    root.querySelectorAll('[data-ask]').forEach(b => b.addEventListener('click', () => ask(b.dataset.ask)));
    root.querySelectorAll('[data-action]').forEach(button => button.addEventListener('click', () => {
      run(async done => {
        const data = await post(button.dataset.url, {});
        done();
        if (data.error) return say(data.error, false, true);
        say(`Este es el análisis de ${button.textContent.trim().toLowerCase()}.`, false);
        render(log, button.dataset.action, data);
      });
    }));
    doc.getElementById('chat-clear').addEventListener('click', () => {
      history = [];
      win.sessionStorage.removeItem(storeKey);
      log.replaceChildren(start);
      start.hidden = false;
    });

    history = JSON.parse(win.sessionStorage.getItem(storeKey) || '[]');
    history.forEach(m => say(m.content, m.role === 'user'));
  }

  function floating() {
    const toggle = doc.getElementById('nova-toggle'), panel = doc.getElementById('nova-panel');
    const log = doc.getElementById('chat-log');
    const title = (doc.querySelector('h1') || {}).textContent || doc.title;
    doc.getElementById('nova-here').dataset.ask = `¿Cómo uso la pantalla «${title.trim()}»?`;

    function open(show) {
      panel.hidden = !show;
      toggle.hidden = show;
      toggle.setAttribute('aria-expanded', String(show));
      if (show) {
        log.scrollTop = log.scrollHeight;
        doc.getElementById('chat-input').focus();
      } else {
        toggle.focus();
      }
    }
    toggle.addEventListener('click', () => open(true));
    doc.getElementById('nova-close').addEventListener('click', () => open(false));
    panel.addEventListener('keydown', event => { if (event.key === 'Escape') open(false); });
  }

  win.PNAssistant = { init: init, floating: floating, views: VIEWS };
})(window);
