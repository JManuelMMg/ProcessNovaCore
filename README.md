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

### 1. Antes de empezar

1. **Redis.** Cambia la contraseña en Upstash y pon la nueva `REDIS_URL` en el panel de Render (Environment). `render.yaml` ya no la lleva (`sync: false`): solo existe en el panel.
2. **Respaldo.** En Neon crea una rama de producción que sirva de respaldo y no la uses para nada más. Repite el respaldo justo antes de desplegar (sección 4): al restaurarlo se pierde lo vendido después de hacerlo.
3. **Horario.** Elige una hora de poca venta para desplegar.

### 2. Ensayo en una copia

Nunca ensayes sobre producción. Usa una rama nueva de Neon (por ejemplo `ensayo-etapa-1`), distinta del respaldo.

1. En Neon copia la cadena de conexión de esa rama.
2. Abre PowerShell en la carpeta del proyecto y guarda la cadena solo para esa ventana. Al cerrarla se borra. No la escribas en ningún archivo ni la compartas en un chat.

   ```powershell
   $env:DATABASE_URL = Read-Host "Pega la cadena de conexion de la COPIA"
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

   Para abrirlo en Excel usa Datos, Desde un archivo de texto o CSV, y elige UTF-8. También sirve Google Sheets. Es información de tu negocio: no lo subas al repositorio.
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
| E | Solo debe traer productos dados de alta después de que la versión nueva quedó en línea. Si aparece uno creado antes, su precio todavía no lleva impuesto: corrígelo a mano. |

Si algo no coincide, no despliegues hasta entender por qué.

### 4. Desplegar

1. **Avisa a las tiendas.** Cada caja debe sincronizar sus ventas pendientes sin conexión antes de la hora acordada, y todas deben dejar de vender durante el despliegue.
2. Haz el respaldo de Neon (paso 2 de «Antes de empezar»).
3. Lanza el despliegue en Render. `build.sh` instala, compila el CSS, ejecuta `collectstatic --clear` y después `migrate`.
4. **Ventana sin ventas.** Mientras la versión nueva se construye, la vieja sigue atendiendo, pero ya sobre la base migrada. Esa versión no puede guardar líneas de venta ni de pedido, porque la columna nueva no tiene valor por defecto en la base. Tampoco des de alta productos. La ventana dura lo que tarda el build: mantenla corta.

### 5. Después del despliegue

1. Recarga cada caja (Ctrl+F5). Una pestaña que estaba abierta conserva el script viejo hasta que se recarga.
2. Revisa `precios.csv`. Si pasó tiempo desde el ensayo, genera uno nuevo: abre otra ventana de PowerShell, guarda ahí la cadena de producción como en el paso 2 del ensayo y corre el mismo comando con otro nombre de archivo para no pisar el anterior. El comando solo lee.
3. Corre la consulta E.
4. Confirma una venta de principio a fin: el total cobrado debe ser el precio mostrado.

### Lo que nunca se hace

- `migrate --fake` hacia atrás de `inventory 0009`: la conversión de precios correría otra vez y sumaría el impuesto por segunda vez a los productos creados desde entonces.
- `collectstatic` en tu equipo: git guarda una copia de `staticfiles/` y la ejecutaría sobre ella. Lo hace el despliegue.

### Si hay que regresar

La conversión de precios no se puede deshacer, por diseño. Revertir las migraciones de esquema redondea a enteros las cantidades con decimales. Por eso el plan de regreso es restaurar el respaldo de Neon hecho antes del despliegue y desplegar de nuevo la versión anterior del código. Se pierde lo vendido después del respaldo.

### Límites conocidos de esta versión

- El timbrado de CFDI sigue simulado. Su XML no pasaría un PAC real (por ejemplo, el descuento diferido y los impuestos a nivel de concepto).
- Una venta sin conexión que falla al sincronizar (por falta de existencias o porque se desactivó un producto) queda en espera. No hay una pantalla para descartarla ni corregirla.
- Una venta sin conexión de otra sucursal espera hasta que esa sucursal sea la activa.
- La existencia inicial del formulario de producto se captura en la unidad base. Las presentaciones se eligen en la pantalla de entrada de existencias.
- El caché del tablero no distingue el rol del usuario: un usuario de sucursal podría ver los ingresos de toda la empresa hasta por 5 minutos.

## Contribuciones

Antes de contribuir, lee las políticas de seguridad y la guía de estilo.

## Licencia

Copyright © 2026 ProcessNova
