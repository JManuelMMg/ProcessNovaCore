# Rediseño de ProcessNova: sistema visual, esperas y caja

Fecha: 2026-12-17. Estado: pendiente de aprobación.
Lo que decidió el usuario está en «Decisiones del usuario». Las marcadas **(decisión del constructor)** no se hablaron en la conversación; revísalas.

## Intención

ProcessNova se vende a tiendas pequeñas con sucursales (abarrotes, cremería, carnicería, frutería, ferretería y más). Hoy se siente de prototipo. El usuario pidió cambiar el diseño de **todo el sistema** para que sea más atractivo, con colores nuevos y una experiencia más precisa. En la prueba local del 2026-12-17 se vio:

- Una animación de bienvenida (`templates/base.html`, bloque `splash-screen`) tapa cada página unos 4 segundos, caja incluida.
- Un botón de menú flotante tapa títulos y enlaces «Volver» en pantallas angostas.
- Los avisos salen arriba de la página, lejos del botón que los causó.
- En pantallas angostas el carrito de la caja queda debajo de los productos.
- Emojis como íconos y un degradado azul que no ayudan a leer.
- Escribir `0.5` en la cantidad de escaneo de una pieza agrega 1 sin avisar (`getScanQuantity` usa `parseInt`).

## Decisiones del usuario

- **Caja:** dirección B, «teclado numérico a la vista» (ticket a la izquierda, lista de productos al centro, teclado a la derecha).
- **Colores:** Paleta 1, «turquesa y pizarra», en claro. Un solo tema; no hay modo oscuro.
- **Técnicas pedidas:** skeleton screens, shimmer, logo SVG dibujado, barra de progreso superior y UI optimista.
- **Alcance:** todo el sistema, no solo la caja.

## Alcance y fases

Es un proyecto de cuatro fases. Cada una tiene su propia rama, su propio plan y se aprueba por separado. La fase 1 deja listo lo común, de modo que **todas las pantallas cambian de color y de armazón desde la primera fase**; después se rediseña el contenido de cada una.

| Fase | Contenido |
|---|---|
| **1** | Se ejecuta en dos planes. **1A, fundación** (plan `2026-12-17-rediseno-fase-1a-fundacion.md`): colores y tipografía (tokens), armazón (riel), barra de progreso, esqueletos con brillo, logo dibujado, ayudante de UI optimista, pantalla de inicio de sesión. **1B, caja B**: se planea después de 1A, porque la caja actual tiene unas 107 pruebas atadas a sus elementos y funciones y conviene planearla sobre el armazón ya hecho |
| **2** | Inventario (9 plantillas): lista, detalle con presentaciones, formulario de producto, entrada de existencias, movimientos |
| **3** | Ventas (3), tablero, Finanzas (6) y CRM (5): historial, ticket, factura, reportes |
| **4** | Logística (9), RRHH (4), Asistente IA (1), Correo (3), Equipo y sucursales (10), resto de acceso y registro (9), landing, confirmaciones |

Los defectos hallados en la prueba se arreglan en la fase de su pantalla: «None» en ubicación y «Barcode:» en inglés (fase 2); folio del ticket, 6 decimales en la factura, ventas canceladas visibles y factura borrador de una venta cancelada (fase 3); las 16 plantillas que faltan (fase 4, enlazado con la etapa 3 de la hoja de ruta comercial).

## No objetivos

Modo oscuro (queda anotado como idea futura). Cambiar cálculos de totales, unidades, IVA, permisos o sincronización sin conexión. `templates/empresa.html` (la página de AxtarGet Development, con su propia marca y tipografía; **decisión del constructor**: se deja como está). Lectura de báscula. Teléfonos como equipo de caja (la caja es para tableta y computadora). Un framework de JavaScript nuevo.

## Anti-objetivos

Que cobrar una pieza lleve más toques que hoy. Que una animación retrase el trabajo del cajero. Que un efecto optimista deje un total, un inventario o un cobro incorrectos. Que algo falle en silencio. Que la caja deje de funcionar sin conexión. Que el lector de códigos pierda el foco de escaneo. Que el esqueleto o la barra se queden pegados si la navegación se cancela o se vuelve con «atrás».

## Restricciones

