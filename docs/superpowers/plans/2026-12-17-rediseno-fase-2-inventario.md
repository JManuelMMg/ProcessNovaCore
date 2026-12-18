# Rediseño fase 2: inventario

**Meta:** las 9 plantillas de inventario usan el sistema visual de la fase 1, se leen bien en teléfono y tableta, y sus esperas y errores se ven.

**Spec:** `docs/superpowers/specs/2026-12-17-rediseno-caja-design.md` (Alcance y fases, Sistema visual, Esperas y respuesta, Accesibilidad).

**Arquitectura:** solo plantillas, clases compartidas en `assets/tailwind.input.css`, íconos del sprite y etiquetas de formularios. La única lógica de servidor que cambia es la consulta del detalle de producto. Pruebas en `apps/inventory/test_pages.py` (Django y node).

## Restricciones

- No cambian cálculos, unidades, permisos, rutas ni endpoints. Los `id` y `name` que usan los scripts se conservan.
- Movimientos de inventario nunca son optimistas: botón en «Procesando…» hasta que el servidor confirme.
- Controles de al menos 44 px; contraste 4.5:1; sin clases `blue`/`indigo`; el color no es el único indicador.
- Sin desplazamiento horizontal de la página a 375 px.
- `npm run build:css` y se sube `static/css/tailwind.css`.
- Pruebas: `manage.py test apps --settings=config.settings_test`.

## Decisiones del constructor

- **Eliminar con «Deshacer»:** inventario no tiene hoy ninguna acción de borrado, así que no se activa en esta fase. No se agregan borrados.
- **Movimientos del detalle:** quien no es administrador central los ve solo de su sucursal, como las existencias de esa pantalla y la lista de movimientos.
- **Plantilla `low_stock.html`:** no existe (la ruta `/inventory/low-stock/` falla). Es una de las plantillas faltantes de la fase 4.
- **Buscador en las listas:** no está en el diseño; no se agrega.

## Tarea 1: piezas compartidas y etiquetas en español

**Archivos:** `assets/tailwind.input.css`, `templates/partials/icons.html`, crear `templates/inventory/_tabs.html`, `apps/inventory/forms.py`.

**Produce:** clases `.page-head .page-title .page-sub .back-link .tabs .tab .tabla .label .empty .pill-ok .pill-warn .pill-err`; íconos `i-plus i-camera i-left`; `INPUT = 'field'`.

- `.tabla`: tabla en escritorio; por debajo de 720 px cada fila es una tarjeta y cada celda con `data-th` muestra su encabezado.
- `_tabs.html`: Productos, Existencias, Movimientos y Categorías (esta solo con `can.inventory_create`), con `aria-current="page"` y `data-skeleton="tabla"`.
- Pruebas: `test_product_form_errors_name_the_field_in_spanish` (un código repetido dice «Código de barras:», no «Barcode:»); `test_category_form_labels_are_in_spanish` (Nombre, Descripción, Categoría padre).

## Tarea 2: listas

**Archivos:** `product_list.html`, `stock_list.html`, `movement_list.html`, `category_list.html`.

- Encabezado, pestañas, `.tabla` en una `.card`, estado vacío con su acción.
- Productos: nombre con SKU, código y categoría debajo; «Inactivo» en pastilla. Existencias: pastilla «Bajo» cuando `quantity <= min_quantity`. Movimientos: tipo en pastilla y sucursal.
- Pruebas: `test_each_list_marks_its_tab`, `test_employee_without_create_sees_no_category_tab_or_buttons` (si ningún rol carece del permiso, con un rol sin él), `test_low_stock_row_says_so_in_words`, `test_inactive_product_is_marked`.

## Tarea 3: detalle de producto

**Archivos:** `apps/inventory/views.py` (`product_detail`), `product_detail.html`.

- Datos, existencias por sucursal, **presentaciones** (nombre, cuánto contiene, código, precio de `unit_price_for(product, p, 'retail')`, «Precio propio» o «Calculado», «Inactiva») y movimientos con la sucursal.
- Pruebas: `test_detail_never_shows_none_and_names_the_branch`, `test_detail_movements_of_other_branches_are_hidden_from_branch_staff`, `test_detail_lists_presentations_with_their_price`.

## Tarea 4: formularios de producto y categoría

**Archivos:** `product_form.html`, `_presentation_row.html`, `category_form.html`; crear `tests/js/inline_page.js`; `tests/js/pos_harness.js` exporta `createDocument`.

- Secciones en tarjetas (datos, precio, presentaciones, categoría, existencia inicial), ícono de cámara en lugar de emoji, barra de acciones con Cancelar.
- La ventana de categoría: Enter crea, Escape cierra, botón en «Procesando…», y todo fallo se escribe dentro de la ventana (sin `alert`).
- Prueba: `test_category_window_shows_a_server_failure` (node).

## Tarea 5: entrada de existencias

**Archivos:** `stock_intake.html`.

- Pestañas de modo con `aria-selected` en las dos; campos `.field`; atajos `+1 +5 +10`; recientes debajo en teléfono; confirmación con `role="dialog"` que Escape cierra.
- «Confirmar y reabastecer» queda deshabilitado con «Procesando…» mientras responde el servidor. Los errores no se borran solos; una respuesta que no es JSON dice «No se pudo guardar la entrada. Revisa la conexión e intenta de nuevo.».
- Pruebas (node): `test_intake_button_waits_for_the_server`, `test_intake_error_stays_and_is_in_spanish`, `test_intake_marks_the_selected_mode`.

## Cierre

Suite completa, `node tests/js/*.test.js`, `makemigrations --check`, recorrido en navegador con la base desechable a 1280×800, 768×1024 y 375×812 (sin desplazamiento horizontal ni controles menores de 44 px, una entrada real y sus existencias) y revisión propia del diff. Sin fusionar a `main` ni subir.
