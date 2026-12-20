# Etapa 1: unidades, presentaciones y venta a granel

Fecha: 2026-11-30. Estado: pendiente de aprobación del documento.
Las decisiones marcadas **(decisión del constructor)** no se hablaron en la conversación; revísalas.

## Intención

Vender ProcessNovaCore a tiendas de barrio con pequeñas sucursales (abarrotes, ferretería, cremería, frutería, carnicería, papelería, farmacia, materias primas, jarcería, refaccionaria, materiales). Casi todas venden por peso, medida o presentación y muchas "por dinero" ($25 de jamón). Hoy el sistema solo admite cantidades enteras y no conoce unidades, así que esta es la base de todo lo demás.

## Hoja de ruta (cada etapa tendrá su diseño)

1. **Unidades, presentaciones y venta por monto (este documento).**
2. Perfiles de giro y elección de giro al registrarse.
3. Dejarlo vendible: pantallas que fallan y pendientes de la auditoría.
4. Compras, proveedores y traspasos entre sucursales.
5. Cobro de suscripciones y CFDI con PAC real.
6. Extras por giro: báscula, caducidades, lealtad.

## Objetivos

- Cada producto tiene una unidad base; peso, volumen y longitud admiten 3 decimales.
- Presentaciones (caja, bulto, reja, galón, ciento) con equivalencia, código de barras y precio.
- Captura en g y ml.
- Venta por monto que cobra exactamente lo pedido.
- Precios con IVA incluido.
- El POS sin conexión cobra lo mismo que el POS en línea.
- Ningún dato existente se pierde ni cambia de importe.

## No objetivos

Conexión con báscula o lectura de etiquetas de peso; perfiles por giro; órdenes de compra, costos de compra y proveedores; presentaciones dentro de pedidos de logística; lotes y caducidades; timbrado CFDI real.

## Anti-objetivos (sería un fracaso aunque funcione)

- Que cobrar una pieza requiera más pasos que hoy.
- Que ventas pasadas cambien de total al editarse o guardarse.
- Que stock y movimientos dejen de cuadrar por redondeos.

## Restricciones

- Monolito Django actual, plantillas del servidor, JavaScript sin framework, PWA offline.
- Hay que tratar la base de producción como datos reales. `build.sh` ejecuta `migrate` en cada despliegue de Render: la migración debe probarse antes en una copia de PostgreSQL y hacerse con respaldo.
- Dinero con 2 decimales y cantidades con 3, redondeo `ROUND_HALF_UP`, siempre con `Decimal`.

## Enfoques

| | Enfoque | A favor | En contra |
|---|---|---|---|
| A | Un módulo por giro | Libertad total por giro | Cada arreglo se repite hasta 11 veces |
| **B** | **Un núcleo con perfil de giro configurable** | Un solo POS e inventario; agregar giro es casi configuración | Lo muy particular se programa como función activable |
| C | Solo catálogo inicial por giro | Lo más rápido | La caja es igual para todos |

**Elegido por el usuario: B.** Esta etapa construye el núcleo sobre el que los perfiles activarán unidades y funciones.

## Diseño

### Unidades

Catálogo fijo en código (no editable por el cliente) **(decisión del constructor)**. Cada unidad: clave, nombre, si admite decimales y clave SAT.

| Base | Decimales | Clave SAT |
|---|---|---|
| pza, par, juego, caja, paquete, bolsa, manojo, rollo, saco/bulto | no | H87, PR, SET, XBX, XPK, XBG, XBH, XRO, XSA |
| kg, L, m, m³ | sí | KGM, LTR, MTR, MTQ |

Las claves SAT deben cotejarse con el catálogo vigente del SAT antes de usarse. `g` y `ml` son solo unidades de captura (÷1000). Tonelada, galón, cubeta, garrafa, reja, ciento y millar son presentaciones.

### Modelo de datos

- `Product`: nuevo `base_unit` (por defecto `pza`). `price` y `cost` son por unidad base. No se puede cambiar `base_unit` si el producto tiene stock o movimientos.
- Nuevo `ProductPresentation` (tenant): producto, nombre, `factor` (> 0, 3 decimales), código de barras opcional, `price` opcional (si falta: factor × precio base), activo. Las presentaciones con ventas no se borran, se desactivan.
- Un código de barras es único por organización entre productos **y** presentaciones.
- `Stock`, `StockMovement`, `Batch` y `OrderItem`: cantidades a `Decimal(12,3)`.
- `SaleItem`: `quantity` (en la unidad vendida, decimal), `presentation` opcional, `unit_label` y `unit_factor` (copia al vender), `base_quantity` (= quantity × factor, la que mueve stock), `returned_quantity` decimal, `requested_amount` opcional, `price_includes_tax`.
- `InvoiceItem`: `quantity` con 3 decimales y `unit_price` con 6.

