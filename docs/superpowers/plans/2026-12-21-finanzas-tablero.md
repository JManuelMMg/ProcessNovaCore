# Finanzas: tablero con gráficas y tablas — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que la pestaña Resumen de Finanzas sea un tablero con tarjetas, gráficas que se filtran con un clic y una tabla de detalle, dibujado con un script propio.

**Architecture:** el servidor entrega una lista de «hechos» (importes en centavos enteros, agrupados por día, tipo, categoría, sucursal y formas de pago) en la misma página con `json_script`. Una función `summarize`, escrita igual en Python (para pintar lo que se ve sin JavaScript) y en JavaScript (para filtrar al hacer clic), calcula tarjetas y gráficas; las dos se comprueban con los mismos casos de `tests/board_cases.json`. Las gráficas son SVG creado con el DOM (`createElementNS`, `textContent`).

**Tech Stack:** Django 5.2, JavaScript sin dependencias nuevas (patrón de `static/js/pn-ui.js`: función autoejecutable que exporta con `module.exports` o `window`), pruebas con `manage.py test` y `node --test`, Tailwind v4 compilado a mano (`npm run build:css`).

**Spec:** `docs/superpowers/specs/2026-12-21-finanzas-tablero-design.md`

## Global Constraints

- Quien no es administrador nunca recibe en la página movimientos de otras sucursales: se usa `Period` y `limit` de `apps/finance/scope.py`.
- Lo anulado (`cancelled_at`) no cuenta ni aparece (`active()`).
- Todo texto que venga de los datos se inserta con `textContent`, nunca con `innerHTML`.
- Dinero en pesos con formato `es-MX`; en el servidor, el filtro `money` de `apps/finance/templatetags/money.py`. El % contra el período anterior se muestra «—» si el anterior fue cero.
- El detalle trae hasta 2 000 movimientos (`DETAIL_LIMIT`); si hay más, un aviso.
- Fechas en hora local (`timezone.localdate`), no en UTC.
- Sin dependencias nuevas, sin CDN: la CSP solo admite lo propio y dos CDN, y la base ya carga todo propio.
- Colores solo con tokens de marca (`brand-*`, `ok`, `err`, grises); nada de `blue`/`indigo` (lo vigila `apps/users/test_css.py`). El color nunca es lo único que distingue una serie. Se respeta «reducir movimiento».
- Pruebas: `python manage.py test apps.finance --settings=config.settings_test` (SQLite en memoria; **nunca** con la base externa del `.env`) y `node --test tests/js/<archivo>`. Las pantallas usan clases de `assets/tailwind.input.css`; cada clase nueva exige recompilar `static/css/tailwind.css` con `npm ci && npm run build:css` y versionarlo.
- `SummaryTests` de `apps/finance/test_screens.py` debe seguir pasando: la vista conserva las claves de contexto `sales`, `other`, `entered`, `spent`, `left`, `categories`, `by_branch` y `period`.

## Review Focus

1. **Mes sin datos:** tarjetas en cero, % «—», sin dividir entre cero y un estado vacío legible (pruebas en Tarea 2, 3 y 5).
2. **Mes en curso a medias:** se compara contra los días 1 a N del mes anterior (N = día de hoy), no contra el mes completo, que siempre saldría en rojo a principios de mes. Decisión mía, no de la especificación (Tarea 2 y 3).
3. **Venta en efectivo con cambio:** la barra «Efectivo» suma lo cobrado, no lo entregado. Cada pago de la caja guarda lo que dio el cliente, y el cambio sale de efectivo (Tarea 1).
4. **Sucursal vacía o ajena:** movimientos sin sucursal salen como «Sin sucursal»; una sucursal de otra empresa nunca aparece (Tareas 1 y 5).
5. **Texto malicioso** en la descripción de un gasto o el nombre de una sucursal (`<img src=x onerror=alert(1)>` y `</script>`): no se ejecuta ni rompe el JSON de la página (Tarea 5).

---

### Task 0: Maqueta (compuerta, no se programa antes)

**Files:**
- Create: `docs/superpowers/specs/2026-12-21-finanzas-tablero-maqueta.html`

- [ ] **Step 1: Hacer la maqueta** autónoma, con datos inventados, a 1280 y 375 px, con los colores de marca, las 4 tarjetas, las 5 gráficas, un filtro activo de ejemplo (chip) y la tabla.
- [ ] **Step 2: Mostrarla al usuario y esperar su aprobación.** Sin aprobación no se pasa a la Tarea 1. Los cambios que pida se aplican a la maqueta y al diseño.
- [ ] **Step 3: Commit** de la maqueta con el diseño.

