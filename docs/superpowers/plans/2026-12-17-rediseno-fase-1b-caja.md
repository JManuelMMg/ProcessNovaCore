# Rediseño fase 1B: caja B — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (ejecución nativa). Las casillas (`- [ ]`) llevan el avance.

**Goal:** La caja pasa a «ticket · lista · teclado a la vista», sin cambiar ningún cálculo.

**Architecture:** Se conserva el motor que ya está en `templates/sales/pos.html` (funciones e `id` que las pruebas usan). La ventana de cantidad (`#line-modal`) deja de ser un modal y pasa a ser el panel de la derecha; el teclado en pantalla escribe en el mismo `#line-input`. La lógica pura nueva vive en `static/js/pos-keypad.js`.

**Tech Stack:** Django 5.2, plantillas de servidor, JavaScript sin framework, Tailwind v4 compilado, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-17-rediseno-caja-design.md`, sección «Caja B».

## Global Constraints

- No se tocan `pos-math.js`, `pos-cart.js`, `pos-offline.js`, `pricing.py`, `cart.py` ni los endpoints `/sales/api/...`.
- Se conservan los `id` y nombres de función existentes; si una prueba cambia, es porque la pantalla cambió por decisión del diseño.
- Textos en español. Sin clases `blue`/`indigo`. Sin emojis. Teclas de 56 px o más; resto de controles 44 px o más.
- El lector de códigos no pierde el foco de escaneo; ninguna tecla física se captura fuera del panel abierto.
- La caja funciona sin conexión: todo script nuevo entra a `static/sw.js` y sube la versión de caché.
- Tras cambiar clases: `npm run build:css` y se versiona `static/css/tailwind.css`.
- Pruebas: `manage.py test apps --settings=config.settings_test`. Nunca la base del `.env`. Sin merge ni push.

## Review Focus

1. El lector teclea dígitos con el foco en el escaneo mientras el panel está abierto: no deben ir al teclado (tarea 2).
2. Un código escaneado dentro de `#line-input` sigue rechazándose (tarea 2).
3. `localStorage` bloqueado: el panel abre con el modo de partida (tarea 2).
4. Sin conexión, la caja nueva carga completa desde el service worker (tarea 2).
5. Con la venta vacía o un cobro en curso, «Cobrar» dice por qué no se puede (tarea 4).

---

## Tarea 1: Lógica del teclado

**Files:** crear `static/js/pos-keypad.js`, `tests/js/pos_keypad.test.js`.

**Produces:** `PosKeypad.press(text, key, {decimals}) -> string` (`key`: dígito, `'.'`, `'back'`; tope de 3 decimales y 9 caracteres; sin decimales ignora `'.'`), `PosKeypad.initialTab(stored) -> 'amount'|'measure'` (`'amount'` salvo que `stored === 'measure'`), `PosKeypad.shortcuts(tab, unit) -> [{label, value}]` (monto: 10, 20, 50; `g`/`ml`: 100, 250, 500, 1000; `kg`/`L`: 0.25, 0.5, 1; lo demás: `[]`).

- [ ] Pruebas: `press('', '.', {decimals:true}) === '0.'`; `press('1.234','5',{decimals:true}) === '1.234'`; `press('2','.',{decimals:false}) === '2'`; `press('0','5',…) === '5'`; `press('25','back',…) === '2'`; los tres casos de `initialTab` y los cuatro de `shortcuts`.
- [ ] Verlas fallar, implementar (exporta por `module.exports` o `globalThis.PosKeypad`), verlas pasar, commit.

## Tarea 2: El panel con teclado

**Files:** modificar `templates/sales/pos.html`, `static/sw.js`, `apps/sales/test_pos_page.py`, `tests/js/pos_harness.js` (solo si le falta `localStorage`).

**Produces:** `keypadPress(key)`, `useShortcut(value)`; `#line-shortcuts`; `#keypad-idle` (visible cuando no hay captura, con `#scan-quantity` y sus botones 1/5/10).

