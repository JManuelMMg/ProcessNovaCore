# Unidades, presentaciones y venta por monto: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Vender y controlar stock por pieza, peso, medida, presentación o monto, con precios que incluyen IVA, en línea y sin conexión.

**Architecture:** Dos módulos puros (unidades y cálculo de líneas) usados por todo lo demás, con un gemelo en JavaScript verificado con los mismos casos. El stock siempre se guarda en la unidad base; cada línea de venta copia unidad, factor y precio al vender. Las líneas antiguas se distinguen con `price_includes_tax=False` y conservan su fórmula.

**Tech Stack:** Python 3.12, Django 5.2, SQLite en pruebas y PostgreSQL en producción, plantillas Django, JavaScript sin framework, `node` para probar JS.

**Spec:** [docs/superpowers/specs/2026-11-30-unidades-venta-granel-design.md](../specs/2026-11-30-unidades-venta-granel-design.md)

## Global Constraints

- Dinero con 2 decimales, cantidades con 3, `ROUND_HALF_UP`, siempre `Decimal`; nunca `float` para calcular en Python.
- Líneas nuevas: `total = redondear(precio × cantidad) − descuento`; `subtotal = redondear(total / (1 + tasa))`; `IVA = total − subtotal`.
- Venta por monto: el total es exactamente el monto; `cantidad = redondear(monto / precio, 3)`.
- Unidades con decimales: solo `kg`, `L`, `m`, `m3`. `g` y `ml` son de captura.
- Todo queryset filtra por organización (`Model.objects.for_org(...)`).
- Ningún dato existente se borra, salvo ventas en estado `draft`.
- Textos de interfaz en español.
- Pruebas siempre con `--settings=config.settings_test`; nunca contra la base del `.env`.
- Todo se hace en la rama `etapa-1-unidades`. **No se sube a `main` hasta terminar la tarea 10:** Render migra en cada despliegue y los estados intermedios cobran mal.

Comando de pruebas (PowerShell o Bash):

```powershell
.venv\Scripts\python.exe manage.py test apps --settings=config.settings_test
```

## Review Focus

1. Mismo producto en varias líneas (cajas y piezas sueltas) cuya suma supera el stock: se rechaza sin descontar nada (tarea 6).
2. Cantidades como `"0,250"`, `""`, `"abc"`, `"NaN"`, `"Infinity"`, negativas o enormes: mensaje claro, nunca error 500 (tarea 1; la coma se acepta como decimal).
3. Presentación desactivada o producto inactivo con líneas en carrito o en cola sin conexión: error claro y nada escrito a medias (tarea 7).
4. Monto tan pequeño que la cantidad redondea a 0 ($0.05 a $180/kg): se rechaza (tarea 2).
5. Cambiar menudeo/mayoreo o el precio con una línea por monto en el carrito: el monto cobrado no cambia (tarea 6).

## Decisiones del plan que no están en la especificación

- El envío de una venta aparece en la factura como concepto "Envío" sin impuesto. **Confirmar con el contador antes de la etapa de CFDI.**
- La recomendación de precios de la IA calcula el margen sin IVA y sugiere el precio con IVA.

## Estructura de archivos

| Archivo | Responsabilidad |
|---|---|
| `config/settings_test.py` | Ajustes de prueba aislados del `.env` |
| `apps/inventory/units.py` | Catálogo de unidades, lectura y formato de cantidades |
| `apps/inventory/services.py` | Códigos de barras, entrada de stock |
| `apps/inventory/templatetags/quantities.py` | Filtro `qty` |
| `apps/sales/pricing.py` | Cálculo puro de líneas |
| `apps/sales/cart.py` | Construcción de líneas y control de stock |
| `static/js/pos-math.js`, `static/js/pos-cart.js` | Cálculo y carrito en el navegador |
| `tests/pricing_cases.json` | Casos compartidos Python y JavaScript |

---

