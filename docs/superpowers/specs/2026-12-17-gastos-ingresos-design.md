# Gastos e ingresos — diseño

**Estado:** aprobado (2026-12-17). Maqueta: `2026-12-17-gastos-ingresos-maqueta.html` (datos inventados).

## Intención

Que el dueño o el encargado sepa cuánto entró, cuánto salió y cuánto quedó en el mes, por sucursal, sin llevarlo aparte. Hoy las listas de ingresos y gastos son de solo lectura y no hay dónde anotar un gasto.

## Lo que ya existe

- Cada venta cobrada crea su ingreso sola; al cancelarla se crea uno negativo (`apps/sales/models.py`, `apps/sales/views.py`).
- Existen `Income` y `Expense` (`apps/finance/models.py`), sin sucursal, sin autor y sin forma de anular.
- Finanzas solo la ven administrador y encargado de sucursal.

## Qué se construye

1. **Resumen del mes:** la cuenta en renglones (ventas de la caja, otros ingresos, gastos por categoría) con «Entró», «Salió» y «Quedó»; tabla por sucursal; flechas para cambiar de mes.
2. **Gastos:** formulario a la vista (monto, categoría, fecha, sucursal, nota opcional) y lista del mes, con «Corregir» y «Anular».
3. **Ingresos:** las ventas juntas por día y sucursal; los demás ingresos se anotan, corrigen y anulan igual que un gasto.
4. **Facturas:** pasa a ser una pestaña; la pantalla no cambia.

## Reglas

- Nada se borra. Anular pide el motivo y guarda quién y cuándo; el renglón queda a la vista.
- Lo anulado no cuenta en ningún total: resumen, API de finanzas y Asistente IA.
- Monto mayor que cero. No se admiten fechas futuras.
- El ingreso de una venta no se edita ni se anula desde Finanzas.
- El encargado ve, anota y corrige solo su sucursal. El administrador ve todas y filtra. *(Propuesta: hoy el encargado ve los totales de todo el negocio.)*
- Categoría nueva: «Mercancía».

## Aparte, en la misma rama *(propuesta)*

El botón «Timbrar CFDI» hoy inventa un folio fiscal y la factura dice «CFDI Timbrada». Se quita el botón y las facturas muestran «Sin timbrar · sin validez fiscal», incluidas las ya marcadas.

## Datos

`Income` y `Expense` ganan sucursal, quién lo anotó, y anulación (quién, cuándo, motivo). Los ingresos de ventas anteriores toman la sucursal de su venta. La migración solo agrega columnas y rellena esa.

## No incluye

Proveedores y compras (siguen después), foto del comprobante (el disco del hosting se borra en cada despliegue), corte de caja, forma de pago, gastos que se repiten, presupuestos, cuentas contables.

## Límites conocidos

- Una venta hecha sin conexión cuenta el día en que se sincroniza.
- Los gastos anteriores sin sucursal aparecen como «Sin sucursal», solo para el administrador.

## Enfoques

Se extienden `Income` y `Expense` y sus pantallas. La alternativa, un modelo nuevo de movimientos de caja, duplicaría lo que las ventas ya registran y obligaría a migrar.

## Rama y coordinación

`gastos-ingresos`, sale de `rediseno-fase-2`. Cubre tres de las pantallas de Finanzas de la fase 3 del rediseño (tablero, ingresos, gastos).