- Monolito Django con plantillas de servidor, JavaScript sin framework, PWA con `static/sw.js` (se sube la versión de caché cada vez que cambian los scripts), Tailwind v4 compilado: `assets/tailwind.input.css` produce `static/css/tailwind.css` con `npm run build:css` (el archivo compilado está versionado; hay que correr `npm install` antes la primera vez).
- La caja nueva depende de unidades, presentaciones y venta por monto, que viven en la rama `etapa-1-unidades` y **todavía no están en `main`**. Cada fase se construye en una rama nueva partiendo de `etapa-1-unidades`, en una carpeta de trabajo aparte, sin tocar la carpeta actual del usuario (que tiene cambios sin guardar en `main`). La etapa 1 debe llegar a `main` antes que el rediseño; eso lo decide el usuario siguiendo la guía de despliegue del README.
- Nada se fusiona, sube ni despliega sin permiso explícito del usuario. Las pruebas corren siempre con `manage.py test apps --settings=config.settings_test` y la verificación en navegador usa una base SQLite desechable, nunca la del `.env`.
- Textos en español. Tipografía del sistema (`Segoe UI`, `system-ui`), sin fuentes descargadas, para que todo cargue igual sin conexión.
- El logo definitivo debe salir del archivo vectorial del usuario. La versión dibujada para las maquetas es un trazado aproximado hecho a ojo desde el logo en JPEG.

## Enfoques considerados

**Cómo construir el cambio:**

| | Enfoque | A favor | En contra |
|---|---|---|---|
| **1** | **Base común (tokens, armazón, esperas) y luego pantalla por pantalla** | Todo cambia de color desde la fase 1; cada fase reutiliza lo mismo; riesgo repartido | Entre fases conviven pantallas nuevas y a medias |
| 2 | Reescribir todas las pantallas en una sola rama | Resultado parejo al final | Una rama enorme, imposible de revisar o revertir, y semanas sin probar con tiendas |
| 3 | Solo recolorear | Barato | No cambia la experiencia de cobro ni de espera, que es lo pedido |

**Elegido: 1 (decisión del constructor; el usuario habló de resultados, no de cómo hacerlo).**

**Cómo cambiar el azul actual por el turquesa:** hay unos 410 usos de clases `blue` e `indigo`: 372 en 48 de las 65 plantillas y el resto en los `forms.py` de cinco apps (CRM, RRHH, inventario, correo y equipo), que ponen clases en los campos. `landing.html` y `empresa.html` usan sus propias variables CSS (`--blue-*`), no clases de Tailwind: `landing.html` se resuelve en la fase 4 y `empresa.html` queda fuera.

| | Enfoque | A favor | En contra |
|---|---|---|---|
| **a** | **Renombrar `blue-*` a `brand-*` con una sustitución mecánica y definir `brand` en `@theme`** | Nombres honestos; un solo lugar para ajustar el color | Un diff grande pero mecánico, que se revisa con una búsqueda de que no queden `blue`/`indigo` |
| b | Mantener `blue-*` y redefinir su valor a turquesa | Casi no hay diff | Un `blue-600` que es turquesa confunde a quien mantenga el código |

**Elegido: a (decisión del constructor).** Los grises (`gray-*`, 936 usos en plantillas) también se redefinen en `@theme` con la escala pizarra de la paleta para que el conjunto se vea coherente; los verdes, rojos y amarillos de estado se conservan (ver colores).

## Sistema visual

**Colores (Paleta 1)**. Los valores exactos viven en `@theme`:

| Uso | Valor |
|---|---|
| Fondo de página | `#EDF2F2` |
| Superficie (tarjetas, paneles) | `#FFFFFF` |
| Texto principal | `#1D242C` |
| Texto secundario | `#5C6772` |
| Líneas | `#D7E0E1` |
| Acción principal (botones, enlaces, foco) | `#0A7D74` (contraste 5:1 con texto blanco) |
| Turquesa vivo (solo decorativo: logo, barra de progreso, brillos; nunca como color de texto) | `#2EC4B6` |
| Fondo suave de selección | `#D9F3EF` |
| Riel de navegación | `#1D242C`, texto `#8FA0AB`, activo `#2A343E` |
| Éxito | `#0B7A5A` sobre `#D9F3EA` |
| Aviso (ámbar) | `#6B4700` sobre `#FBECC9` **(decisión del constructor)** |
| Error | `#A12622` sobre `#FDECEA` **(decisión del constructor)** |

**Tipografía:** una sola familia del sistema; números con cifras tabulares (importes alineados); títulos 650 de peso; cuerpo 14 px; el total de la caja a 44 px.