### Precios e IVA

- Nuevas líneas (`price_includes_tax=True`): `total = redondear(precio × cantidad) − descuento`; `subtotal = redondear(total / (1 + tasa))`; `IVA = total − subtotal`.
- Líneas existentes (`False`) conservan la fórmula actual y no cambian.
- Migración de precios: productos gravables, `precio = redondear(precio × (1 + tasa))`; exentos sin cambio. El cobro puede diferir hasta medio centavo por unidad respecto a hoy **(decisión del constructor)**. La migración genera un listado de precio anterior y nuevo, y debe poder ejecutarse una sola vez.
- Las ventas en borrador existentes se descartan al desplegar **(decisión del constructor)**.
- Mayoreo: el 10% actual aplica al precio base; una presentación con precio propio no recibe descuento adicional **(decisión del constructor)**.
- Pedidos de logística: mismo criterio de IVA incluido para líneas nuevas, con la misma bandera en `OrderItem` **(decisión del constructor)**.

### Venta por monto

Solo productos con unidad base que admite decimales y sin presentación. `cantidad = redondear(monto / precio, 3)`; el total de la línea es exactamente el monto; subtotal e IVA salen de ese total. Se rechaza si la cantidad resulta 0, el precio es 0 o no alcanza el stock. Cada venta por monto es una línea aparte. Cambiar su cantidad la convierte en línea normal.

### Caja (POS)

- Piezas: igual que hoy (escanear suma 1).
- Producto con decimales: al elegirlo se abre una ventana con pestañas Peso/Medida y $ Monto.

```text
Jamón de pavo        $180.00 / kg
 [ Peso ]  [ $ Monto ]
 Monto: $25.00   →   0.139 kg
 Se cobra: $25.00      [Agregar]
```

- Presentaciones: escanear su código la agrega; al elegir el producto se pueden escoger.
- El carrito muestra cantidad con unidad y permite escribir la cantidad. Líneas se agrupan por producto + presentación.
- El total y el IVA se calculan con la misma regla en servidor y navegador; manda el servidor.

### Sin conexión

- La caché de productos incluye unidad, decimales y presentaciones.
- La venta guardada envía por línea: producto, presentación, cantidad y, si aplica, monto.
- Al sincronizar, el precio es el del servidor (como hoy); una línea por monto conserva el monto **(decisión del constructor)**. Si el total difiere de lo cobrado, la venta se registra y queda anotada la diferencia.
- Ventas pendientes con el formato viejo se aceptan como unidad base.
- Subir la versión de caché de `static/sw.js`.
- Corregir de paso: al agregar sin conexión, `addProduct` modifica el mismo arreglo que `addProductOffline` y puede duplicar cantidades (visto en el código, sin reproducir).

### Inventario

Alta de producto: unidad base y presentaciones. Entrada de stock, alta rápida e inventario inicial permiten elegir presentación y convierten a unidad base. Listas, detalle y movimientos muestran la unidad y quitan ceros sobrantes (`2`, `0.139`).

### Efectos en otros módulos

- Pedidos: cantidades decimales en unidad base.
- Facturas: subtotal, IVA y total **idénticos** a los de la venta; precio unitario sin IVA = subtotal / cantidad; clave de unidad según la unidad vendida.
- Reportes, tablero e IA: sumar `base_quantity`, sin truncar con `int()`.
- Notificaciones y CSV: mostrar unidad.

## Pruebas de aceptación

1. $25 de un producto a $180/kg: total 25.00, cantidad 0.139, stock baja 0.139.
2. Producto de $116 gravado: total 116.00, subtotal 100.00, IVA 16.00.
3. 2 cajas de factor 24: stock baja 48; el movimiento lo refleja en base.
4. 250 g se guardan como 0.250 kg.
5. 0.5 piezas se rechaza.
6. Venta anterior a la migración conserva su total al guardarse.
7. La misma venta en línea y sin conexión da el mismo total.
8. Cancelar una venta con presentación regresa el stock en base.
9. La factura de una venta coincide al centavo.
10. Código de barras repetido entre producto y presentación se rechaza.
11. La migración sobre datos de ejemplo conserva stock y convierte precios.
12. Las pruebas existentes siguen pasando (ajustando las que asumen IVA agregado).

## Queda a criterio del constructor

Estructura de archivos y nombres internos, formulario de presentaciones (formset u otro), estilo visual dentro del actual y orden de las tareas.
