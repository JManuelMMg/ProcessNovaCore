# Lanzamiento a producción — entrega de diciembre de 2026

Este documento completa la sección **«Actualizar a la etapa 1»** del README, que sigue vigente (respaldo, ensayo en una copia de Neon, consultas A–E, ventana sin ventas y cómo regresar). Aquí está lo que esta entrega agrega y lo que ya se verificó.

**Merge o push a `main` (o Manual Deploy en Render) es lanzar.** No lo hagas hasta terminar las secciones 2 y 3.

## 0. Corrección (2026-12-20): producción corre con Docker y no ejecuta `migrate`

Esta guía y la sección «Actualizar a la etapa 1» del README suponían que el despliegue usa `build.sh`, que sí ejecuta `migrate`. **No es así.** El primer push de `main` (`0fe5d8b9`) dejó producción caída para todo usuario con sesión iniciada, con este error en `core/middleware.py`:

```
django.db.utils.ProgrammingError: column users_organization.business_types does not exist
```

Las rutas del error (`/app/...`, `/usr/local/lib/python3.12/...`) son las de la imagen del `Dockerfile`, y su `CMD` solo arranca gunicorn: no ejecuta `migrate` ni `collectstatic`. Código nuevo sobre una base sin migrar. Lo que sí está comprobado:

- Con el código de `0fe5d8b9` sobre una copia sin migrar sale el mismo error, en la misma línea.
- Con las 15 migraciones aplicadas, esas pantallas abren (200), **pero esa imagen no serviría los scripts nuevos**: la copia de `staticfiles/` que guarda git está vieja y la imagen no la regenera. Caja, Compras y Clientes quedarían sin sus scripts y sin logo (8 archivos con 404).
- Sin sesión iniciada (portada, login) no se toca esa consulta. Con sesión, cualquier pantalla falla. El alta de empresas nuevas también falla.

**Dónde corre de verdad** (Docker en Render u otro servicio) no se puede ver desde el repositorio: míralo en el panel del servicio. Mientras tanto, donde esta guía o el README digan «el build ejecuta `migrate`» o «verás las líneas `Applying ...` en el log del build», no aplica: **`migrate` es un paso manual**.

**Si producción está caída por migraciones sin aplicar.** La base sigue en el esquema viejo, así que no se perdió nada. Hay dos salidas:

1. **Regresar el despliegue (sin riesgo para los datos).** Vuelve a desplegar el commit anterior (`3f61a775`) con el rollback del servicio. El código viejo funciona con la base intacta. Después lanzas con calma, con respaldo y ensayo (secciones 4 y 5).
2. **Migrar ahora.** Respaldo de Neon primero (una rama nueva, README 1.2). Luego `python manage.py migrate --no-input` contra la base de producción, desde la consola del servicio si la tiene o desde tu equipo con la cadena en `Read-Host` (como en el ensayo del README, pasos 2 y 3). No hace falta redesplegar: al terminar, las pantallas vuelven. La «ventana sin ventas» del README, sección 4, vale hasta que termine.

**Orden correcto en adelante:** respaldo, `migrate`, y solo entonces desplegar el código. Si se despliega primero, todo usuario con sesión recibe error hasta que termina `migrate` (lo que pasó). Si se migra primero, la versión vieja sigue leyendo y solo falla al guardar (README, sección 4).

**Corregido en el `Dockerfile`:** al construir la imagen corre `collectstatic --clear`, y al arrancar corre `migrate` antes de gunicorn. Si `migrate` falla, el contenedor no arranca y el despliegue nuevo no queda en línea.

Probado en una copia limpia de la punta de la rama: el paso de `collectstatic` deja `staticfiles/` al día; `migrate` aplica las 15 migraciones sobre la base vieja; 18 pantallas dan 200 y los 13 archivos estáticos se sirven (antes, 8 daban 404).

**Lo que no se pudo probar:** construir la imagen con Docker (no hay Docker en esa máquina) ni correr las migraciones en PostgreSQL. Por eso, **antes del push, el respaldo de Neon**: si una migración falla en PostgreSQL, las anteriores quedan aplicadas.

### Estado al 2026-12-21: el push `dcc8ca9c` no llegó a estar en línea

Revisando solo páginas públicas de producción, comparando la huella de sus archivos con la de cada commit, **producción sigue sirviendo `0fe5d8b9`**: `tailwind.css`, `pos-offline.js`, `pos-cart.js` y `sw.js` coinciden con ese commit, la portada es la anterior y `portada-caja.webp` (solo existe en `dcc8ca9c`) da 404. El despliegue de `dcc8ca9c` falló o no se lanzó; el motivo solo está en el panel del servicio (Events y el log de ese despliegue). GitHub no recibe de Render el estado del commit, así que desde fuera no se ve.