**Forma:** radios de 10 a 16 px; sombras suaves de una sola capa; sin degradados de fondo, sin emojis, sin tarjetas dentro de tarjetas.

**Íconos:** SVG dibujados en un sprite único (`templates/partials/icons.html`), trazo de 1.75 px, tamaño 18 px.

**Componentes comunes** (clases en `assets/tailwind.input.css`): botón primario, secundario y de texto; campo; pastilla; segmentado; tabla; tarjeta; aviso en línea. Todos con foco visible, objetivos de al menos 44 px y estados deshabilitado, cargando y error.

## Armazón (todas las páginas)

- Se elimina la animación de bienvenida actual y el botón de menú flotante.
- **Riel de 64 px** a la izquierda con el logo, cinco destinos con ícono y etiqueta corta de 11 px (Caja, Ventas, Inventario, Clientes, Finanzas) y un botón «Más» que abre un panel con el resto (RRHH, Logística, Asistente IA, Correo, Equipo, Sucursales), el usuario, el rol y Cerrar sesión **(decisión del constructor: las etiquetas bajo los íconos)**. Se conserva exactamente la visibilidad por rol que hoy tiene la barra lateral.
- En pantallas angostas el riel pasa a una barra inferior con los mismos destinos.
- La barra de progreso va fija en el borde superior, sobre todo lo demás.

## Esperas y respuesta

### 1. Logo dibujado

- Componente SVG único (`templates/partials/logo_mark.html`), que usan el riel (estático), la pantalla de inicio de sesión y la presentación.
- Secuencia (≈ 2.2 s): se traza el hexágono (0 a 0.8 s), corren los circuitos en cascada (desde 0.45 s), se enciende el núcleo (1.15 s), el nombre se descubre de izquierda a derecha (1.2 s) y aparece «AxtarGet Development» (1.7 s). Cada trazo usa `pathLength="1"` y `stroke-dashoffset`.
- **Dónde se reproduce:** (a) en la pantalla de inicio de sesión, sin bloquear nada; (b) como presentación una sola vez por sesión del navegador, en la primera página que se abre tras iniciar sesión, **saltable con clic o cualquier tecla** (`sessionStorage` dentro de `try/catch`). **Nunca** en la caja ni cuando no hay conexión **(decisión del constructor)**. El contenido de la página se carga debajo y se descubre al terminar.
- Con `prefers-reduced-motion` el logo aparece completo, sin trazado.
- El nombre y el lema se escriben como texto real (accesible); el SVG lleva `aria-hidden` y un `title` en el enlace.
- El trazado definitivo se rehace con el archivo vectorial del usuario, solo cambia el contenido del SVG.

### 2. Barra de progreso superior

- Línea de 3 px con degradado turquesa (`#0A7D74` a `#2EC4B6`).
- **Arranca** al hacer clic en un enlace del mismo sitio (no `target="_blank"`, no descarga, sin teclas modificadoras, no solo `#ancla`), al enviar un formulario y en las llamadas del ayudante `pn.fetch` iniciadas por el usuario.
- Avanza por tramos (≈ 28 % rápido, 64 %, 84 % lento) y **se completa y se desvanece** al terminar la solicitud o al cargar la nueva página. En una carga completa de página, la nueva página arranca sin barra.
- Con `prefers-reduced-motion` no lleva brillo ni movimiento fluido (se ve avanzar por saltos).
- Es solo indicador: no bloquea clics.

### 3. Esqueletos con brillo (skeleton y shimmer)

- **Al navegar:** al hacer clic en un enlace principal (riel o lista), si pasan más de **120 ms** sin respuesta, el contenido principal se reemplaza por el esqueleto del tipo de pantalla de destino (`data-skeleton="lista|tabla|formulario|detalle|tablero|caja"`; por defecto, genérico). El riel y la barra superior no se tocan. Con menos de 120 ms no se muestra nada (evita parpadeos).
- **Dentro de la página:** mientras llegan datos pedidos por script (lista de productos de la caja, búsquedas de existencias, respuesta del asistente), se muestra el esqueleto de esa zona y los datos entran sin salto de diseño (mismas alturas).
- **Brillo:** degradado de 1.4 s que recorre la forma. Con `prefers-reduced-motion` queda quieto.
- **No se debe quedar pegado:** si la navegación se cancela (Esc, descarga, error de red), un temporizador de seguridad de 10 s restaura la pantalla; al volver con «atrás» (`pageshow` con `persisted`) se quita cualquier esqueleto o barra residual.
- La primera carga de una página no usa esqueleto: el servidor ya la entrega completa.
- Un enlace puede desactivarlo con `data-no-skeleton` (descargas, ticket para imprimir).

