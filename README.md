# ProcessNovaCore

Sistema integral de gestión empresarial para pequeñas y medianas empresas que incluye:
- Punto de Venta (POS)
- Control de Inventario
- CRM
- Finanzas
- Recursos Humanos (HR)
- Logística
- Motor de Inteligencia Artificial

## Requisitos
- Python 3.10 o superior
- PostgreSQL (se recomienda Neon Postgres para serverless)
- Docker (opcional, para despliegue)
- Render (o similar, para despliegue en la nube)

## Instalación

1. Clona el repositorio:
   ```bash
   git clone https://github.com/JManuelMMg/ProcessNovaCore.git
   cd ProcessNovaCore
   ```
2. Crea y activa un entorno virtual local con el nombre `.venv`:
   ```bash
   python -m venv .venv
   # Windows (CMD)
   .\.venv\Scripts\activate
   # Windows PowerShell
   .\.venv\Scripts\Activate.ps1
   # Linux/macOS
   source .venv/bin/activate
   ```
3. Actualiza pip e instala las dependencias usando el intérprete de `.venv`:
   ```bash
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
4. Crea un archivo `.env` en la raíz y agrega las variables necesarias.
   Ejemplo mínimo:
   ```env
   DEBUG=True
   SECRET_KEY=tu_clave_secreta_aqui
   DATABASE_URL=postgres://usuario:password@localhost:5432/nombre_bd
   ALLOWED_HOSTS=localhost,127.0.0.1
   EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
   EMAIL_HOST=smtp.gmail.com
   EMAIL_PORT=587
   EMAIL_USE_TLS=True
   EMAIL_HOST_USER=tu_correo@example.com
   EMAIL_HOST_PASSWORD=tu_contraseña_de_correo
   DEFAULT_FROM_EMAIL="ProcessNova <noreply@tu-dominio.com>"
   SITE_URL=http://localhost:8000
   ```
   Opcionales para funciones adicionales:
   ```env
   REDIS_URL=redis://default:password@localhost:6379
   # El asistente usa NVIDIA si tiene su llave; si no, OpenRouter.
   NVIDIA_API_KEY=tu_api_key
   NVIDIA_MODEL=nvidia/nemotron-3.5-super-vl-120b-a12b
   OPENROUTER_API_KEY=tu_api_key
   OPENROUTER_MODEL=google/gemma-4-31b-it:free
   CSRF_TRUSTED_ORIGINS=https://localhost
   ```
5. Aplica las migraciones:
   ```bash
   python manage.py migrate
   ```
6. Crea un superusuario:
   ```bash
   python manage.py createsuperuser
   ```
7. Ejecuta el servidor local:
   ```bash
   python manage.py runserver
   ```
   o para exponerlo en todas las interfaces:
   ```bash
   python manage.py runserver 0.0.0.0:8000
   ```

## Estructura del Proyecto

- `apps/`: Contiene las aplicaciones del sistema
  - `ai_engine/`: Motor de IA para análisis y recomendaciones
  - `crm/`: Gestión de relaciones con clientes
  - `finance/`: Finanzas y facturación
  - `hr/`: Gestión de recursos humanos
  - `inventory/`: Control de inventario
  - `logistics/`: Logística y pedidos
  - `notifications/`: Notificaciones
  - `sales/`: Ventas y punto de venta
  - `users/`: Usuarios, sucursales y organización
- `core/`: Funcionalidades centrales, permisos, middleware
- `config/`: Configuración de Django
- `templates/`: Plantillas HTML

## Roles y Permisos

- `admin_central`: Administrador con acceso a todo
- `branch_manager`: Encargado de sucursal, puede gestionar inventario, empleados, finanzas básicas
- `employee`: Empleado básico, puede usar POS, ver inventario, ver clientes

## Variables de Entorno

Configura estas variables en tu entorno:
- `SECRET_KEY`: Clave secreta de Django
- `DEBUG`: Establece en False en producción
- `DATABASE_URL`: URL de conexión a PostgreSQL. Para Neon usa la cadena completa con `sslmode=require&channel_binding=require`.
- `ALLOWED_HOSTS`: Hosts permitidos

## Despliegue

El proyecto está listo para desplegar en Render, usa el archivo `render.yaml` provisto.

## Actualizar a la etapa 1 (unidades y precios con IVA incluido)

**Qué cambia para la tienda.** Las cantidades aceptan decimales y llevan unidad (kilos, litros, piezas). Cada producto puede tener presentaciones, por ejemplo una caja de 12. Los precios ahora **incluyen el impuesto**. Al actualizar, el precio de cada producto con impuesto se convierte una sola vez. Por el redondeo, el precio nuevo puede diferir hasta medio centavo por unidad de lo calculado. Un archivo CSV lista cada cambio. Las ventas y los pedidos anteriores conservan sus totales.

**Se borran los carritos abiertos.** Al actualizar se borran las ventas en borrador que no tienen pagos, reembolsos, ingresos ni facturas (migración `sales 0011`), porque se capturaron con precios sin impuesto. Los borradores que sí los tienen se conservan. Antes del despliegue, cada tienda debe cobrar o limpiar sus carritos abiertos.

**Hacer merge o push a `main`, o pulsar Manual Deploy en Render, es lanzar la etapa 1.** Render suele desplegar solo cada cambio que llega a `main`, y `render.yaml` no lo impide: trátalo como encendido, aunque no recuerdes cómo lo dejaste en el panel. No hagas merge ni push hasta terminar las secciones 1 a 3.

### 1. Antes de empezar

1. **Redis.** Hazlo en una hora de poca venta, como la del paso 3. Cambia la contraseña en Upstash y, justo después, pon la nueva `REDIS_URL` en el panel de Render (Environment). Mientras Render no tenga la nueva, la caché falla. Además, guardar la variable en Render lanza un redespliegue de lo que haya en `main` (todavía sin la etapa 1). `render.yaml` ya no la lleva (`sync: false`): solo existe en el panel.
2. **Respaldo.** En Neon crea una rama a partir de la de producción que sirva de respaldo y no la uses para nada más. Repite el respaldo justo antes de desplegar (sección 4): al restaurarlo se pierde lo vendido después de hacerlo.
3. **Horario.** Elige una hora de poca venta para desplegar.

### 2. Ensayo en una copia

Nunca ensayes sobre producción. Usa una rama nueva de Neon (por ejemplo `ensayo-etapa-1`), distinta del respaldo.

1. En Neon copia la cadena de conexión de esa rama.
2. Abre PowerShell en la carpeta del proyecto y guarda la cadena solo para esa ventana. Al cerrarla se borra. No la escribas en ningún archivo ni la compartas en un chat.

   ```powershell
   $env:DATABASE_URL = Read-Host "Pega la cadena de conexion de la COPIA"
   ```

   Con PowerShell 7.1 o posterior (`$PSVersionTable.PSVersion` muestra tu versión) usa mejor esta variante, que no deja ver lo que pegas:

   ```powershell
   $env:DATABASE_URL = Read-Host -MaskInput "Pega la cadena de conexion de la COPIA"
   ```

   El proyecto no reemplaza una variable que ya existe, así que esta cadena manda sobre la del archivo `.env`.
3. Comprueba que apunta a la copia. Debe salir la dirección de la rama de ensayo, distinta de la de producción. Si sale la de producción, cierra la ventana y empieza de nuevo.

   ```powershell
   .\.venv\Scripts\python.exe manage.py shell -v 0 -c "from django.conf import settings; print(settings.DATABASES['default']['HOST'])"
   ```

4. En el editor SQL de Neon (con la rama de ensayo elegida) corre las consultas A, B y C de la sección siguiente. Guarda los resultados.
5. Aplica las migraciones:

   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   ```

