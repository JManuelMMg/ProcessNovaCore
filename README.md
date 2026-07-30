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

## Contribuciones

Antes de contribuir, lee las políticas de seguridad y la guía de estilo.

## Licencia

Copyright © 2026 ProcessNova