### Task 1: Entorno de pruebas y unidades

**Files:**
- Create: `config/settings_test.py`, `apps/inventory/units.py`, `apps/inventory/test_units.py`

**Interfaces (Produces):**
- `Unit(code: str, label: str, decimals: bool, sat_key: str)` (dataclass congelada)
- `UNITS: dict[str, Unit]`, `UNIT_CHOICES: list[tuple[str, str]]`
- `class QuantityError(ValueError)`
- `parse_quantity(raw, unit_code: str, capture: str | None = None) -> Decimal`
- `format_quantity(value: Decimal) -> str`

Claves y SAT: pza H87, par PR, juego SET, caja XBX, paquete XPK, bolsa XBG, manojo XBH, rollo XRO, saco XSA (etiqueta "Saco/Bulto"), kg KGM, L LTR, m MTR, m3 MTQ.

- [ ] **Step 1:** `git switch -c etapa-1-unidades`
- [ ] **Step 2: Crear `config/settings_test.py`**

```python
"""Pruebas: SQLite y caché local, sin tocar lo que apunte el .env."""
import os

os.environ.update(DEBUG='True', DATABASE_URL='', POSTGRES_HOST='', PGHOST='', REDIS_URL='',
                  OPENROUTER_API_KEY='', EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='', RENDER='')

from .settings import *  # noqa: F401,F403,E402

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
```

Run: el comando de pruebas. Expected: 33 pruebas, OK.

- [ ] **Step 3: Escribir `apps/inventory/test_units.py`**

```python
from decimal import Decimal as D
from django.test import SimpleTestCase
from .units import UNITS, QuantityError, format_quantity, parse_quantity


class UnitTests(SimpleTestCase):
    def test_decimal_units(self):
        self.assertEqual({c for c, u in UNITS.items() if u.decimals}, {'kg', 'L', 'm', 'm3'})

    def test_capture_in_grams_and_millilitres(self):
        self.assertEqual(parse_quantity('250', 'kg', 'g'), D('0.250'))
        self.assertEqual(parse_quantity(500, 'L', 'ml'), D('0.500'))

    def test_comma_is_accepted(self):
        self.assertEqual(parse_quantity('0,250', 'kg'), D('0.250'))

    def test_rounds_half_up_to_three_places(self):
        self.assertEqual(parse_quantity('1.2345', 'kg'), D('1.235'))

    def test_invalid_input(self):
        for raw in ('', 'abc', 'NaN', 'Infinity', '-1', '0', '0.0001', '1e20', None):
            with self.assertRaises(QuantityError, msg=repr(raw)):
                parse_quantity(raw, 'kg')

    def test_pieces_must_be_whole(self):
        with self.assertRaises(QuantityError):
            parse_quantity('0.5', 'pza')

    def test_capture_unit_must_match_base(self):
        with self.assertRaises(QuantityError):
            parse_quantity('250', 'L', 'g')

    def test_format_strips_zeros(self):
        self.assertEqual([format_quantity(D(v)) for v in ('2.000', '0.139', '100.500')], ['2', '0.139', '100.5'])
```

- [ ] **Step 4:** Run: pruebas de `apps.inventory`. Expected: FAIL `No module named 'apps.inventory.units'`.
- [ ] **Step 5:** Implementar `apps/inventory/units.py`. Máximo admitido `Decimal('999999999.999')`; los mensajes de `QuantityError` en español.
- [ ] **Step 6:** Run: pruebas. Expected: OK.
- [ ] **Step 7:** `git add config/settings_test.py apps/inventory docs` y commit `feat: catalogo de unidades y ajustes de prueba`.

### Task 2: Cálculo de líneas en Python y JavaScript

**Files:**
- Create: `apps/sales/pricing.py`, `static/js/pos-math.js`, `tests/pricing_cases.json`, `apps/sales/test_pricing.py`