6. Genera el CSV con los precios que cambiaron. Se usa `cmd` para que el archivo conserve los acentos.

   ```powershell
   cmd /c "set PYTHONUTF8=1&& .\.venv\Scripts\python.exe manage.py export_price_changes > precios.csv"
   ```

   Para abrirlo en Excel usa Datos, Desde un archivo de texto o CSV, y elige UTF-8. También sirve Google Sheets. Es información de tu negocio: no lo subas al repositorio (`.gitignore` ya ignora los archivos `precios*.csv`) ni lo compartas.
7. Vuelve a correr A y B, y corre D. Compara con la tabla de la sección siguiente.
8. Opcional: prueba el sistema contra la copia con `.\.venv\Scripts\python.exe manage.py runserver`, entra a `http://127.0.0.1:8000` y haz una venta. Antes revisa que en tu `.env` la línea `REDIS_URL` siga comentada, y no uses funciones que manden correos.
9. Al terminar, cierra la ventana de PowerShell y borra la rama de ensayo en Neon.

### 3. Consultas SQL de comprobación

Córrelas en el editor SQL de Neon. Cada bloque se copia y se ejecuta completo.

**A. Totales** (antes y después de migrar)

```sql
SELECT
  (SELECT count(*) FROM sales_sale WHERE status = 'paid') AS ventas_pagadas,
  (SELECT COALESCE(sum(total), 0) FROM sales_sale WHERE status = 'paid') AS suma_ventas_pagadas,
  (SELECT COALESCE(sum(quantity), 0) FROM inventory_stock) AS suma_existencias,
  (SELECT COALESCE(sum(total), 0) FROM logistics_order) AS suma_pedidos,
  (SELECT count(*) FROM logistics_orderitem) AS lineas_de_pedido,
  (SELECT count(*) FROM sales_saleitem i JOIN sales_sale s ON s.id = i.sale_id
    WHERE s.status <> 'draft') AS lineas_de_venta_no_borrador,
  (SELECT count(*) FROM inventory_product) AS productos,
  (SELECT count(*) FROM inventory_product WHERE is_taxable AND tax_rate > 0) AS productos_con_impuesto;
```

