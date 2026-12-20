# Clientes (CRM) — diseño

**Estado:** aprobado (2026-12-20, «Aprobada, programar»), con mis propuestas en las cuatro decisiones. Maqueta: `2026-12-20-crm-maqueta.html` (datos inventados).

## Intención

Que el dueño, el encargado y quien atiende la caja sepan quién les compra, cuándo volvió por última vez y a quién escribirle para que regrese, sin llevar una libreta aparte.

## Lo que ya existe

`Customer`, `Segment`, `Interaction` (con `Lead`, `Opportunity`, `Campaign` que nada usa), `Sale.customer`, y los totales guardados en el cliente (`lifetime_value`, `total_orders`, `last_purchase_date`). La caja carga a todos los clientes en una lista desplegable. Hoy 10 de las 18 rutas del módulo dan error 500 por falta de plantilla, un empleado puede eliminar clientes con un solo POST y la ficha no muestra las compras (la vista las manda, la plantilla las ignora).

## Qué se construye

Una sección «Clientes» con tres pestañas, la captura y la caja:

1. **Clientes:** búsqueda por nombre o celular, filtro por segmento, dos tarjetas («Compraron en 30 días» y «Llevan 30 días o más sin venir»), última compra y comprado en 90 días. El administrador puede filtrar por sucursal.
2. **Sin venir:** quiénes llevan 15, 30 o 60 días sin comprar, con el mensaje de WhatsApp escrito y editable. «Abrir WhatsApp y anotarlo» abre WhatsApp, deja una nota «WhatsApp» y esconde al cliente de la lista 7 días.
3. **Segmentos:** alta de segmento (hoy da error) y cuánto compra cada uno.
4. **Nuevo cliente / editar:** nombre, celular y segmento; correo, RFC y dirección en «Más datos».
5. **Ficha:** comprado en 90 días, compras, ticket promedio, última compra, últimas 5 compras, lo que más compra, notas (Llamada, Visita, Nota) y los datos. Botón de WhatsApp.
6. **Caja:** un buscador por nombre o celular en lugar de la lista; si no existe, «Nuevo cliente» ahí mismo (se guarda al cobrar).

## Reglas

- Un cliente es de toda la empresa. Lo que cambia por sucursal es lo que se ve de sus compras.
- Las fechas (última compra, 30 días, sin venir) son de toda la empresa; los montos, de la sucursal que se mira.
- Administrador: ve montos de todas las sucursales y puede filtrar por una. Encargado: ve a todos los clientes, pero montos y compras solo de su sucursal. Empleado: ve nombre, celular, segmento, última compra y notas; ningún monto, compra ni «lo que más compra».
- Eliminar: solo administrador y encargado, con confirmación en la ficha, solo por POST. Las ventas y los ingresos se quedan sin nombre. Si el cliente tiene facturas o pedidos de logística no se elimina (hoy se borrarían en cascada): se avisa.
- «Compraron en 30 días» y «Sin venir» cuentan solo ventas pagadas. Quien nunca compró no está en «Sin venir».
- Dos clientes no pueden compartir celular (se comparan los últimos 10 dígitos, sin importar espacios, guiones ni la lada). En la caja, un celular que ya existe usa a ese cliente.
- El celular, si se escribe, lleva de 10 a 15 dígitos (con lada); es lo que pide WhatsApp.
- El sistema no manda nada: abre WhatsApp con el texto escrito y la persona lo envía.
- Las ventas dejan de crear la nota «Venta completada»; las que ya existen se esconden de la ficha. Las compras salen de las ventas.
- Prospectos, oportunidades, campañas, analítica y la lista de interacciones se quitan: sus direcciones mandan a Clientes. Los modelos se quedan (admin, avisos, asistente).

## Datos

`Interaction.type` gana `visit` (Visita), `whatsapp` (WhatsApp) y `note` (Nota); solo cambian las opciones, sin datos nuevos. Nada más. Lo de «escondido 7 días» sale de las notas «WhatsApp» de los últimos 7 días.

## No incluye

Fiado, puntos y cupones, mensajes automáticos o masivos, importar de Excel, juntar duplicados, facturar con el RFC del cliente, y cambios a ventas, inventario o finanzas (salvo que la venta ya no crea la nota).

## Límites conocidos

- Las ventas capturadas sin conexión no llevan cliente (como hoy).
- La búsqueda por nombre no distingue mayúsculas, pero sí acentos: «jose» no encuentra «José».
- La lista muestra los primeros 100; para acotar se busca.

## Enfoques

Los montos y fechas se calculan al abrir la pantalla desde las ventas pagadas (una consulta con agregados), no con los totales guardados en el cliente, porque estos no saben de sucursales. La alternativa, tablas de resumen por cliente y sucursal, agrega migraciones y se desfasa. «Se guarda al cobrar» crea al cliente dentro de la misma transacción de la venta, para que una venta que falla no deje clientes sueltos.

## Rama y coordinación

`crm-clientes`, sale de `proveedores-compras` (necesita el riel, los estilos nuevos y `whatsapp_url`).