**Interfaces:**
- Consumes: `QuantityError`.
- Produces: `LineAmounts(subtotal, tax, total)` (NamedTuple de `Decimal`);
  `line_amounts(unit_price, quantity, tax_rate, discount=Decimal('0'), requested_amount=None) -> LineAmounts`;
  `quantity_for_amount(amount, unit_price) -> Decimal`.
- JS: `PosMath.lineAmounts({unitPrice, quantity, taxRate, requestedAmount})` → `{subtotal, tax, total}` como números; `PosMath.quantityForAmount(amount, unitPrice)` → número o `null`. Calcula en enteros (centavos, milésimas, tasa × 100). El archivo asigna `globalThis.PosMath`.

- [ ] **Step 1: `tests/pricing_cases.json`**

```json
[
  {"price": "116", "qty": "1", "rate": "16", "amount": null, "expect": ["100.00", "16.00", "116.00"]},
  {"price": "180", "qty": "0.139", "rate": "0", "amount": "25", "expect": ["25.00", "0.00", "25.00"]},
  {"price": "180", "qty": "0.139", "rate": "0", "amount": null, "expect": ["25.02", "0.00", "25.02"]},
  {"price": "10.05", "qty": "0.5", "rate": "16", "amount": null, "expect": ["4.34", "0.69", "5.03"]},
  {"price": "99.99", "qty": "3", "rate": "8", "amount": null, "expect": ["277.75", "22.22", "299.97"]}
]
```

- [ ] **Step 2: `apps/sales/test_pricing.py`**: `test_cases_python` recorre el JSON y compara los tres `Decimal`; `test_cases_javascript` ejecuta `node -e` que carga `static/js/pos-math.js`, calcula los mismos casos e imprime JSON (se omite con `skipUnless(shutil.which('node'))`); además:

```python
def test_amount_to_quantity(self):
    self.assertEqual(quantity_for_amount(D('25'), D('180')), D('0.139'))

def test_amount_too_small_or_invalid(self):
    for amount, price in (('0.05', '180'), ('0', '180'), ('-5', '180'), ('10', '0')):
        with self.assertRaises(QuantityError):
            quantity_for_amount(D(amount), D(price))

def test_discount_reduces_total(self):
    self.assertEqual(line_amounts(D('116'), D('1'), D('16'), discount=D('58')).total, D('58.00'))
```

- [ ] **Step 3:** Run: `apps.sales.test_pricing`. Expected: FAIL por módulo inexistente.
- [ ] **Step 4:** Implementar ambos módulos.
- [ ] **Step 5:** Run. Expected: OK, incluida la de JavaScript.
- [ ] **Step 6:** Commit `feat: calculo de lineas con IVA incluido`.

### Task 3: Modelo de datos con decimales y presentaciones

**Files:**
- Modify: `apps/inventory/models.py`, `apps/sales/models.py`, `apps/logistics/models.py`, `apps/sales/views.py`, `apps/inventory/views.py`, `apps/ai_engine/services.py`
- Create: `apps/inventory/migrations/0009_units_presentations.py`, `apps/sales/migrations/0008_unit_lines.py`, `apps/logistics/migrations/0007_decimal_items.py`, `apps/inventory/test_models.py`

**Interfaces (Produces):**
- `Product.base_unit: CharField(choices=UNIT_CHOICES, default='pza')`, `Product.unit -> Unit`
- `ProductPresentation(TenantAwareModel)`: `product` (related `presentations`), `name`, `factor Decimal(12,3)` > 0, `barcode` (blank), `price Decimal(12,2)` null, `is_active`
- `PriceChange(TenantAwareModel)`: `product` (OneToOne), `old_price`, `new_price`, `tax_rate`, `created_at`
- `Decimal(12,3)`: todas las cantidades de `Stock`, `StockMovement`, `Batch`, `OrderItem.quantity`, `SaleItem.quantity` y `returned_quantity`
- `SaleItem`: `presentation` (FK `PROTECT`, null), `unit_label`, `unit_factor` (default 1), `base_quantity`, `requested_amount` null. `save()` fija `unit_label` si está vacío y `base_quantity = redondear(quantity × unit_factor, 3)`.

