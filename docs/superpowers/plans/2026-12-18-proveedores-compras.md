# Proveedores y compras — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Ejecución en esta sesión, sin subagentes.

**Goal:** Capturar compras que suman inventario y anotan el gasto, con proveedores, deuda y pedido por WhatsApp.

**Architecture:** La lógica vive en `apps/inventory/purchasing.py`; las pantallas en `apps/inventory/purchase_views.py` bajo `/purchases/`. Se reutilizan `PurchaseOrder`, `add_stock`/`move_stock`, `Expense` y `finance.scope`.

**Tech Stack:** Django 5.2, plantillas + JS sin librerías, Tailwind v4 compilado.

**Spec:** `docs/superpowers/specs/2026-12-18-proveedores-compras-design.md`

## Global Constraints

- Pruebas: `python manage.py test apps --settings=config.settings_test` (555 OK, 1 omitida al empezar). Nunca `manage.py` sin ese `--settings`.
- Todo queryset con `.for_org(request.organization)`; todo id del formulario se valida contra la empresa.
- Permiso nuevo `purchases`: `admin_central` y `branch_manager`; el encargado solo su sucursal (`finance.scope.visible_branch`).
- Costos con impuesto incluido, 2 decimales, `ROUND_HALF_UP`; cantidades con 3.
- Nada se borra: `cancelled_at`, `cancelled_by`, `cancel_reason`, como en `finance.Movement`.
- Sin push ni merge.
- Textos en español, con «tú».

## Review Focus

1. Doble envío de «Guardar compra» o de «Ya llegó»: una sola entrada y un solo gasto.
2. Ids de otra empresa o de otra sucursal en cualquier formulario: rechazados.
3. Cantidades fraccionarias en productos por pieza, ceros, números enormes: mensaje, no error 500.
4. Anular después de vender parte: se niega y no deja nada a medias.
5. Nombres con comillas o `<`: ni rompen el JSON de la pantalla ni el enlace de WhatsApp.

---

### Task 1: Datos

**Files:** Modify `apps/inventory/models.py`; Create `apps/inventory/migrations/0012_purchases.py`; Test `apps/inventory/test_purchasing.py`

**Interfaces:**
- Produces: `PurchaseOrder.paid_on: date|None`, `.expense: Expense|None` (related `purchase`), `.client_key: str`, `.cancelled_at/.cancelled_by/.cancel_reason`; `PurchaseOrderItem.presentation`, `.factor`, `.base_quantity`, `.previous_cost`, `quantity` y `received_quantity` con 3 decimales.

- [ ] Pruebas: `test_totals_treat_cost_as_tax_included` (2 × 58.00 al 16 % → total 116.00, impuesto 16.00, subtotal 100.00) y `test_number_can_repeat_across_organizations`.
- [ ] Verlas fallar.
- [ ] Modelos y migración (`number` pasa a `UniqueConstraint(organization, number)`).
- [ ] Verlas pasar; commit.

### Task 2: Registrar, pagar, anular, pedir

**Files:** Create `apps/inventory/purchasing.py`; Test `apps/inventory/test_purchasing.py`

**Interfaces:**
- Consumes: Task 1; `services.add_stock`, `services.move_stock`, `services.read_quantity`.
- Produces:
  - `class PurchaseError(ValueError)` (mensaje para la persona)
  - `Line(product, presentation, quantity: Decimal, cost: Decimal, new_price: Decimal|None=None)`
  - `read_lines(organization, raw: str) -> list[Line]` (JSON `[{product, presentation, quantity, cost, price}]`)
  - `register_purchase(organization, *, supplier, branch, date, lines, paid: bool, user, notes='', client_key='', order=None) -> PurchaseOrder`
  - `pay_purchase(purchase, *, user, on: date)`
  - `void_purchase(purchase, *, user, reason: str)`
  - `create_order(organization, *, supplier, branch, lines, user) -> PurchaseOrder`; `cancel_order(order, *, user)`
  - `reorder_groups(organization, branches) -> list[dict]` (claves `supplier` (o None), `branch`, `rows`: `stock`, `product`, `presentation`, `quantity`, `cost`)
  - `order_message(order) -> str`; `whatsapp_url(phone: str, text: str) -> str`