### 4. UI optimista

Se aplica **solo** donde la acción es de la propia página, casi siempre sale bien y se puede revertir.

| Acción | Comportamiento |
|---|---|
| Caja: agregar, quitar o cambiar la cantidad de una línea | La línea y el total cambian de inmediato (cálculo local con `pos-math.js`), la línea muestra un giro pequeño mientras el servidor confirma. Al llegar la respuesta **mandan los totales del servidor**; si difieren, se muestran los del servidor y la línea se resalta. Si falla, la línea se revierte y el aviso sale junto a ella con «Reintentar» |
| Correo: marcar leído o no leído | El indicador cambia al instante; si falla, vuelve atrás con aviso |
| Listas: eliminar un registro | La fila se oculta y aparece «Eliminado · Deshacer» durante 6 s; la eliminación real se envía al terminar ese tiempo, o al salir de la página (envío en segundo plano). Se activa pantalla por pantalla en las fases 2 a 4 |

**Nunca optimista** (esperan la confirmación del servidor, con el botón en estado «Procesando…»): cobrar (`Cobrar`), cancelar una venta, emitir o timbrar facturas, pagos, movimientos de inventario, cambios de permisos, invitaciones y cualquier acción con dinero o irreversible.

**Reglas comunes:** cada acción optimista lleva un identificador de cliente para que un reintento no duplique la línea (la venta ya se deduplica con `Sale.notes = "offline:<id>"`); ningún error se traga en silencio; si no hay conexión, la caja mantiene su cola de ventas como hoy. Todo pasa por el ayudante `pn.optimistic(aplicar, enviar, revertir)` en `static/js/pn-ui.js`, para que haya un solo lugar con estas reglas.

## Caja B

**Zonas (desde 1100 px):** ticket a la izquierda (392 px), lista de productos al centro (260 px) y panel de teclado a la derecha. Arriba de las dos últimas, la barra de escaneo.

```text
┌──┬───────────────┬────────────────────────────────────────┐
│PN│ Venta actual  │ [ Escanea o escribe un nombre ] ● En línea │
│  │ Jamón  $25.00 ├──────────────┬─────────────────────────┤
│Ca│ Refresco $480 │ Jamón $180/kg│ Jamón de pavo           │
│Ve│ Queso   $40.00│ Refresco $10 │ [Peso][Monto $][Pieza]  │
│In│               │ Queso $160/kg│      $ 25.00            │
│Cl│ Total $545.00 │ Tortillas ...│ = 0.139 kg · se cobra   │
│Fi│ [Efectivo][..]│              │ 7 8 9 $10 / 4 5 6 $20   │
│⋯ │ [Cobrar $545] │              │ 1 2 3 $50 / 0 . ⌫ Agregar│
└──┴───────────────┴──────────────┴─────────────────────────┘
```

**Barra superior de la caja:** escaneo (con el foco siempre que no se esté usando el teclado), estado En línea o Sin conexión, ventas por sincronizar con su botón Reintentar, sucursal, Menudeo o Mayoreo y botón de cámara. Reutiliza los controles actuales.

**Lista de productos:** filas compactas con nombre, código, existencia con su unidad y precio por unidad base; chips de categoría arriba. Un producto agotado o inactivo se ve apagado y no se puede agregar.

**Teclado y panel:**
- **Pieza** (unidad que no admite decimales): tocar la fila agrega 1, igual que hoy; el teclado captura una cantidad entera y la tecla `.` queda deshabilitada.
- **Granel** (kg, L, m, m³): tocar la fila la selecciona y el panel muestra los modos **Peso**, **Monto $** y **Pieza** (este último solo si hay presentaciones). Recuerda el último modo usado en ese equipo (`localStorage` en `try/catch`; funciona igual sin él). Modo de partida: **Monto $** **(decisión del constructor)**.
- **Peso:** captura en g o ml con conmutador a kg o L, con las reglas actuales (`g` y `ml` solo de captura). Atajos: 100 g, 250 g, 500 g, 1 kg.
- **Monto $:** atajos de $10, $20 y $50.
- **Pieza con presentaciones:** chips con las presentaciones activas (Caja 24, Bulto…); cantidad entera.
- **Pantalla del teclado:** valor grande y, debajo, la conversión: `= 0.139 kg · se cobra $25.00`, calculada con `pos-math.js`. Los problemas salen en esa línea, en rojo y con texto claro (monto cero, precio cero, «No alcanza la existencia (4.861 kg)»).
- **Agregar** inserta la línea con las reglas actuales (monto fijo, base y factor) y devuelve el foco al escaneo.
- El mismo teclado edita la cantidad de una línea del ticket y captura **Recibido** al cobrar en efectivo.