### Task 1: Hechos del tablero (`facts`, `labels`)

**Files:**
- Create: `apps/finance/board.py`
- Test: `apps/finance/test_board.py`

**Interfaces:**
- Produces: `WINDOW_MONTHS = 6`, `DETAIL_LIMIT = 2000`.
- Produces: `facts(period: Period) -> list[dict]`. Cada fila: `{'d': 'AAAA-MM-DD', 'k': 'i'|'e'|'v'|'p', 'c': str, 'b': int | None, 'a': int, 'm': list[str]}`. `i` ingreso (`c` = tipo del ingreso), `e` gasto (`c` = categoría), `v` ventas pagadas (`c` = `''`, `a` = número de ventas), `p` pago de venta (`c` = forma de pago). `a` va en centavos enteros. `m` son las formas de pago de la venta, ordenadas, y solo se llenan en filas `i` que vienen de una venta y en filas `v`; en las demás es `[]`. Las filas se agrupan por `(d, k, c, b, m)` y salen ordenadas por esa misma tupla.
- Produces: `labels(period: Period) -> dict` con `categories`, `income_types`, `methods` (código a texto) y `branches` (id como texto a nombre, más `'null': 'Sin sucursal'`).

La ventana va de los últimos `WINDOW_MONTHS` meses terminando en `period.month` (inclusive). Se respeta la sucursal con la misma regla que `Period.movements` (`period.one_branch`). Las ventas se cuentan con estado `paid`, por su fecha local de creación.

- [ ] **Step 1: Escribir las pruebas** en `apps/finance/test_board.py`, clase `FactsTests(MoneyCase)` (importada de `apps/finance/test_screens.py`), con estos casos y aserciones:
  - `test_expenses_are_grouped_in_integer_cents`: dos gastos de renta hoy en Matriz de 30.50 y 10 → `facts` contiene exactamente `{'d': hoy, 'k': 'e', 'c': 'rent', 'b': self.branch.pk, 'a': 4050, 'm': []}`.
  - `test_window_is_six_months_ending_at_the_chosen_month`: un gasto el primer día de hace 5 meses entra; uno de hace 6 meses y uno de un mes posterior al elegido, no.
  - `test_cancelled_movements_are_left_out`.
  - `test_admin_sees_every_branch_and_a_picked_one_filters`: con `?sucursal=<La Loma>` solo salen filas con `b == self.loma.pk`.
  - `test_manager_only_gets_their_branch_even_if_asking_for_another`: encargado en La Loma pidiendo `?sucursal=<Matriz>`; y un gasto de otra empresa (`foreign_org`) jamás aparece.
  - `test_sale_income_carries_methods_and_payments_become_p_rows`: venta pagada de 100 con pagos `cash` 60 y `card_debit` 40 → fila `i` con `c='sale'`, `a=10000`, `m=['card_debit', 'cash']`; filas `p` de `cash` 6000 y `card_debit` 4000; fila `v` con `a=1` y las mismas `m`.
  - `test_cash_change_is_not_counted_as_collected`: venta de 100 con un solo pago `cash` de 200 y `change_amount=100` → fila `p` de `cash` con `a=10000`.
  - `test_unpaid_and_cancelled_sales_are_not_counted`.
  - `test_labels_include_unassigned_branch`: `labels(period)['branches']['null'] == 'Sin sucursal'`.
  - `test_movement_without_branch_is_kept_for_the_admin_only`: un gasto con `branch=None` sale con `b: None` para el administrador y no aparece para un encargado.
- [ ] **Step 2: Correr y ver que fallan** (`ImportError` de `board`): `python manage.py test apps.finance.test_board --settings=config.settings_test`.
- [ ] **Step 3: Implementar `facts` y `labels` en `apps/finance/board.py`.** Agregar en la base con `.values(...).annotate(Sum('amount'))`; para saber las formas de pago de los ingresos de venta, una sola consulta de `SalesPayment` por las ventas involucradas y se combinan en Python. El pago en efectivo resta el `change_amount` de su venta, sin bajar de cero.
- [ ] **Step 4: Correr y ver que pasan.**
- [ ] **Step 5: Commit** `git add apps/finance/board.py apps/finance/test_board.py`.