**B. Borradores** (antes y después de migrar)

```sql
SELECT
  count(*) AS borradores,
  count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM sales_sales_payment WHERE sale_id = s.id)
    AND NOT EXISTS (SELECT 1 FROM sales_refund WHERE sale_id = s.id)
    AND NOT EXISTS (SELECT 1 FROM finance_income WHERE sale_id = s.id)
    AND NOT EXISTS (SELECT 1 FROM finance_invoice WHERE sale_id = s.id)) AS se_borraran
FROM sales_sale s
WHERE s.status = 'draft';
```

**C. Precios que se van a convertir** (solo antes de migrar)

```sql
SELECT count(*) AS precios_que_cambian
FROM inventory_product
WHERE is_taxable AND tax_rate > 0
  AND round(price * (100 + tax_rate) / 100, 2) <> price;
```

**D. Revisión de la conversión** (solo después de migrar, en la copia y antes de hacer ventas en ella)

```sql
SELECT
  (SELECT count(*) FROM inventory_pricechange) AS cambios_de_precio,
  (SELECT count(*) FROM inventory_pricechange c JOIN inventory_product p ON p.id = c.product_id
    WHERE p.price <> c.new_price) AS precios_que_no_coinciden,
  (SELECT count(*) FROM sales_saleitem WHERE price_includes_tax) AS lineas_de_venta_con_iva_incluido,
  (SELECT count(*) FROM logistics_orderitem WHERE price_includes_tax) AS lineas_de_pedido_con_iva_incluido;
```

**E. Productos con impuesto creados después de la migración y sin cambio de precio** (solo en producción, después de desplegar)

Para interpretarla necesitas la hora en que Render marcó el despliegue como **Live** (en el servicio, pestaña Events). Neon puede mostrar `created_at` en UTC: conviértela a tu hora antes de comparar. La consulta toma como punto de partida el primer cambio de precio, el de la migración. Si todavía no hay cambios de precio, no devuelve nada aunque existan productos nuevos.