**Ticket:** líneas con nombre, `cantidad × precio`, etiqueta «por monto» cuando aplica e importe. Total grande, subtotal e IVA incluido a la vista, método de pago segmentado, Recibido, Cambio y **Cobrar $545.00**. Cuando Cobrar está deshabilitado, el motivo se escribe en una línea sobre el botón («Falta capturar cuánto recibes»). Los avisos de error y de éxito aparecen **dentro del ticket, junto al botón**. Las ventas guardadas sin conexión se resumen en la barra superior.

**Adaptación:** de 720 a 1099 px el ticket queda a la izquierda y a la derecha van, en pestañas, la lista y el teclado. Con menos de 720 px hay una sola zona y una barra inferior «Ver venta · $545.00» que abre el ticket como hoja; el teclado también se abre en hoja.

**Accesibilidad:** foco visible, contraste mínimo 4.5:1 en texto, teclas de al menos 56 px y el resto de controles de al menos 44 px, totales y avisos en `aria-live`, todo operable con teclado físico (Enter agrega, Esc cancela, 0 a 9 funcionan en el panel).

**Estados:** lista vacía, sin resultados, sin conexión, sincronizando, sin existencia, producto sin precio, venta vacía, cobro en curso. Todos se verifican antes de dar la fase por terminada.

## Lo que no cambia

`static/js/pos-math.js`, `pos-cart.js` y `pos-offline.js` (solo se les agrega el envío optimista donde corresponda, sin tocar las reglas de cálculo), `apps/sales/pricing.py`, `apps/sales/cart.py`, los endpoints `/sales/api/...` y el formato de la venta sin conexión. Los identificadores de elementos de los que dependen las pruebas se conservan o las pruebas se actualizan junto con el cambio.

## Verificación

- Las 403 pruebas existentes siguen pasando (se actualizan las de `apps/sales/test_pos_page.py` cuando cambie el marcado).
- Pruebas nuevas con `node` (como las de la caja): lógica de la barra de progreso (arranque, tramos, cierre, no arranca en enlaces excluidos), esqueleto (retraso de 120 ms, restauración con `pageshow` y por temporizador), `pn.optimistic` (aplica, confirma, revierte, no duplica en reintento) y teclado de la caja (dígitos, punto, borrar, atajos, rechazo de decimales en piezas, mensajes).
- Pruebas de Django: el armazón no contiene la animación de bienvenida, el riel respeta los roles, no quedan clases `blue`/`indigo` en plantillas ni en los `forms.py`.
- Recorrido en navegador con base desechable en 1280×800, 1024×768 y 768×1024: los pasos de aceptación de la etapa 1 en la caja nueva ($25 de jamón son 0.139 kg; 2 cajas de 24 descuentan 48; 250 g son 0.250 kg; 0.5 pieza se rechaza; la misma venta sin conexión da el mismo total; cancelar devuelve existencias), más: navegar con conexión lenta (se ve barra y esqueleto), volver con «atrás», cancelar una navegación, y fallo del servidor en un cambio optimista.
- Detector de diseño de Impeccable sobre lo cambiado y revisión de contraste. Con `prefers-reduced-motion` no hay trazado, brillo ni movimiento fluido.

## Éxito

Cero segundos de espera por animación para el cajero. Cobrar una pieza lleva los mismos toques o menos que hoy; «$25 de jamón» son: tocar el producto, teclear `2` y `5`, Agregar. Cada clic en el sistema da una respuesta visible en menos de 100 ms (barra, esqueleto o cambio de estado). Ningún aviso fuera de la vista de quien lo provocó. Todas las pantallas comparten un solo color de marca.

## Queda a criterio del constructor

Nombres de clases y archivos (por ejemplo `static/js/pn-ui.js`, `static/js/pos-keypad.js`), el sprite de íconos, los esqueletos de detalle de cada tipo de pantalla, la escala exacta de grises, el orden de las tareas y cómo partir `pos.html` (hoy tiene 1597 líneas con dos bloques de script en la plantilla).
