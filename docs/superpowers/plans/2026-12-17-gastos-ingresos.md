# Gastos e ingresos — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (ejecución nativa, sin subagentes).

**Goal:** capturar, corregir y anular gastos e ingresos, y ver la cuenta del mes por sucursal.

**Architecture:** se extienden `Income` y `Expense`; el alcance por sucursal y «lo anulado no cuenta» viven en `apps/finance/scope.py`, que usan las vistas, la API y el Asistente IA. Pantallas de servidor con los componentes del rediseño.

**Tech Stack:** Django 5.2, plantillas, Tailwind v4 compilado, sin JavaScript nuevo salvo el diálogo de anular.

**Spec:** `docs/superpowers/specs/2026-12-17-gastos-ingresos-design.md` (la maqueta del mismo nombre fija el aspecto).

## Global Constraints

- Pruebas: `C:/Users/jmedi/Documents/proyectos/ProcessNovaCore/.venv/Scripts/python.exe manage.py test apps --settings=config.settings_test`. Nunca `manage.py` sin `--settings`. Línea base: 519 OK (1 omitida).
- Commits solo en `gastos-ingresos`. Sin merge, push ni despliegue.
- Textos en español. Montos con miles: `$4,300.00`.
- «Administrador» = `get_user_role(user) == ROLE_ADMIN`. Los demás con permiso `finance` ven solo su sucursal.

## Review Focus

1. `?mes=` basura o futuro → mes actual, nunca 500 (Task 3).
2. `?sucursal=` de otra organización o no numérico → se ignora, nunca filtra datos ajenos (Task 3).
3. Anular dos veces → se conserva el primer motivo, autor y fecha (Task 4).
4. Monto 0, negativo o con 3 decimales, y fecha futura → error en el formulario y nada guardado (Task 4).
5. El encargado manda otra sucursal o abre por URL un registro ajeno → se fuerza la suya o 404 (Task 4).

---

### Task 1: Sucursal, autor y anulación en los datos

**Files:** Modify `apps/finance/models.py`, `apps/sales/models.py`, `apps/sales/views.py`; Create `apps/finance/migrations/0007_*.py`, `0008_income_branch_from_sale.py`, `apps/finance/test_movements.py`.

**Interfaces — Produces:** base abstracta `Movement` con `branch` (FK `users.Branch`, `related_name='%(class)ss'`), `created_by`, `cancelled_at`, `cancelled_by`, `cancel_reason` (200); `Income(Movement, TenantAwareModel)` y `Expense(...)`; categoría `('merchandise', 'Mercancía')` primera de `Expense.CATEGORY_CHOICES`; `fill_income_branch(apps, schema_editor)` en 0008.

- [ ] Pruebas en `test_movements.py` (`SaleIncomeTests(TenantTestCase)`):
  - `test_sale_income_keeps_branch_and_cashier`: `paid_sale()` → `sale.incomes.get()` con `branch == self.branch`, `created_by == self.admin`.
  - `test_cancellation_income_keeps_branch`: POST `sales:sale_cancel` → `sale.incomes.get(type='refund').branch == self.branch`.
  - `test_old_sale_incomes_take_the_sale_branch`: `update(branch=None)`, correr `fill_income_branch` → vuelve a `self.branch`.
- [ ] Correr `apps.finance.test_movements` → FAIL (sin campo `branch`).
- [ ] Modelos, `makemigrations finance`, migración de datos, y `branch`/`created_by` en los dos `Income.objects.create` de ventas.
- [ ] Pruebas → PASS. Commit `finanzas: sucursal, autor y anulación en ingresos y gastos`.

### Task 2: Alcance por sucursal y lo anulado fuera de los totales

**Files:** Create `apps/finance/scope.py`; Modify `apps/finance/views.py` (`api_finance_stats`), `apps/ai_engine/services.py`, `apps/ai_engine/views.py`; Test `apps/finance/test_movements.py`.

**Interfaces — Produces:** `active(queryset)`; `visible_branch(user, organization) -> (restricted: bool, branch: Branch | None)` (la de su membresía; si no tiene, la principal); `limit(queryset, user, organization)`; `analizar_finanzas(organization, periodo_inicio=None, periodo_fin=None, user=None)`.

- [ ] `ScopeTests` con segunda sucursal «La Loma», encargado en ella, gasto 100 en Matriz, 30 en La Loma y 50 anulado en La Loma:
  - `test_api_leaves_cancelled_out`: admin → `total_expense == 130`.
  - `test_api_shows_a_manager_only_their_branch`: encargado → `total_expense == 30`, `total_sales == 0` con una venta pagada en Matriz.
  - `test_assistant_follows_the_same_rules`: `analizar_finanzas(org)` → 130; con `user=encargado` → 30.
  - `test_assistant_endpoint_uses_the_caller`: POST del encargado a `api_analizar_finanzas` → 30.
  - `test_assistant_chat_uses_the_caller`: `call_gemma_with_function_calling` simulado pide `analizar_finanzas` con `{"user": null}` → `tool_result` 30.
- [ ] FAIL → implementar (en el chat solo pasan `periodo_inicio` y `periodo_fin` del modelo) → PASS. Commit.

### Task 3: Resumen del mes

