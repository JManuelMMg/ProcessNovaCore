# Finanzas: tablero con gráficas y tablas — diseño

**Estado:** aprobado (2026-12-21, «Sí, sigue»). Maqueta: pendiente (`2026-12-21-finanzas-tablero-maqueta.html`, datos inventados); no se programa hasta que el usuario la apruebe.

## Intención

Que el dueño o el encargado de una tienda vea cómo va su dinero del mes de un vistazo (qué entró, a dónde se fue, cómo va contra el mes pasado) sin leer listas, y que el producto se vea profesional al enseñarlo. El usuario pidió que se vea «como Power BI».

## Lo que ya existe

- La pestaña Resumen (`finance:dashboard`) es solo texto: «La cuenta del mes» (entró, salió, quedó, gastos por categoría) y una tabla por sucursal. No hay gráficas en ninguna parte del sistema.
- `Period` y `limit` (`apps/finance/scope.py`): mes y sucursal por la dirección (`?mes=AAAA-MM&sucursal=N`); solo el administrador central ve todas las sucursales, el encargado y el empleado ven la suya; `active()` deja fuera lo anulado.
- Datos: `Income` (tipo, monto, fecha, sucursal, venta), `Expense` (categoría, monto, fecha, sucursal), `SalesPayment` (monto y forma de pago de cada venta), `Sale` (estado).
- La base ya carga CSS y scripts propios (`static/css/tailwind.css`, `static/js/pn-ui.js`); la política de seguridad (CSP) solo admite lo propio y dos CDN. Las pruebas de JavaScript viven en `tests/js` (node).

## Qué se construye

La pestaña Resumen pasa a ser un tablero:

1. **Filtros:** mes y sucursal, como hoy.
2. **Tarjetas:** Entró, Salió, Quedó y Ventas (número de ventas pagadas), cada una con ▲▼ y % contra el mes anterior (misma sucursal).
3. **Día por día:** línea de lo que entró contra lo que salió, con el detalle al pasar el cursor.
4. **En qué se fue el dinero:** dona por categoría de gasto.
5. **Últimos 6 meses:** barras de entró y salió, hasta el mes elegido.
6. **Cómo te pagan:** barras por forma de pago (suma de los pagos de las ventas del mes).
7. **Por sucursal:** barras de entró y salió. Solo para el administrador, con «todas las sucursales» y más de una sucursal.
8. **Detalle:** tabla de movimientos (fecha, tipo, concepto, sucursal, monto, enlace para editar) con búsqueda, orden por columna, paginación en pantalla y «Descargar CSV».

## Cómo interactúa

- Un clic en una porción o barra filtra todo lo demás (tarjetas, gráficas y tabla). Otro clic, o «Quitar filtro», lo limpia. Un chip dice qué filtro está activo.
- Se combinan la sucursal y UNA de estas dos: categoría de gasto o forma de pago.
  - Categoría de gasto: el tablero muestra solo gastos de esa categoría y «Entró» queda en «—».
  - Forma de pago: el tablero muestra las ventas que incluyeron al menos un pago de esa forma, con su importe completo, y «Salió» queda en «—». El chip lo dice («Ventas con pago en tarjeta»), porque la barra suma pagos y puede diferir de ese total cuando una venta se pagó con dos formas.
- Los filtros por clic ocurren en el navegador, sin recargar. Mes y sucursal recargan la página, como hoy.

## Reglas

- Misma visibilidad que hoy: `limit` por rol. Quien no es administrador nunca recibe movimientos de otras sucursales en la página.
- Lo anulado no cuenta ni aparece, igual que en los totales actuales.
- Las cifras salen de las mismas fuentes que «La cuenta del mes» y deben cuadrar con las pestañas Gastos e Ingresos del mismo mes y sucursal (hay prueba).
- Los datos viajan en la misma página (`json_script`), sin segunda petición. Las tarjetas y una tabla de texto por gráfica se pintan en el servidor: sin JavaScript se lee todo, solo faltan los dibujos. Esa tabla también sirve para lector de pantalla e impresión.
- Todo texto que venga de los datos (conceptos, nombres de sucursal) se inserta con `textContent`, nunca con `innerHTML`: la auditoría de noviembre encontró XSS de ese tipo.
- Colores de marca (`brand-*`, `ok`, `err`, grises). El color nunca es lo único que distingue una serie: lleva etiqueta o patrón. Se respeta «reducir movimiento».
- Dinero en pesos con formato `es-MX`. El % contra el mes anterior se muestra «—» si el mes anterior fue cero.
- El detalle trae hasta 2 000 movimientos; si hay más, un aviso pide filtrar por sucursal o usar las pestañas Gastos e Ingresos.
- Fechas en hora local (`timezone.localdate`), no en UTC.

## Enfoques considerados

- **A. Script propio con SVG (elegido).** Funciones pequeñas y puras (escalas, ejes, arcos de la dona), probadas con node; usa los colores de marca, cumple la CSP y no suma dependencias. Cuesta escribir y probar cada gráfica (línea, dona, barras) y sus interacciones.
- **B. Chart.js como copia local en `static/js`.** Menos código propio, con descripciones emergentes y animación ya hechas. Pero dibuja en `canvas` (no se estiliza con CSS ni lo lee un lector de pantalla), pesa más que todo el JavaScript actual junto, y cada actualización es manual.
- **C. Servicio de BI externo (Power BI incrustado, Metabase, Superset).** Es lo más potente, pero cuesta, pide cuenta o servidor aparte, saca los datos de la tienda del sistema y rompe el permiso por sucursal. Descartado.

Se eligió A por consistencia con el resto del sistema y para conservar el control de quién ve qué. La elección entre A y B es mía; el usuario aprobó «un script propio, sin cargar nada de internet».

## No incluye

Constructor de gráficas del usuario; ganancia por producto (el costo del producto es opcional); rango de fechas libre (queda el mes más la comparación de 6 meses); cambios en las pestañas Gastos, Ingresos y Facturas; gráficas de facturas timbradas (el timbrado es simulado).

## Pruebas

- Django: datos del tablero por rol (administrador contra encargado y empleado), por sucursal, con anulados fuera, mes anterior, últimos 6 meses, formas de pago, cuadre con Gastos e Ingresos, y la vista (200, sin datos ajenos).
- Node: funciones puras (escalas, % de cambio, filtro combinado, orden, CSV).
- Recorrido en navegador a 375, 768 y 1280 px con una base SQLite desechable, nunca con la base externa del `.env`.

## Qué queda al constructor

Organización de archivos (por ejemplo `apps/finance/board.py` para los datos y `static/js/finance-board.js` para las gráficas), tamaños y animación, cómo se ordena la tabla, el formato exacto del CSV (UTF-8 con BOM para que Excel lo abra bien) y el estado vacío de un mes sin datos.