```sql
SELECT p.id, p.sku, p.name, p.price, p.tax_rate, p.created_at
FROM inventory_product p
WHERE p.is_taxable AND p.tax_rate > 0
  AND NOT EXISTS (SELECT 1 FROM inventory_pricechange c WHERE c.product_id = p.id)
  AND p.created_at > (SELECT min(created_at) FROM inventory_pricechange)
ORDER BY p.created_at;
```

**Resultado esperado**

| Consulta | Qué debe pasar |
| --- | --- |
| A | Todas las columnas, iguales antes y después. Las existencias pueden verse como `120` y `120.000`: es el mismo número. |
| B | Después: `se_borraran` es 0 y `borradores` es igual al de antes menos el `se_borraran` de antes. Solo desaparecen los borradores sin pagos, reembolsos, ingresos ni facturas. Los demás se quedan. |
| C y D | `cambios_de_precio` (D) es igual a `precios_que_cambian` (C). Puede ser menor que `productos_con_impuesto` (A): un producto con precio 0 no cambia y no genera registro. |
| D | `precios_que_no_coinciden`, `lineas_de_venta_con_iva_incluido` y `lineas_de_pedido_con_iva_incluido` valen 0. Las líneas que ya existían quedan marcadas como "impuesto aparte". |
| E | Solo debe traer productos dados de alta después de la hora en que el despliegue quedó **Live**. Si aparece uno con `created_at` anterior, su precio todavía no lleva impuesto: corrígelo a mano. Si no trae nada, no hay nada que corregir; pero también pasa cuando la base no tiene cambios de precio. |

Si algo no coincide, no despliegues hasta entender por qué.

### 4. Desplegar

1. **Avisa a las tiendas.** Cada caja debe sincronizar sus ventas pendientes sin conexión antes de la hora acordada. Todas deben cobrar o limpiar sus carritos abiertos (se borran al actualizar) y **dejar de vender antes de que hagas el respaldo (paso 2)**, y seguir sin vender hasta que Render marque **Live**. Así nada vendido después del respaldo se pierde si hay que regresar.
2. Haz el respaldo de Neon (paso 2 de «Antes de empezar»).
3. Lanza el despliegue: haz el merge o el push a `main`, o pulsa Manual Deploy en Render (con la etapa 1 ya en `main`; si no, solo vuelve a desplegar la versión vieja). Eso es el lanzamiento. `build.sh` instala, compila el CSS, ejecuta `collectstatic --clear` y, como última línea, `migrate`.
4. **Ventana sin ventas.** Hasta que el build llega a `migrate`, la base sigue siendo la vieja y la versión vieja atiende con normalidad. La ventana empieza cuando el log del build llega a `migrate` (verás líneas `Applying ...`). Termina cuando Render marca el despliegue nuevo como **Live**. En ese lapso la versión vieja sigue atendiendo, pero ya sobre la base migrada, y no puede guardar:
   - líneas de venta: no se puede cobrar en la caja;
   - líneas de pedido;
   - líneas de factura: la versión vieja dejaría la factura sin conceptos y gastaría su folio;
   - productos nuevos: la columna `inventory_product.base_unit` es obligatoria.

   Es porque las columnas nuevas son obligatorias y la base no les da valor por defecto. **No reanudes las ventas, ni las facturas, ni el alta de productos antes de que Render marque Live.**
5. Vigila el log. Si algo falla, no abras las tiendas y ve a «Si hay que regresar».

### 5. Después del despliegue