**Files:** Modify `apps/finance/scope.py` (`Period`), `apps/finance/views.py` (`dashboard`), `templates/finance/dashboard.html`, `templates/finance/invoice_list.html` (pestañas); Create `apps/finance/templatetags/money.py` (+ `__init__.py`), `templates/finance/_head.html`, `templates/finance/_tabs.html`; Test `apps/finance/test_screens.py`.

**Interfaces — Produces:** filtro `money(value) -> '$4,300.00'` / `'−$5.00'`; `Period.from_request(request)` con `.month` (día 1), `.branch`, `.restricted`, `.branches`, `.prev`, `.next` (None en el mes actual), `.movements(Model)` (organización, mes y sucursal; incluye anulados), `.query(month=None) -> 'mes=YYYY-MM[&sucursal=N]'`. Contexto del resumen: `period, sales, other, entered, spent, left, categories [(etiqueta, total)], by_branch [dict(name, entered, spent, left)]`.

- [ ] `SummaryTests`:
  - `test_summary_adds_up`: venta 100, otro ingreso 50, renta 30, mercancía 20 → `sales 100, other 50, entered 150, spent 50, left 100`, `categories == [('Renta', 30), ('Mercancía', 20)]`, y `$100.00` en la página.
  - `test_summary_only_counts_the_chosen_month`: gasto del mes anterior fuera; dentro con `?mes=`.
  - `test_bad_or_future_month_shows_the_current_one`: `abc`, `2099-01`, `2026-13` → 200 y mes actual.
  - `test_admin_sees_each_branch_and_can_pick_one`: dos filas en `by_branch`; `?sucursal=<La Loma>` filtra y no muestra la tabla; id de otra organización o `x` → todas.
  - `test_manager_sees_only_their_branch`: sin selector de sucursal, totales de la suya aun con `?sucursal=<Matriz>`.
  - `test_cancelled_is_not_counted`.
- [ ] FAIL → implementar según la maqueta → PASS. Commit.

### Task 4: Gastos e ingresos: anotar, corregir y anular

**Files:** Modify `apps/finance/forms.py`, `views.py`, `urls.py`, `templates/finance/expense_list.html`, `income_list.html`; Create `templates/finance/_void_dialog.html`; Test `apps/finance/test_screens.py`.

**Interfaces — Consumes:** `Period`, `money`. **Produces:** URLs `expense_list`, `expense_edit <pk>`, `expense_void <pk>` (solo POST, campo `reason`), y las tres de `income_`; `ExpenseForm` (`amount, category, date, branch, description`) e `IncomeForm` (`amount, type` sin `sale`, `date, branch, description`), con `organization=` y `restricted=` (sin campo `branch`).

- [ ] `ExpenseTests`:
  - `test_records_an_expense`: POST → guardado con `created_by` y sucursal; redirige al mes del gasto.
  - `test_manager_always_records_in_their_branch`: manda `branch=Matriz` → La Loma.
  - `test_rejects_bad_amounts_and_future_dates`: `0`, `-5`, `1.234`, mañana → 200 con error, 0 gastos.
  - `test_corrects_an_expense`; `test_cannot_correct_cancelled_or_foreign` (anulado, otra sucursal siendo encargado, otra organización → 404).
  - `test_void_keeps_who_when_and_why`; `test_void_needs_a_reason`; `test_second_void_keeps_the_first`; `test_void_only_by_post` (GET → 405).
  - `test_list_shows_cancelled_but_does_not_add_them`.
- [ ] `IncomeTests`: `test_records_other_income`; `test_cannot_record_a_sale_by_hand`; `test_sales_are_grouped_by_day_and_branch` (2 ventas → una fila, «2 ventas», suma, enlace `history/?from=hoy&to=hoy`); `test_cancelled_sale_shows_as_cancellation`; `test_sale_incomes_cannot_be_changed_here` (edit y void → 404).
- [ ] FAIL → implementar (una sola pareja de vistas para los dos tipos; el botón de guardar se desactiva al enviar) → PASS. Commit.

### Task 5: Quitar el timbrado simulado

**Files:** Modify `apps/finance/views.py`, `urls.py`, `cfdi.py` (quitar `stamp_cfdi`), `tests.py` (quitar `test_stamp_requires_post`), `templates/finance/invoice_detail.html`, `invoice_list.html`, `invoice_from_sale.html`, `templates/sales/sale_detail.html`; Test `apps/finance/test_screens.py`.

- [ ] `NoStampTests`:
  - `test_invoices_say_they_are_not_stamped`: factura con `cfdi_status='stamped', status='stamped', cfdi_uuid, xml_content` → detalle con «Sin timbrar · sin validez fiscal» y sin «Timbrar CFDI», «Descargar XML», el UUID ni «Timbrada»; lista sin «Timbrada».
  - `test_stamp_and_xml_addresses_are_gone`: `/finance/invoices/<pk>/stamp/` y `/xml/` → 404.
  - `test_a_sale_is_not_invoiced_twice`: segunda visita a `invoice_from_sale` redirige a la factura; sigue habiendo una.
- [ ] FAIL → implementar → PASS. Commit.

### Task 6: Estilos y recorrido

- [ ] Recompilar `static/css/tailwind.css` (scratchpad `twbuild.py gastos-ingresos --write`) → «igual» al repetir.
- [ ] Suite completa → OK.
- [ ] Navegador con base desechable, 1280 y 375 px: anotar, corregir, anular (diálogo), cambiar de mes y sucursal, encargado. Sin desbordes ni errores de consola.
- [ ] Commit.