- [ ] **Step 1: Pruebas**: `test_stock_accepts_fraction` (guardar `Decimal('0.139')` y releer igual); `test_sale_item_base_quantity` (2 × factor 24 → `48.000`); `test_cart_json_quantities_are_numbers` (agregar al carrito y comprobar `isinstance(item['quantity'], (int, float))`); `test_products_cache_stock_is_number`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Cambiar modelos y generar migraciones con `makemigrations`; la de ventas incluye `RunPython` que copia `quantity` a `base_quantity` en filas existentes.
- [ ] **Step 4:** Convertir a `float` toda cantidad `Decimal` que salga por `JsonResponse` (Django las serializa como texto) y quitar `int(...)` sobre sumas en `ai_engine/services.py`.
- [ ] **Step 5:** Run: todas. Expected: OK; `makemigrations --check` sin cambios.
- [ ] **Step 6:** Commit `feat: cantidades decimales y presentaciones`.

### Task 4: Precios con IVA incluido y migración de datos

**Files:**
- Modify: `apps/sales/models.py`, `apps/logistics/models.py`, `apps/logistics/views.py`, `core/views.py`, `apps/ai_engine/services.py`, pruebas existentes que suman IVA (`apps/sales/tests.py`, `apps/logistics/tests.py`, `apps/finance/tests.py`)
- Create: `apps/inventory/migrations/0010_tax_inclusive_prices.py` (y las de `sales`/`logistics` para la bandera), `apps/inventory/management/commands/export_price_changes.py` (con `__init__.py`), `apps/inventory/test_price_migration.py`

**Interfaces:**
- Consumes: `line_amounts`.
- Produces: `SaleItem.price_includes_tax` y `OrderItem.price_includes_tax` (`default=True`; filas existentes `False` mediante `AddField(default=False)` seguido de `AlterField(default=True)`); comando `export_price_changes` que imprime CSV `organizacion,sku,producto,precio_anterior,precio_nuevo,tasa`.

- [ ] **Step 1: Pruebas**
  - `test_new_line_includes_tax`: precio 116, tasa 16 → `(100.00, 16.00, 116.00)`.
  - `test_legacy_line_keeps_formula`: `price_includes_tax=False`, precio 100 → guardar dos veces, total `116.00`.
  - `test_fulfilling_legacy_order_keeps_total`: pedido antiguo de 100 se surte por 116.
  - `test_migration` con `MigrationExecutor`: partir de `inventory 0009`, crear producto gravado a 100 (16%), exento a 50, stock 7, una venta `paid` y una `draft`; migrar; esperar precios `116.00` y `50.00`, un `PriceChange` solo para el gravado, stock `7.000`, venta pagada intacta y borrador eliminado.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implementar. La migración de datos omite productos que ya tengan `PriceChange` y no es reversible de forma automática.
- [ ] **Step 4:** Tablero: ingresos por producto con `Sum('total')`. IA: `recomendar_precios` compara `precio / (1 + tasa)` contra costo y sugiere con IVA.
- [ ] **Step 5:** Actualizar importes esperados en pruebas existentes (un producto de 100 ahora cobra 100).
- [ ] **Step 6:** Run: todas. Expected: OK.
- [ ] **Step 7:** Commit `feat: precios con IVA incluido`.

### Task 5: Factura idéntica a la venta

**Files:**
- Modify: `apps/finance/models.py`, `apps/finance/cfdi.py`, `apps/finance/tests.py`
- Create: `apps/finance/migrations/0006_invoice_precision.py`

**Interfaces (Produces):** `InvoiceItem.quantity Decimal(12,3)`, `unit_price Decimal(18,6)`, `fixed_amounts: bool` (si es `True`, `save()` no recalcula `subtotal` ni `tax_amount`), `unit_label`.

