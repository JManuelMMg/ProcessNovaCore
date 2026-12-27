// Gráficas en canvas, buscador y cambio lista/tablero de Logística y Recursos humanos.
// Sin librerías. Cada gráfica tiene una sola serie y sus datos también van en una tabla.
(function (win) {
  const COLOR = { bar: '#0a7d74', hover: '#086660', ink: '#1d242c', mute: '#5c6772', grid: '#e1e8e9' };
  // Dos series (entró / salió): colores comprobados para daltonismo.
  const SERIES = ['#008a7c', '#d9730d'];
  const pesos = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN', maximumFractionDigits: 0 });
  const FONT = '"Segoe UI", system-ui, sans-serif';

  function chart(canvas) {
    const data = JSON.parse(document.getElementById(canvas.dataset.source).textContent);
    const rows = canvas.dataset.chart === 'rows';
    const lines = canvas.dataset.chart === 'lines';
    const pair = lines || canvas.dataset.chart === 'pair';
    const show = d => d.text || String(d.value);
    const still = win.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const tip = canvas.parentElement.querySelector('[data-tip]');
    let hits = [], active = -1, grow = still ? 1 : 0, start;

    function draw() {
      const width = canvas.clientWidth, height = canvas.clientHeight, ratio = win.devicePixelRatio || 1;
      if (!width) return;
      canvas.width = width * ratio;
      canvas.height = height * ratio;
      const g = canvas.getContext('2d');
      g.scale(ratio, ratio);
      g.textBaseline = 'middle';
      const max = Math.max(1, ...data.map(d => (pair ? Math.max(d.a, d.b) : d.value)));
      hits = [];
      const text = (value, x, y, align, color, weight) => {
        g.font = `${weight || 400} 12px ${FONT}`;
        g.fillStyle = color || COLOR.mute;
        g.textAlign = align;
        g.fillText(value, x, y);
      };
      const bar = (x, y, w, h, radii, i) => {
        g.fillStyle = i === active ? COLOR.hover : COLOR.bar;
        g.beginPath();
        g.roundRect(x, y, w, h, radii);
        g.fill();
      };
      if (pair) {
        const base = height - 22, left = 58, step = (width - left) / data.length;
        const level = value => base - (base - 12) * value / max * grow;
        g.strokeStyle = COLOR.grid;
        g.lineWidth = 1;
        for (const part of [0, 0.5, 1]) {
          const y = Math.round(base - (base - 12) * part) + 0.5;
          g.beginPath();
          g.moveTo(left, y);
          g.lineTo(width, y);
          g.stroke();
          text(pesos.format(max * part), left - 8, y, 'right');
        }
        const every = step < 30 ? Math.ceil(30 / step) : 1;
        data.forEach((d, i) => {
          const x = left + i * step, middle = x + step / 2;
          if (!lines) {
            const size = Math.min(20, (step - 10) / 2);
            [d.a, d.b].forEach((value, s) => {
              if (!value) return;
              g.fillStyle = SERIES[s];
              g.globalAlpha = active < 0 || active === i ? 1 : 0.55;
              g.beginPath();
              g.roundRect(middle + (s ? 1 : -size - 1), level(value), size, base - level(value), [4, 4, 0, 0]);
              g.fill();
              g.globalAlpha = 1;
            });
          }
          if ((data.length - 1 - i) % every === 0) text(d.label, middle, base + 12, 'center');
          hits.push({ x: x, y: 0, w: step, h: height, d: d });
        });
        if (lines) {
          ['a', 'b'].forEach((key, s) => {
            g.strokeStyle = g.fillStyle = SERIES[s];
            g.lineWidth = 2;
            g.lineJoin = 'round';
            g.beginPath();
            data.forEach((d, i) => g[i ? 'lineTo' : 'moveTo'](left + (i + 0.5) * step, level(d[key])));
            g.stroke();
            for (const i of new Set([data.length - 1, active])) {
              if (i < 0) continue;
              g.beginPath();
              g.arc(left + (i + 0.5) * step, level(data[i][key]), 4, 0, 7);
              g.fill();
            }
          });
        }
      } else if (rows) {
        const step = height / data.length, left = Math.min(130, width * 0.36);
        g.font = `600 12px ${FONT}`;
        const room = width - left - 12 - Math.max(22, ...data.map(d => g.measureText(show(d)).width));
        data.forEach((d, i) => {
          const y = i * step, size = Math.min(20, step - 8), w = room * d.value / max * grow;
          let label = d.label;
          g.font = `400 12px ${FONT}`;
          while (label.length > 3 && g.measureText(label).width > left - 12) label = label.slice(0, -2) + '…';
          text(label, left - 10, y + step / 2, 'right');
          if (d.value) bar(left, y + (step - size) / 2, w, size, [0, 4, 4, 0], i);
          text(show(d), left + w + 8, y + step / 2, 'left', COLOR.ink, 600);
          hits.push({ x: 0, y: y, w: width, h: step, d: d });
        });
      } else {
        const base = height - 22, step = width / data.length;
        g.strokeStyle = COLOR.grid;
        g.lineWidth = 1;
        g.beginPath();
        g.moveTo(0, base + 0.5);
        g.lineTo(width, base + 0.5);
        g.stroke();
        const every = step < 44 ? Math.ceil(44 / step) : 1;
        data.forEach((d, i) => {
          const size = Math.min(28, step - 4), h = (base - 20) * d.value / max * grow, x = i * step + (step - size) / 2;
          if (d.value) {
            bar(x, base - h, size, h, [4, 4, 0, 0], i);
            if (d.value === max || i === active) text(String(d.value), x + size / 2, base - h - 9, 'center', COLOR.ink, 600);
          }
          if ((data.length - 1 - i) % every === 0) text(d.label, x + size / 2, base + 12, 'center');
          hits.push({ x: i * step, y: 0, w: step, h: height, d: d });
        });
      }
    }

    function animate(now) {
      start = start || now;
      const t = Math.min((now - start) / 600, 1);
      grow = 1 - Math.pow(1 - t, 3);
      draw();
      if (t < 1) win.requestAnimationFrame(animate);
    }

    canvas.addEventListener('pointermove', event => {
      const box = canvas.getBoundingClientRect(), x = event.clientX - box.left, y = event.clientY - box.top;
      const found = hits.findIndex(h => x >= h.x && x < h.x + h.w && y >= h.y && y < h.y + h.h);
      if (found !== active) { active = found; draw(); }
      if (tip) {
        tip.hidden = found < 0;
        if (found >= 0) {
          const d = hits[found].d;
          tip.textContent = pair ? `${d.label} · Entró ${d.ta} · Salió ${d.tb}` : `${d.label}: ${show(d)}`;
        }
      }
    });
    canvas.addEventListener('pointerleave', () => { active = -1; if (tip) tip.hidden = true; draw(); });
    new win.ResizeObserver(draw).observe(canvas);
    if (still) draw(); else win.requestAnimationFrame(animate);
  }

  function init(root) {
    root.querySelectorAll('canvas[data-chart]').forEach(chart);

    const search = root.querySelector('[data-search]');
    if (search) {
      search.addEventListener('input', () => {
        const q = search.value.trim().toLowerCase();
        root.querySelectorAll('[data-item]').forEach(item => {
          item.hidden = !item.textContent.toLowerCase().includes(q);
        });
      });
    }

    const buttons = root.querySelectorAll('[data-view]');
    buttons.forEach(button => button.addEventListener('click', () => {
      buttons.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      root.querySelectorAll('[data-panel]').forEach(panel => {
        panel.hidden = panel.dataset.panel !== button.dataset.view;
      });
    }));
  }

  win.PNModules = { init: init };
})(window);