**`DEBUG` está encendido en el servicio.** Una ruta inexistente muestra la página de depuración de Django, aunque `render.yaml` diga `False`: el servicio no toma ese archivo (el interruptor es la variable `DEBUG` del panel; el código solo lo enciende con el texto exacto `True`). Con `DEBUG` encendido, un error 500 muestra detalles de la configuración. **No lo apagues antes de que la imagen nueva esté en línea**: con `DEBUG` apagado WhiteNoise sirve solo `staticfiles/`, y la copia vieja que guarda git no trae los scripts de la caja. Con la imagen nueva sí: probado en una copia con `DEBUG=False`, https por el proxy y el host público, `http` redirige a `https`, el 404 ya no muestra depuración, el host no permitido da 400, 14 pantallas con sesión dan 200 y sus 12 archivos estáticos se sirven.

**Causa del despliegue fallido (log de Render):** al arrancar, `migrate` terminaba con `SystemCheckError` (`fields.E210 Cannot use ImageField because Pillow is not installed`, siete campos de imagen) y `Exited with status 1`; Render reiniciaba la instancia en bucle. `requirements.txt` no traía Pillow: solo estaba en el `.venv` local, por eso ninguna prueba lo detectó. Antes no fallaba porque gunicorn no corre las comprobaciones del sistema y `migrate` sí. El fallo ocurre antes de aplicar ninguna migración, así que la base no se tocó. Corregido con `Pillow>=10.0` en `requirements.txt`.

Probado en un entorno limpio creado **solo** con `requirements.txt` (lo que hace la imagen), con las versiones más nuevas de todo: sin Pillow reproduce el error exacto; con Pillow, `check` no reporta problemas, `migrate` aplica las 15 migraciones, las 741 pruebas pasan y el recorrido con `DEBUG` apagado y proxy https da 200 en las 14 pantallas con sus 12 archivos estáticos. Se revisaron también todos los `import` del código y las rutas por texto de `settings.py`: ningún otro paquete falta. **Regla: probar siempre en un entorno creado solo con `requirements.txt`, nunca en el `.venv` del proyecto.**

**Cómo saber qué versión sirve producción** (sin entrar): pedir `/static/css/tailwind.css`, `/static/js/pos-offline.js` y `/static/img/portada-caja.webp` y comparar su huella con la de `git show <commit>:static/...`.

## 1. Qué se lanza

Producción hoy está **antes de la etapa 1**. Esta entrega trae, de golpe:

- Etapa 1: unidades de medida, presentaciones, venta por peso o monto y precios con IVA incluido (conversión de precios una sola vez, sin vuelta atrás).
- Rediseño: menú nuevo, caja nueva y perfiles por giro.
- Gastos e ingresos (anotar, corregir, anular).
- Proveedores y compras (registrar, pagar, anular, «Por pedir» y pedidos por WhatsApp).
- Clientes: búsqueda, segmentos, «Sin venir» con WhatsApp, ficha con compras y buscador en la caja.
- Portada nueva y página de empresa.
- Cierre del correo: «Correo» solo lo ve el superusuario de la plataforma.

Son **15 migraciones nuevas**:

| App | Migraciones |
| --- | --- |
| crm | 0006 |
| users | 0010 |
| finance | 0006, 0007, 0008 |
| inventory | 0009, 0010, 0011, 0012 |
| sales | 0008, 0009, 0010, 0011 |
| logistics | 0007, 0008 |

Ninguna usa SQL a mano: todas pasan por el ORM. Cuatro mueven datos: `finance 0008` (sucursal de los ingresos viejos), `inventory 0010` (conversión de precios), `sales 0009` (copia de cantidades) y `sales 0011` (borra carritos abiertos sin pagos).

## 2. Qué ya se verificó

| Comprobación | Resultado |
| --- | --- |
| Suite completa (`manage.py test apps`) | 741 pruebas OK, sin migraciones pendientes |
| **Ensayo de actualización con datos viejos** (esquema de producción actual, con productos con IVA, ventas, borradores, ingresos, factura, pedido y una compra capturada a mano; luego las 15 migraciones) | Sin errores. Consulta A igual antes y después; B: de 3 borradores solo se borraron los 2 sin pagos; D: 2 cambios de precio = los 2 que debían cambiar, 0 que no coinciden |
| Pantallas con la **configuración de producción** (`DEBUG` apagado, almacenamiento con manifiesto, CSP) sobre esos datos actualizados | 35 pantallas en 200; ningún archivo estático falta |
| `collectstatic --clear` como lo hace `build.sh` | Termina bien (170 archivos, 822 procesados) |
| `check --deploy` | Solo avisos que se apagaron a propósito para probar por http |
| Recorrido en navegador (dueña, cajera y superusuario; 1280 y 375 px) | 44 pantallas sin error; venta con cliente ligada a su ficha; cajera sin montos ni eliminar; solo el superusuario ve Correo |
| Secretos en archivos rastreados | Ninguno. `render.yaml` ya no lleva la clave de Redis |

## 3. Lo que NO se pudo verificar (hazlo en el ensayo)

- **PostgreSQL / Neon.** Todo se probó en SQLite. El ensayo en la copia de Neon (README, sección 2) es el que cubre esto. Marca el tiempo que tarda `migrate`: sirve para planear la ventana.
- Tu volumen de datos real: los números del ensayo local son de juguete.
- El WhatsApp real (el navegador de prueba bloquea la ventana emergente) y cobrar sin conexión con cliente (las ventas sin conexión no llevan cliente).
- Versiones nuevas de paquetes: casi todo en `requirements.txt` es `>=`, así que Render instala lo más nuevo. `django-unfold` (tema del `/admin/`) se probó en 0.100.0 y hoy existe 0.110.1; `django-ninja` se probó en 1.6.2 y hoy existe 1.8.0. Revisa el log del último build exitoso en Render y fija esas versiones si quieres cero sorpresas.