- [ ] **Step 1: Pruebas**: `test_invoice_matches_sale_to_the_cent` (venta por monto de 25 más producto 10.05 × 0.5 al 16%: `invoice.total == sale.total`, `invoice.tax == sale.tax`); `test_invoice_with_discount_and_shipping` (envío 50, descuento 10: totales iguales); `test_xml_precision` (`Cantidad="0.139"`, `ValorUnitario` con 6 decimales, `ClaveUnidad="KGM"`).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** `create_invoice_from_sale` copia `subtotal` y `tax_amount` de cada línea; `unit_price = redondear((subtotal + descuento sin IVA) / quantity, 6)`; `InvoiceItem.discount` guarda el descuento de la línea sin IVA y el XML lo informa en `Descuento`; `invoice.discount` = descuentos a nivel de venta; `shipping_cost > 0` agrega el concepto "Envío" con tasa 0. Presentaciones usan la clave SAT `XBX` si se llaman caja, si no `H87`.
- [ ] **Step 4:** Run. Expected: OK.
- [ ] **Step 5:** Commit `feat: factura cuadrada con la venta`.

### Task 6: Carrito y cobro en el servidor

**Files:**
- Create: `apps/sales/cart.py`, `apps/inventory/services.py`, `apps/sales/test_cart.py`
- Modify: `apps/sales/views.py`, `apps/logistics/views.py`

**Interfaces (Produces):**
- `resolve_code(organization, code: str) -> tuple[Product, ProductPresentation | None] | None` (busca presentación por código y luego producto por código o SKU, sin distinguir mayúsculas)
- `unit_price_for(product, presentation, sale_type) -> Decimal` (presentación con precio propio: ese precio; sin él: factor × precio base; mayoreo −10% salvo precio propio)
- `LineSpec(product, presentation, quantity, unit_label, unit_factor, unit_price, tax_rate, requested_amount)` con propiedad `base_quantity`
- `build_line(product, *, presentation=None, quantity=None, capture_unit=None, amount=None, sale_type='pos') -> LineSpec`
- `class StockError(ValueError)`; `lock_stock(organization, branch, needs: dict[Product, Decimal]) -> dict[Product, Stock]` (con `select_for_update`, dentro de transacción)
- API `add-to-cart`: `{product_id, presentation_id?, quantity?, capture_unit?, amount?, sale_type}`
- API `update-item-quantity`: `{item_id, delta}` o `{item_id, quantity, capture_unit?}`
- Línea JSON: `id, product_id, presentation_id, product_name, quantity, unit_label, allows_decimals, unit_price, subtotal, tax_amount, total, requested_amount`
- `scan-product` devuelve además `presentation_id`; `products-cache` agrega `base_unit, allows_decimals, presentations[{id,name,factor,barcode,price,wholesale_price}], wholesale_price`

- [ ] **Step 1: Pruebas**
  - `test_sale_by_amount`: $25 a $180/kg → total `25.00`, cantidad `0.139`, tras cobrar el stock baja `0.139`.
  - `test_amount_rejected_for_pieces` y `test_amount_rejected_with_presentation`: 400.
  - `test_presentation_moves_base_stock`: 2 cajas de 24 → stock −48; cancelar regresa 48.
  - `test_combined_lines_cannot_exceed_stock`: stock 30, 1 caja de 24 y luego 7 piezas → 400; stock intacto.
  - `test_amount_lines_are_not_merged`; `test_same_product_and_presentation_merge`.
  - `test_set_quantity_turns_amount_line_into_normal_line`.
  - `test_sale_type_change_keeps_requested_amount`: agregar por monto, luego línea en mayoreo; la primera sigue en `25.00`.
  - `test_scan_presentation_barcode`; `test_invalid_quantity_returns_400` (`"abc"`, `"0.5"` en piezas).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implementar; `add-to-cart`, `checkout`, `sale_cancel` y `order_fulfill` usan `cart.py` y `base_quantity`. `order_create` lee cantidades con `parse_quantity`. Eliminar `_parse_positive_int` y `_unit_price_for`.