- [ ] Pruebas nuevas: abrir jamón → modo monto; `keypadPress('2'); keypadPress('5')` y enviar → la venta dice `0.139 kg`; un atajo escribe su valor y muestra la vista previa; `setLineTab('measure')` se recuerda al abrir otro producto; con `localStorage` que lanza, abre en monto. `ServiceWorkerTests` incluye `/static/js/pos-keypad.js`.
- [ ] Verlas fallar. `#line-modal` pasa de capa fija a panel (misma clase `hidden`); teclado de 4×3 (`7 8 9 / 4 5 6 / 1 2 3 / 0 . ⌫`) con `type="button"`; `resetLineInput` no pone el foco en `#line-input` en pantallas táctiles (evita el teclado del sistema) pero sí con ratón; las pruebas que capturan peso fijan `setLineTab('measure')`.
- [ ] Suite completa, `build:css`, commit.

## Tarea 3: Tres zonas y lista compacta

**Files:** `templates/sales/pos.html`, `apps/sales/test_pos_page.py`, `static/css/tailwind.css`.

- [ ] Prueba: en el HTML, `#cart-panel` va antes que `#products-grid` y `#line-modal`; cada producto es un solo botón `addProduct(id)` con nombre, código, precio y unidad base; las piezas con presentaciones conservan `openPresentations(id)`. Sustituye `test_cards_show_unit_measure_button_and_presentations` (desaparecen «Peso / $ Monto» y +1/+5/+10 de la tarjeta).
- [ ] Desde `lg`: ticket a la izquierda (392 px), lista al centro, panel a la derecha (320 px); barra de escaneo, estado, sucursal, Menudeo/Mayoreo y cámara arriba de lista y panel. Suite, `build:css`, commit.

## Tarea 4: Ticket y cobro

**Files:** `templates/sales/pos.html`, `apps/sales/test_pos_page.py`.

**Produces:** `setPaymentMethod(value)` (segmentado que escribe en `#payment-method`); `#checkout-reason`; `#scan-feedback` dentro del ticket, encima de «Cobrar».

- [ ] Pruebas: el botón dice `Cobrar $25.00` con esa venta y `Cobrar` con la venta vacía; `#checkout-reason` dice «Agrega un producto» con la venta vacía; tras cobrar, el botón vuelve a `Cobrar`; `setPaymentMethod('transfer')` se envía en el cobro.
- [ ] Implementar; el total a 44 px. Suite, `build:css`, commit.

## Tarea 5: Tableta y pantallas angostas

**Files:** `templates/sales/pos.html`.

**Produces:** `showZone('list'|'keypad')`, `toggleTicket()`; `#ticket-bar` («Ver venta · $545.00»).

- [ ] Pruebas: abrir la captura muestra la zona del teclado; agregar vuelve a la lista; `#ticket-bar` lleva el total.
- [ ] 720–1099 px: ticket fijo y pestañas Productos/Teclado. Menos de 720 px: lista o teclado, y el ticket como hoja. Suite, `build:css`, commit.

## Tarea 6: Respuesta inmediata al agregar y quitar

**Files:** `templates/sales/pos.html`, `apps/sales/test_pos_page.py`.

- [ ] Pruebas: con la red detenida, agregar pinta la línea y el total con un aviso «confirmando»; al responder mandan los totales del servidor; si el servidor rechaza, la línea desaparece y el motivo queda junto a «Cobrar»; «Cobrar» no cobra mientras haya una línea sin confirmar.
- [ ] Implementar solo sobre `addLine`/`removeLine` usando `PosCart` para el cálculo local, sin cambiar la cola existente. Si alguna regla actual de la cola no se puede conservar, se deja como está y se anota. Suite, commit.

## Verificación final

- [ ] `manage.py test apps` y `node --test tests/js/*.test.js` en verde; `build:css` sin diferencias.
- [ ] Recorrido con base desechable en 1280×800, 1024×768 y 768×1024: $25 de jamón = 0.139 kg; 2 cajas de 24 descuentan 48; 250 g = 0.250 kg; 0.5 pieza se rechaza; la misma venta sin conexión da el mismo total.
- [ ] Revisión de toda la rama y revisión de contraste.
