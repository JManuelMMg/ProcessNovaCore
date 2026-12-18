# Proveedores y compras — diseño

**Estado:** aprobado (2026-12-18, «Sí, prográmala»). Maqueta: `2026-12-18-proveedores-compras-maqueta.html` (datos inventados).

## Intención

Que el dueño o el encargado sepa a quién le compra, cuánto le cuesta cada cosa, qué debe y qué tiene que pedir, sin llevarlo aparte.

## Lo que ya existe

`Supplier`, `SupplierProduct`, `PurchaseOrder` y `PurchaseOrderItem` (solo en el admin), `Expense.supplier`, la entrada de inventario por presentaciones (`inventory.services.add_stock`) y el costo del producto (`Product.cost`).

## Qué se construye

Una sección «Compras» con tres pestañas y la captura:

1. **Compras:** lo comprado en el mes, lo que se debe y la lista, con «Ya la pagué» y «Anular».
2. **Registrar compra:** proveedor (o uno nuevo ahí mismo), sucursal, fecha, nota, y los productos por caja o por unidad. Avisa si el costo subió, bajó o ya se pierde, y deja cambiar el precio de venta.
3. **Por pedir:** lo que está en su mínimo, agrupado por sucursal y por el último proveedor. «Armar pedido» lo guarda y deja el mensaje listo para WhatsApp. «Ya llegó» abre la captura llena.
4. **Proveedores:** alta, corrección, comprado en el mes y deuda.

## Reglas

- El costo que se captura es lo que se pagó, con impuesto incluido.
- Una compra suma existencias en la sucursal y deja el costo del producto en el de esa compra, por unidad base.
- El gasto «Mercancía» nace al pagar: con la fecha de la compra si ya estaba pagada, o con la de hoy si se paga después. Desde Finanzas no se corrige ni se anula.
- La deuda son las compras recibidas, sin pagar y sin anular, de cualquier mes.
- Nada se borra. Anular pide el motivo, saca la mercancía (solo si todavía alcanza), anula el gasto y regresa el costo al anterior.
- Las entran administrador y encargado; el encargado solo su sucursal. Los proveedores son de toda la empresa. El empleado sigue usando «Entradas», sin costos.
- El mensaje de WhatsApp lo envía la persona; el sistema solo lo abre escrito.
- Lo que ya va en un pedido pendiente no se vuelve a sugerir. La cantidad sugerida es la de la última compra.

## Datos

`PurchaseOrder` gana fecha de pago, gasto, clave contra doble envío y anulación; su número pasa a ser único por empresa (hoy lo es entre todas). Sus renglones ganan presentación, factor, cantidad en unidad base y costo anterior, con 3 decimales. Los totales pasan a tratar el impuesto como incluido (hoy lo suman dos veces).

## No incluye

Pagos en abonos, devoluciones al proveedor, facturas o XML del proveedor, adjuntos, ni aprobación de pedidos.

## Límites conocidos

- Un producto que nunca se ha comprado sale como «Todavía sin proveedor».
- El encargado ve en Proveedores los montos de su sucursal, no los de todo el negocio.

## Enfoques

Un mismo registro es el pedido y, al llegar, la compra (`PurchaseOrder`). La alternativa, un modelo de compra aparte del pedido, duplicaría renglones y totales. Se descartó quitar «Por pedir»: los mínimos de inventario ya existen.

## Rama y coordinación

`proveedores-compras`, sale de `gastos-ingresos` (necesita sus gastos con sucursal y anulación).