- [ ] **Step 4:** Run: todas. Expected: OK.
- [ ] **Step 5:** Commit `feat: carrito con unidades, presentaciones y monto`.

### Task 7: Ventas sin conexión en el servidor

**Files:** Modify `apps/sales/views.py` (`_sync_offline_sale`), `apps/sales/tests.py`

**Interfaces:**
- Consumes: `build_line`, `lock_stock`.
- Produces: línea de la cola: `{product_id, presentation_id?, quantity, amount?}`; venta: `{offline_id, items, amount_paid, change, payment_method, sale_type, charged_total?}`.

- [ ] **Step 1: Pruebas**
  - `test_offline_equals_online`: mismas líneas por ambas vías dan el mismo `total` y `tax`.
  - `test_legacy_payload`: `{product_id, quantity: 2}` se acepta en unidad base.
  - `test_amount_line_keeps_amount_after_price_change`.
  - `test_total_difference_is_noted_and_resend_still_deduplicated`: `charged_total` distinto → `notes` empieza con `offline:<id>\n` e incluye "Diferencia"; reenviar devuelve la misma venta.
  - `test_inactive_presentation_or_product_writes_nothing`: `success` falso, 0 ventas, stock intacto.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implementar; la deduplicación busca `Q(notes=marker) | Q(notes__startswith=marker + '\n')`.
- [ ] **Step 4:** Run. Expected: OK.
- [ ] **Step 5:** Commit `feat: sincronizacion offline con unidades`.

### Task 8: Productos y presentaciones

**Files:** Modify `apps/inventory/forms.py`, `apps/inventory/views.py`, `templates/inventory/product_form.html`, `apps/inventory/tests.py`; add `barcode_in_use` a `apps/inventory/services.py`

**Interfaces (Produces):** `barcode_in_use(organization, code, *, exclude_product=None, exclude_presentation=None) -> bool`; `ProductForm` con `base_unit` y `tax_rate`/`is_taxable`; `PresentationFormSet` (inline formset: `name, factor, barcode, price, is_active`, sin borrado físico).

- [ ] **Step 1: Pruebas**: alta de producto en kg con presentación "Bulto 50 kg"; `test_duplicate_barcode_between_product_and_presentation` y `test_duplicate_inside_same_formset` (formulario inválido); `test_base_unit_locked_with_stock`; `test_presentation_from_other_org_cannot_be_edited` (404 o inválido).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implementar. Etiqueta "Precio de venta (con IVA)". Producto y presentaciones se guardan en una transacción.
- [ ] **Step 4:** Run. Expected: OK.
- [ ] **Step 5:** Commit `feat: alta de productos con unidad y presentaciones`.

### Task 9: Entradas de stock, listados y reportes

**Files:** Modify `apps/inventory/services.py`, `apps/inventory/views.py`, `templates/inventory/{stock_intake,stock_list,product_detail,product_list,movement_list}.html`, `templates/logistics/{order_form,order_detail}.html`, `templates/sales/sale_detail.html`, `core/views.py`, `apps/ai_engine/services.py`, `apps/notifications/signals.py`, `apps/sales/views.py`
- Create: `apps/inventory/templatetags/__init__.py`, `apps/inventory/templatetags/quantities.py`, `apps/inventory/test_stock_entry.py`

**Interfaces (Produces):** `add_stock(product, branch, quantity, *, presentation=None, capture_unit=None, user=None, reference='') -> Stock` (crea el movimiento en unidad base, con bloqueo); filtro `{{ valor|qty }}`; `add-stock` y `quick-create` aceptan `presentation_id`, `capture_unit` y (alta rápida) `base_unit`.