- [ ] Pruebas, una por regla: entrada en presentaciones; costo por unidad base y precio nuevo; gasto al pagar con la fecha de la compra; sin gasto mientras se debe y con la fecha de hoy al pagar; pagar dos veces, un gasto; anular regresa stock, gasto y costo; anular se niega si ya no alcanza; números consecutivos por empresa; misma `client_key`, una compra; pedido → recibido en el mismo registro y no dos veces; agrupación de «por pedir» y exclusión de lo pedido; `read_lines` rechaza ids ajenos, presentación de otro producto, piezas fraccionarias, cero y enorme; teléfono de 10 dígitos → `https://wa.me/52…`.
- [ ] Verlas fallar, implementar, verlas pasar; commit.

### Task 3: Lista de compras y captura

**Files:** Create `apps/inventory/purchase_views.py`, `purchase_urls.py`, `templates/purchases/{_head,purchase_list,purchase_form}.html`; Modify `config/urls.py`, `core/permissions.py`, `templates/partials/{rail,icons}.html`; Test `apps/inventory/test_purchase_screens.py`

**Interfaces:**
- Consumes: Task 2; `finance.scope.Period`, `visible_branch`.
- Produces: namespace `purchases` con `list`, `new` (`?pedido=ID`), `pay`, `void`.

- [ ] Pruebas: empleado fuera de todo y sin «Compras» en el menú; totales y deuda, incluida la de meses anteriores; el encargado ve y registra solo su sucursal aunque mande otra; capturar por POST suma inventario; un error conserva los renglones; proveedor nuevo desde la captura; pagar y anular; id ajeno → 404 o mensaje.
- [ ] Verlas fallar, implementar, verlas pasar; commit.

### Task 4: Proveedores

**Files:** Create `apps/inventory/purchase_forms.py`, `templates/purchases/supplier_list.html`; Modify `purchase_views.py`, `purchase_urls.py`

**Interfaces:** Produces `purchases:suppliers`, `purchases:supplier_edit`.

- [ ] Pruebas: alta y corrección; no se corrige uno ajeno; comprado y deuda por proveedor; el encargado solo ve montos de su sucursal.
- [ ] Verlas fallar, implementar, verlas pasar; commit.

### Task 5: Por pedir y pedidos

**Files:** Create `templates/purchases/reorder.html`; Modify `purchase_views.py`, `purchase_urls.py`

**Interfaces:** Produces `purchases:reorder` (`?pedido=ID` resalta), `purchases:order_create`, `purchases:order_cancel`.

- [ ] Pruebas: armar pedido lo guarda y enseña el enlace de WhatsApp; «Ya llegó» abre la captura llena y al guardar recibe ese mismo registro; cancelar; encargado y empresa ajena rechazados.
- [ ] Verlas fallar, implementar, verlas pasar; commit.

### Task 6: Finanzas

**Files:** Modify `apps/finance/views.py`, `templates/finance/expense_list.html`; Test `apps/inventory/test_purchase_screens.py`

- [ ] Pruebas: el gasto de una compra muestra «De una compra» y corregirlo o anularlo desde Finanzas da 404.
- [ ] Verlas fallar, implementar, verlas pasar; commit.

### Task 7: Estilos y recorrido

**Files:** Modify `static/css/tailwind.css`

- [ ] Compilar (`build:css`, con el `node_modules` de otra copia vía `NODE_PATH`).
- [ ] Suite completa.
- [ ] Recorrido en navegador a 1280 y 375 con base desechable: capturar, deber, pagar, anular, pedir, recibir; sin errores de consola, sin desbordes, toques ≥ 44 px; commit.