1. Recarga cada caja (Ctrl+F5) **estando en línea**. Una pestaña que estaba abierta conserva el script viejo hasta que se recarga. Además, una caja que siguió sin conexión después del despliegue todavía guarda en el navegador (IndexedDB) el catálogo con los precios de antes, sin impuesto. Solo se actualiza al recargar con conexión. Si vende antes de eso, el total que muestra puede no ser el correcto (por ejemplo, sin el impuesto); al sincronizar, el servidor registra la venta con su propio precio y anota la diferencia en las notas de la venta.
2. Revisa `precios.csv`. Si pasó tiempo desde el ensayo, genera uno nuevo con los datos de producción. Los comandos solo leen.
   1. Abre otra ventana de PowerShell en la carpeta del proyecto y guarda ahí la cadena de producción como en el paso 2 del ensayo.
   2. Comprueba el HOST como en el paso 3 del ensayo. Ahora sí debe salir el de producción.
   3. Genera el archivo con otro nombre para no pisar el anterior:

      ```powershell
      cmd /c "set PYTHONUTF8=1&& .\.venv\Scripts\python.exe manage.py export_price_changes > precios-produccion.csv"
      ```

   4. **Cierra esa ventana de PowerShell**: todavía guarda la cadena de producción. Si abres otra ventana para correr cualquier otro comando del proyecto, comprueba antes el HOST (paso 3 del ensayo): sin la cadena guardada, el proyecto usa la base de tu `.env`, que puede ser la real.
3. Corre la consulta E con la hora **Live** a la vista.
4. Confirma una venta de principio a fin: el total cobrado debe ser el precio mostrado.

### Lo que nunca se hace

- Ningún `migrate --fake`. Hacia atrás (destino `inventory 0009` o anterior) desaplica la 0010 y otras migraciones que dependen de ella, sin deshacer los precios: el siguiente `migrate` correría la conversión otra vez y sumaría el impuesto por segunda vez a los productos creados desde entonces. Hacia adelante (marcar la 0010 como aplicada) se saltaría la conversión de precios.
- Merge o push a `main`, o Manual Deploy, antes de terminar las secciones 1 a 3: es lanzar.
- `collectstatic` en tu equipo: git guarda una copia de `staticfiles/` y la ejecutaría sobre ella. Lo hace el despliegue.

### Si hay que regresar

La conversión de precios no se puede deshacer, por diseño. Revertir las migraciones de esquema redondea a enteros las cantidades con decimales. Por eso no se revierten migraciones: se restaura el respaldo de Neon hecho antes del despliegue y se vuelve a poner la versión anterior del código. Se pierde lo vendido después del respaldo: pide a las tiendas sus tickets para recapturarlo. Los carritos abiertos que borró la migración solo vuelven con el respaldo.

**Si el build falla antes de `migrate`** (al instalar paquetes, compilar el CSS o en `collectstatic`), la base no se ha tocado y la versión vieja sigue atendiendo con normalidad: no hace falta restaurar nada. Corrige la causa y vuelve a desplegar.

**Si el build falla en `migrate`, o el despliegue nuevo no llega a Live.** Render no pone la versión nueva en línea y la vieja sigue atendiendo, pero sobre una base que pudo cambiar a medias. Mantén las tiendas sin vender y lee el log de Render para ver qué migración falló y por qué. Cada migración es su propia transacción: las que terminaron quedan aplicadas y la que falló se deshace completa. Después tienes dos salidas:

- Corregir la causa y volver a desplegar una vez. `migrate` continúa donde se quedó, y la conversión de precios se salta a los productos que ya tienen un cambio de precio, así que no suma el impuesto dos veces.
- Restaurar el respaldo: sigue los pasos 1 a 5 de «Si ya está Live y hay que regresar», empezando por revertir `main`; de lo contrario, cambiar `DATABASE_URL` redespliega la etapa 1 sobre la base restaurada.

**Si ya está Live y hay que regresar.** Sigue este orden. Importa: cambiar `DATABASE_URL` en Render lanza un redespliegue, y si el código nuevo sigue en `main` volvería a aplicar las migraciones sobre la base restaurada.