### Task 2: `summarize` en Python, casos compartidos y detalle

**Files:**
- Modify: `apps/finance/board.py`
- Create: `tests/board_cases.json`
- Test: `apps/finance/test_board.py`

**Interfaces:**
- Consumes: formato de filas de la Tarea 1.
- Produces: `summarize(facts: list[dict], month: str, filters: dict | None = None, today: str | None = None) -> dict` con `month` `'AAAA-MM'`, `today` `'AAAA-MM-DD'` (por omisión, hoy local) y `filters` con las claves opcionales `branch` (int), `category` (str) y `method` (str); `category` y `method` no vienen juntas.
  Devuelve:
  - `cards`: `{'entered': {'cur': int|None, 'prev': int|None}, 'spent': …, 'left': …, 'sales': …}`. `None` en el lado que el filtro excluye.
  - `daily`: `[{'d', 'entered', 'spent'}]`, un elemento por día del mes (hasta `today` si es el mes en curso).
  - `categories` y `methods`: `[{'c', 'total'}]` de mayor a menor.
  - `months`: `[{'m', 'entered', 'spent'}]`, los 6 meses de la ventana.
  - `branches`: `[{'b', 'entered', 'spent'}]` del mes.
  - `empty`: `True` si el mes elegido no tiene ningún hecho `i`, `e` ni `v` después de filtrar.
  Un lado excluido aporta 0 a `daily`, `months` y `branches`, y `None` a `cards`.
- Produces: `detail_rows(period: Period) -> dict` → `{'rows': list[dict], 'capped': bool}`. Cada fila: `{'date': date, 'kind': 'i'|'e', 'cat': str, 'branch_id': int|None, 'branch': str, 'methods': list[str], 'concept': str, 'note': str, 'cents': int, 'edit_url': str|None, 'sales_url': str|None, 'count': int}`. Los ingresos de la caja se juntan por `(día, sucursal, formas de pago)` con `concept='Ventas de la caja'`; los anotados a mano y los gastos van uno por renglón, con `edit_url` solo si se pueden corregir (`_editable`). Ordenadas por fecha descendente; máximo `DETAIL_LIMIT`.
- Produces: `board(period: Period) -> dict` con `facts`, `labels`, `month`, `today`, `restricted`, `summary` (sin filtros), `detail` (lo de `detail_rows`).

Reglas de `summarize`: filtro `category` deja solo hechos `e` de esa categoría; filtro `method` deja los `i` y `v` cuya `m` la incluya y los `p` de esa forma, y quita los `e`; `branch` aplica a todo. El período anterior (`prev`) es el mes anterior completo, salvo que `month` sea el mes de `today`: entonces solo los días 1 a N, con N el día de `today`.

- [ ] **Step 1: Crear `tests/board_cases.json`**, lista de objetos `{"name", "facts", "month", "today", "filters", "expected"}`. Caso base, con `month '2026-12'`, `today '2026-12-20'` y estos hechos (centavos): `i sale b1 10000 m[cash]` y `i sale b1 5000 m[card_debit,cash]` el 2026-12-05; `i service b2 3000` el 12-10; `e rent b1 4000` el 12-05; `e merchandise b2 2500` el 12-18; `v b1 1 m[cash]` y `v b1 1 m[card_debit,cash]` el 12-05; `p cash b1 12000` y `p card_debit b1 3000` el 12-05; del 2026-11: `i sale b1 8000 m[cash]` y `e rent b1 4000` el 11-10, `e rent b1 9999` el 11-25 (queda fuera de `prev`), `v b1 1 m[cash]` el 11-10. Resultados esperados:
  - **sin filtro:** `entered` 18000 contra 8000, `spent` 6500 contra 4000, `left` 11500 contra 4000, `sales` 2 contra 1; `categories` `[rent 4000, merchandise 2500]`; `methods` `[cash 12000, card_debit 3000]`; `branches` `[b1 15000/4000, b2 3000/2500]`; `daily` de 20 días con 15000/4000 el día 5, 3000/0 el día 10 y 0/2500 el día 18; `months` con noviembre `8000/13999` y diciembre `18000/6500`.
  - **`method: card_debit`:** `entered` 5000 contra 0, `sales` 1 contra 0, `spent` y `left` `None`; `methods` `[card_debit 3000]`; `categories` vacío.
  - **`category: rent`:** `spent` 4000 contra 4000, `entered`, `sales` y `left` `None`; `categories` `[rent 4000]`; `methods` vacío.
  - **`branch: 2`:** `entered` 3000 contra 0, `spent` 2500 contra 0, `left` 500 contra 0, `sales` 0 contra 0.
  - **mes vacío** (`month '2026-10'` sin hechos ese mes): `empty` verdadero y todo en cero.
  Completar `expected` con la forma exacta de salida de `summarize`.