## 4. Antes del día del lanzamiento

1. **Redis** (README, 1.1): rota la contraseña en Upstash y pon la nueva `REDIS_URL` en el panel de Render.
2. **Respaldo** de Neon (README, 1.2) y **ensayo en una copia** (README, 2 y 3). Con esta entrega, además de A, B, C y D, corre estas dos consultas en la copia:

   **F. Compras capturadas a mano** (antes de migrar)

   ```sql
   SELECT status, count(*) AS compras, COALESCE(sum(total), 0) AS total
   FROM inventory_purchaseorder
   GROUP BY status
   ORDER BY status;
   ```

   Las compras en `received` aparecen en la pantalla nueva de Compras como **«Por pagar»** y suman a «Debes» (se vio en el ensayo). Decide con el dueño qué hacer con cada una: «Ya la pagué» (crea su gasto de Mercancía) o «Anular».

   **G. Ingresos de ventas sin sucursal** (después de migrar)

   ```sql
   SELECT count(*) AS ingresos_de_venta_sin_sucursal
   FROM finance_income
   WHERE sale_id IS NOT NULL AND branch_id IS NULL;
   ```

   Debe dar 0, salvo ingresos de ventas que nunca tuvieron sucursal.
3. Revisa `precios.csv` del ensayo (README, 2.6) con el dueño.
4. **Cómo lanzar (recomendado): por Pull Request.** Así, regresar es el botón *Revert* de GitHub (README, «Si hay que regresar»). Con un avance rápido directo a `main` no existe ese botón.
   - `git push -u origin integracion-central` sube una rama. Render despliega `main`; confirma en el panel del servicio (Settings, Branch) que sea `main` y que no haya otra rama con despliegue automático.
   - En GitHub abre el Pull Request de `integracion-central` hacia `main` y revisa que traiga solo lo esperado (212 archivos, 15 migraciones).
   - **Mezclar ese Pull Request es el lanzamiento.** Como la imagen no migra sola, corre `migrate` antes de mezclarlo (sección 0).

## 5. El día

Sigue README, sección 4, con estas diferencias:

- Hasta que Render marque **Live**, además de lo que dice el README, **no registres empresas nuevas**: la versión vieja no sabe llenar `users_organization.business_types` (columna obligatoria) y fallaría.
- `migrate` no corre solo (sección 0): córrelo tú y comprueba que salgan 15 líneas `Applying ...`. Si una falla, las anteriores quedan aplicadas y esa se deshace completa.
- Cuando Render marque Live: Ctrl+F5 en cada caja **en línea** (README, 5.1).

## 6. Después: revisión de 10 minutos

1. Consultas A, B, D, E (README) y G (arriba). Genera `precios-produccion.csv` (README, 5.2).
2. **Caja:** una venta de principio a fin con un cliente elegido. El total cobrado debe ser el precio mostrado; la venta aparece en la ficha del cliente.
3. **Compras:** registra una compra pagada; en Finanzas aparece su gasto «De una compra» (sin Corregir ni Anular). Revisa las compras viejas de la consulta F.
4. **Finanzas:** anota un gasto y anúlalo con motivo.
5. **Clientes:** busca por nombre y por celular, abre una ficha, revisa «Sin venir».
6. **Permisos:** con un usuario cajero no se ven Compras, Finanzas, RRHH, Correo ni montos de clientes.
7. **Público:** `/` y `/empresa/` cargan con el logo y sin errores de consola; `/admin/` entra.
8. **Correo:** solo el superusuario lo ve.

## 7. Si hay que regresar

Igual que en el README: no se revierten migraciones. Se pone de vuelta el código anterior (con el *Revert* del Pull Request) **antes** de restaurar la base desde el respaldo de Neon, en ese orden, y se recargan las cajas. Se pierde lo vendido después del respaldo.

## 8. Pendientes que no bloquean el lanzamiento

- El entorno virtual `.venv` está dentro del repositorio desde 2026-07-15 (14 535 archivos, ya en `origin/main`). No lo causa esta entrega ni rompe el despliegue, pero infla el repositorio. Sácalo aparte, no el día del lanzamiento: `git rm -r --cached .venv` y agrega `.venv/` a `.gitignore`.
- Timbrado de CFDI simulado. Las facturas no llevan sucursal y su fecha se calcula en UTC. Dos personas facturando la misma venta a la vez pueden duplicarla.
- Compras: volver a escanear el mismo código no suma cantidad; anular una compra restaura el costo pero no el precio de venta que se cambió; el folio solo se genera bien hasta `C-99999`.
- Las ventas sin conexión no llevan cliente.
- El navegador integrado de las pruebas no registra el *service worker* («unknown error fetching the script»); `sw.js` no cambió respecto a `main` y se sirve bien.