1. Mantén las tiendas sin vender.
2. Pon de nuevo la versión anterior del código: revierte la etapa 1 en `main` (por ejemplo, con el botón Revert del pull request en GitHub) y espera a que Render termine ese despliegue. Así cualquier redespliegue posterior ya usa el código anterior. Manual Deploy de un commit viejo también sirve, pero el siguiente despliegue automático volvería a la etapa 1.
3. Restaura la base. Hay dos casos:
   - **Restauras la rama de producción desde el respaldo** (función Restore de Neon). La dirección de conexión no cambia: `DATABASE_URL` queda igual.
   - **Usas la rama de respaldo como producción.** Tiene otra dirección: pon su cadena de conexión en `DATABASE_URL`, en el panel de Render.
4. Si cambiaste `DATABASE_URL`, espera a que Render termine el redespliegue y esté **Live**.
5. Recarga cada caja (Ctrl+F5) estando en línea: las pestañas abiertas y el catálogo guardado en el navegador siguen con la etapa 1. Haz una venta de prueba antes de abrir las tiendas.

### Límites conocidos de esta versión

- El timbrado de CFDI sigue simulado. Su XML no pasaría un PAC real (por ejemplo, el descuento diferido y los impuestos a nivel de concepto).
- Una venta sin conexión que falla al sincronizar (por falta de existencias o porque se desactivó un producto) queda en espera. No hay una pantalla para descartarla ni corregirla.
- Una venta sin conexión de otra sucursal espera hasta que esa sucursal sea la activa. Si otra pestaña cambia de sucursal justo al enviarla, el servidor la rechaza con un aviso y la venta sigue en espera.
- La existencia inicial del formulario de producto se captura en la unidad base. Las presentaciones se eligen en la pantalla de entrada de existencias.
- El caché del tablero no distingue el rol del usuario: un usuario de sucursal podría ver los ingresos de toda la empresa hasta por 5 minutos.

## Cobro de planes con pey

El administrador central paga un mes o un año en `/plan/` con un link de [pey.mx](https://docs.pey.mx). pey avisa a `/api/webhooks/pey` y el sistema extiende la suscripción. No hay cargos automáticos.

Los planes y precios viven en `apps/billing/plans.py`. La prueba dura 14 días; una cuenta vencida (7 días después de lo pagado) queda en solo lectura, pero puede pagar. El primer pago en línea toma precio de fundador mientras queden lugares. Con un periodo pagado corriendo solo se renueva el mismo plan: los cambios se hacen en la consola de soporte, en «Suscripciones», donde también se registran pagos por fuera de pey.

| Variable | Para qué |
|---|---|
| `PEY_API_KEY` | API key de pey (sección «Desarrollador») |
| `PEY_WEBHOOK_SECRET` | Secreto `whsec_…` del webhook. El botón de pago solo aparece con las tres variables |
| `PUBLIC_BASE_URL` | Dirección pública con https. En Render se toma sola si no se define |

Para publicarlo:

1. En portal.pey.mx: cuenta bancaria en «Finanzas» (CoDi tarda 5 días hábiles) y API key en «Desarrollador».
2. Respaldo de la base en Neon: hay migraciones nuevas. La última da a cada negocio sin pago vigente 30 días de prueba con el plan Sucursales.
3. Define las variables en Render, sube el código y confirma en el log que `migrate` terminó.
4. En pey, registra el webhook `https://<dominio>/api/webhooks/pey`, copia su secreto a `PEY_WEBHOOK_SECRET` y vuelve a desplegar.
5. pey no tiene ambiente de pruebas. Con un negocio tuyo: `python manage.py cobro_de_prueba <id> --monto 0.01`. Es dinero real y, al pagarse, cuenta como un mes.

Sin Shell en Render: en `/plan/`, el superusuario tiene el botón «Cobro de prueba de $1».

Si cambias la API key, pey ya no deja consultar los links pendientes creados con la anterior: bórralos en la consola de soporte.

Si un pago no aparece, «Comprobar pago» en `/plan/` lo consulta. Un pago «Por revisar» llegó con un monto distinto, o es de otro plan cuando ya había uno pagado: se resuelve a mano en «Suscripciones».

## Contribuciones

Antes de contribuir, lee las políticas de seguridad y la guía de estilo.

## Licencia

Copyright © 2026 ProcessNova