- [ ] **Step 2: Escribir las pruebas** en `test_board.py`, clase `SummarizeTests(SimpleTestCase)`:
  - `test_shared_cases` recorre `tests/board_cases.json` con `subTest(case['name'])` y compara `summarize(...)` con `expected`.
  - `test_previous_period_of_a_past_month_is_the_whole_previous_month` (mes `2026-11` con `today '2026-12-20'`: `prev` de gastos = 13999).
  Y `DetailTests(MoneyCase)`:
  - `test_detail_groups_cash_sales_and_lists_manual_rows`: una venta pagada con un pago `cash`, un ingreso `service` y un gasto → 3 renglones; el de caja con `concept == 'Ventas de la caja'`, `count == 1` y `edit_url is None`; el gasto con `edit_url` apuntando a `finance:expense_edit`.
  - `test_detail_totals_match_facts`: suma de `cents` de `i` y de `e` del detalle del mes igual a la de `facts` del mismo mes.
  - `test_detail_is_capped`: con `DETAIL_LIMIT` parcheado a 3 y 5 gastos, devuelve 3 renglones y `capped is True`.
  - `test_detail_text_is_not_trusted`: descripción `<img src=x onerror=alert(1)>` sale tal cual en `note` (el escape lo hace la plantilla).
- [ ] **Step 3: Correr y ver que fallan.**
- [ ] **Step 4: Implementar `summarize`, `detail_rows` y `board`.** `detail_rows` reutiliza `_editable`, `FROM_SALES` y `_income_rows` de `apps/finance/views.py` si encaja; si no, extraer lo común a `board.py` o `scope.py` sin cambiar el comportamiento de las pestañas Ingresos y Gastos.
- [ ] **Step 5: Correr `apps.finance` completo y ver que pasa** (las pruebas anteriores más las nuevas).
- [ ] **Step 6: Commit.**

### Task 3: Núcleo en JavaScript (`summarize`, filtros, tabla, CSV)

**Files:**
- Create: `static/js/finance-board-core.js`
- Test: `tests/js/finance_board.test.js`

**Interfaces:**
- Consumes: `tests/board_cases.json` (mismos casos que Python).
- Produces (exporta con el patrón de `pn-ui.js`): `summarize(facts, month, filters, today) -> object` con la misma forma que en Python; `percentChange(cur, prev) -> number | null` (`null` si `prev` es 0, `null` o `undefined`, o si `cur` es `null`); `toggleFilter(filters, kind, value) -> object` con `kind` en `'branch' | 'category' | 'method'` (elegir el mismo valor otra vez lo quita; elegir `category` quita `method` y al revés; no modifica el objeto recibido); `formatMoney(cents) -> string` (`'$4,300.00'`, y `'−$5.00'` con signo antes del peso, como el filtro `money`); `filterRows(rows, filters, query) -> rows` (filas con `{kind, cat, branchId, methods, date, concept, branch, cents}`; `query` busca sin importar mayúsculas ni acentos en concepto y sucursal); `sortRows(rows, key, direction) -> rows` (`key` en `'date' | 'kind' | 'concept' | 'branch' | 'cents'`, estable); `pageRows(rows, page, size) -> {rows, pages}`; `toCsv(rows) -> string` (comienza con `\uFEFF`, encabezado `Fecha,Tipo,Concepto,Sucursal,Monto`, monto con dos decimales y signo negativo para gastos, comillas dobles escapadas).

- [ ] **Step 1: Escribir las pruebas** en `tests/js/finance_board.test.js`:
  - `shared cases` lee `tests/board_cases.json` y aserta `assert.deepEqual(summarize(...), expected)` por caso.
  - `percentChange`: `(18000, 8000) → 125`, `(6500, 4000) → 62.5`, `(5, 0) → null`, `(0, 0) → null`, `(null, 5) → null`.
  - `toggleFilter`: quitar al repetir; `category` desplaza a `method`; no muta la entrada.
  - `formatMoney(430000) === '$4,300.00'`, `formatMoney(-500) === '−$5.00'`, `formatMoney(0) === '$0.00'`.
  - `filterRows` por sucursal, por categoría, por forma de pago y por texto con acento («mercancía» encuentra «Mercancia»).
  - `toCsv`: comienza con BOM; un concepto con comillas y coma sale entre comillas dobles y con la comilla duplicada.