- [ ] **Step 1: Pruebas**: entrada de 3 bultos de 50 kg suma `150.000`; entrada de 250 g suma `0.250`; piezas fraccionarias → 400; presentación de otro producto → 404; alta rápida con `base_unit='kg'`; `test_reports_sum_base_quantity` (IA y productos top suman 48 al vender 2 cajas); el listado muestra `0.139` y no `0.139000`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implementar; en `stock_intake.html` agregar selector de presentación y de unidad de captura; cantidades con `step="0.001"` cuando la unidad lo permita.
- [ ] **Step 4:** Run: todas. Expected: OK.
- [ ] **Step 5:** Commit `feat: inventario y reportes con unidades`.

### Task 10: Caja en el navegador y sin conexión

**Files:** Create `static/js/pos-cart.js`, `apps/sales/test_pos_cart_js.py`; Modify `templates/sales/pos.html`, `static/js/pos-offline.js`, `static/sw.js`

**Interfaces:**
- Consumes: `PosMath`, la línea JSON y la caché de la tarea 6, la cola de la tarea 7.
- Produces: `PosCart.addLine(lines, product, {presentationId, quantity, amount, saleType})` → arreglo nuevo (no modifica el recibido); `PosCart.setQuantity(lines, index, quantity)`; `PosCart.totals(lines)`; `PosCart.toOfflineItems(lines)`.

- [ ] **Step 1: Pruebas (ejecutan `node`)**: `addLine` dos veces la misma pieza da cantidad 2, no 3 ni 4; líneas por monto separadas; `totals` de un producto de 116 al 16% da `{100, 16, 116}`; presentación usa su precio; `toOfflineItems` incluye `presentation_id` y `amount`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implementar `pos-cart.js`; en `pos.html` reemplazar `calculateCartTotals`, `addProductOffline` y la doble escritura de `addProduct` por llamadas a `PosCart`; ventana Peso/Medida y $ Monto para unidades con decimales, con captura en g (kg) o ml (L); selector de presentaciones; cantidad editable en el carrito; ticket y cantidades con unidad; todo texto del producto pasa por `escapeHtml`; el alta rápida permite elegir unidad.
- [ ] **Step 4:** `static/sw.js`: `CACHE_NAME = 'processnova-pos-v2'` y agregar `pos-math.js`, `pos-cart.js`, `pos-offline.js` a `OFFLINE_URLS`.
- [ ] **Step 5:** Run: todas. Expected: OK.
- [ ] **Step 6: Verificación en navegador** con servidor local (`--settings=config.settings_test` y una base SQLite en archivo temporal): pieza escaneada suma 1; $25 de jamón muestra 0.139 kg y cobra 25.00; caja descuenta 24; sin red (DevTools, Offline) se vende, se reconecta y el total coincide. Anotar resultado de cada paso.
- [ ] **Step 7:** Commit `feat: POS con granel, presentaciones y monto`.

### Task 11: Ensayo de migración y despliegue

**Files:** Modify `README.md` (sección "Actualizar a la etapa 1")

- [ ] **Step 1:** Pedir al usuario una rama o copia de su base Neon; nunca usar la de producción. El usuario pone la cadena de conexión en su terminal; no se guarda en archivos.
- [ ] **Step 2:** Sobre la copia: anotar totales previos (número de ventas, suma de `total` de pagadas, suma de stock), ejecutar `python manage.py migrate`, repetir y comparar. Expected: ventas y stock idénticos; solo desaparecen borradores.
- [ ] **Step 3:** `python manage.py export_price_changes > precios.csv` y entregarlo al usuario para revisión.
- [ ] **Step 4:** Documentar en README: respaldo, ensayo, avisar a las tiendas que sincronicen ventas pendientes, desplegar, revisar precios.
- [ ] **Step 5:** Ejecutar todas las pruebas, commit `docs: despliegue de la etapa 1` y **pedir autorización al usuario** antes de fusionar a `main` o hacer push.