- [ ] **Step 2: Correr y ver que fallan** (`node --test tests/js/finance_board.test.js`).
- [ ] **Step 3: Implementar** las funciones en `static/js/finance-board-core.js`. Todo puro, sin tocar el DOM.
- [ ] **Step 4: Correr y ver que pasan** (el resto de `tests/js` también: `node --test tests/js`).
- [ ] **Step 5: Commit.**

### Task 4: Gráficas SVG

**Files:**
- Create: `static/js/finance-charts.js`
- Test: `tests/js/finance_charts.test.js`

**Interfaces:**
- Produces (geometría, pura y probada): `niceTicks(max, count) -> number[]` (empieza en 0, termina en un valor `>= max`, pasos de 1, 2 o 5 por potencias de 10); `linePath(values, width, height, max) -> string` (comandos `M`/`L`; `values` vacío → `''`); `donutArcs(items, outer, inner) -> [{c, d, fraction}]` (`items` `[{c, total}]`; una sola porción llena el anillo completo; total 0 → `[]`); `barRects(items, width, height, max) -> [{key, x, y, w, h}]`.
- Produces (dibujo, delgado, con el DOM; se verifica en el navegador): `renderLine(el, daily, opts)`, `renderDonut(el, items, opts)`, `renderBars(el, items, opts)`, con `opts = {labelOf(c), colorOf(i), active, onSelect(c), format(cents)}`. Cada uno vacía `el`, dibuja SVG con `createElementNS`, pone `role="img"`, un `<title>` con el resumen en texto, `textContent` para etiquetas, elementos seleccionables con `tabindex="0"` y `aria-pressed`, y llama `onSelect(c)` al hacer clic o con Enter/Espacio. Las series se distinguen también por etiqueta o trazo (línea continua contra punteada), no solo por color.

- [ ] **Step 1: Escribir las pruebas de geometría** en `tests/js/finance_charts.test.js`: `niceTicks(18000, 4)` empieza en 0 y termina `>= 18000`; `niceTicks(0, 4)` no revienta (`[0, 1]`); `linePath([0, 10, 5], 100, 50, 10)` empieza en `M0,50` y termina en `L100,25`; `donutArcs([{c:'a', total:3},{c:'b', total:1}], 50, 30)` da fracciones `0.75` y `0.25` que suman 1; una sola porción devuelve una fracción `1`; `donutArcs([], 50, 30)` es `[]`; `barRects` con un valor igual a `max` llena la altura.
- [ ] **Step 2: Correr y ver que fallan.**
- [ ] **Step 3: Implementar geometría y las tres funciones de dibujo** en `static/js/finance-charts.js`.
- [ ] **Step 4: Correr y ver que pasan.**
- [ ] **Step 5: Commit.**

### Task 5: Vista, plantilla, estilos y conexión

**Files:**
- Modify: `apps/finance/views.py` (`dashboard`), `templates/finance/dashboard.html`, `assets/tailwind.input.css`, `static/css/tailwind.css` (recompilado)
- Create: `templates/finance/_board_detail.html`, `static/js/finance-board.js`
- Test: `apps/finance/test_screens.py` (clase nueva `BoardScreenTests(MoneyCase)`)

**Interfaces:**
- Consumes: `board(period)` de la Tarea 2; `summarize` de la Tarea 3; `renderLine`, `renderDonut` y `renderBars` de la Tarea 4.
- Produces: el contexto de `dashboard` conserva todas sus claves actuales y agrega `board` (el dict de `board(period)`) y `board_payload` (`{facts, labels, month, today, restricted, branchesChart}`; `branchesChart` es verdadero solo si `not period.one_branch` y hay más de una sucursal). La plantilla escribe `{{ board_payload|json_script:"board-data" }}`, carga los tres scripts con `{% static %}` y pinta en el servidor: las 4 tarjetas con `money`, una tabla de texto por gráfica (día por día, categorías, últimos 6 meses, formas de pago, sucursales) y el detalle completo (`_board_detail.html`) con atributos `data-kind`, `data-cat`, `data-branch`, `data-methods`, `data-date` y `data-cents` en cada `<tr>`, y el aviso cuando `capped`. Tarjetas: en «Salió» una subida usa `err` y una bajada `ok`; en las demás, al revés; igual a cero no muestra flecha.

- [ ] **Step 1: Escribir las pruebas** en `BoardScreenTests`:
  - `test_summary_context_keys_survive_and_board_is_added`: `response.context` conserva `sales, other, entered, spent, left, categories, by_branch, period` y trae `board`.
  - `test_cards_match_the_expense_and_income_tabs`: con un ingreso de servicio de 50, un gasto de 30 y una venta de 100, los totales del tablero (`board['summary']['cards']`) coinciden con los de `finance:income_list` y `finance:expense_list` del mismo mes.
  - `test_board_data_is_in_the_page_and_json_is_safe`: la respuesta contiene `id="board-data"`; un gasto con descripción `</script><script>alert(1)</script>` y una sucursal llamada `<img src=x onerror=alert(1)>` no dejan esos textos sin escapar en el HTML ni cortan el JSON (`json.loads` del contenido del `<script>` funciona).
  - `test_manager_payload_has_no_other_branch`: encargado de La Loma; el JSON no contiene `b` de Matriz ni el nombre «Ajena».
  - `test_empty_month_renders_an_empty_state`: sin datos, 200 y texto «Todavía no hay movimientos este mes».
  - `test_no_javascript_view_has_all_fallback_tables`: la página trae las tablas de texto con las categorías y las cifras.
- [ ] **Step 2: Correr y ver que fallan.**
- [ ] **Step 3: Implementar `dashboard`** para usar `board(period)` y la plantilla, **sin** quitar las claves de contexto previas. Quitar la tarjeta de texto «La cuenta del mes» y pasar su nota («Dinero que entró menos dinero que salió. No es la ganancia por producto.») al pie del tablero.
- [ ] **Step 4: Estilos.** Agregar a `assets/tailwind.input.css` los componentes del tablero (`.board`, `.kpi`, `.chart`, `.chart-legend`, `.filter-chip`, series con trazo distinto) usando solo tokens de marca; `npm ci && npm run build:css`; versionar `static/css/tailwind.css`.
- [ ] **Step 5: Conectar `static/js/finance-board.js`:** al cargar, lee `board-data`, calcula `summarize` sin filtros, dibuja las gráficas y deja visibles las tablas de texto solo bajo un `<details>` («Ver como tabla»); cada clic llama `toggleFilter`, vuelve a calcular, repinta tarjetas con `textContent`, gráficas y filas de la tabla (oculta con `hidden` las que no coinciden), muestra el chip del filtro con «Quitar filtro» y escribe `aria-live="polite"` con el resumen. La tabla tiene buscar, ordenar por columna, 25 por página y «Descargar CSV» (`Blob` más enlace `download`).
- [ ] **Step 6: Correr** `python manage.py test apps.finance apps.users --settings=config.settings_test` (incluye la guarda de CSS de `apps/users/test_css.py`) y `node --test tests/js`.
- [ ] **Step 7: Commit.**

### Task 6: Verificación en navegador y cierre

**Files:**
- Modify: `memory-bank/activeContext.md`, `memory-bank/progress.md` (la carpeta está fuera de git)

- [ ] **Step 1: Servidor con base desechable** (`config.settings_test` no sirve para `runserver`: usar SQLite en un archivo temporal con `DATABASE_URL` vacío y `DEBUG=True`; comprobar el motor antes), con datos de al menos dos sucursales, ventas con dos formas de pago, gastos de varias categorías y un mes anterior.
- [ ] **Step 2: Recorrido a 375, 768 y 1280 px** como administrador y como encargado: las 5 gráficas, clic en cada tipo de filtro y quitarlo, la tabla (buscar, ordenar, paginar), «Descargar CSV» (comprobar que el archivo baja con la política de seguridad activa; si el navegador lo bloquea, cambiar a un punto de descarga del servidor y avisar), teclado (Tab, Enter, Espacio), mes sin datos y «reducir movimiento».
- [ ] **Step 3: Suite completa** `python manage.py test apps --settings=config.settings_test` y `node --test tests/js`, en un entorno creado solo con `requirements.txt`.
- [ ] **Step 4: Actualizar el banco de memoria** y reportar lo que se probó y lo que no (Docker y PostgreSQL).
