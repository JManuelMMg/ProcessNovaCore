# Cobro de planes con pey.mx Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** El administrador central paga un mes de su plan con un link de pey y el sistema registra el pago al recibir el webhook.

**Architecture:** App nueva `apps/billing`. Un solo servicio (`confirm_payment`) decide si un pago quedó hecho, consultando a pey; lo usan el webhook y el botón «Comprobar pago».

**Tech Stack:** Django 5, `urllib` para llamar a pey, `standardwebhooks` para la firma.

**Spec:** `docs/superpowers/specs/2026-12-26-cobro-planes-pey-design.md`

## Global Constraints

- Planes: `basico` «Básico» $949, `profesional` «Profesional» $1,499. MXN, IVA incluido. Empresarial: solo contacto (contactoisfaj@gmail.com).
- Sin cargos recurrentes. Sin bloqueo ni suspensión por falta de pago.
- API de pey: `https://api.pey.mx`, `Authorization: Bearer <PEY_API_KEY>`. `isMultiplePayments` siempre `false`.
- `PEY_API_KEY` y `PEY_WEBHOOK_SECRET` solo en variables de entorno; nunca en git, HTML ni logs.
- El webhook responde en menos de 15 s; cada llamada a pey usa `timeout=5`.
- Solo dependencia nueva: `standardwebhooks`.
- Textos al usuario en español, con el aspecto del panel actual (`base.html`).
- Las pruebas nunca tocan la base ni pey reales. Comando (Git Bash, desde la raíz del worktree):
  `DEBUG=True DATABASE_URL= POSTGRES_HOST= PGHOST= REDIS_URL= PEY_API_KEY= .venv/Scripts/python.exe manage.py test <etiqueta>`
  (`load_dotenv` encuentra el `.env` de la carpeta principal; las variables vacías impiden que apunte a la base externa.)

## Review Focus

- Dos pagos distintos del mismo negocio confirmados seguidos: los periodos se encadenan, no se enciman (Task 3).
- Pago a fin de mes (31 de enero): vence el último día de febrero, sin error (Task 1).
- Doble clic en «Pagar un mes»: un solo pago pendiente y un solo link (Task 5).
- pey falla al crear el link: no queda un pendiente sin link que se reutilice (Task 5).
- pey devuelve el monto como `949` o `949.0` contra `949.00` guardado: cuenta como igual (Task 3).

---

### Task 1: App, modelo y periodos

**Files:**
- Create: `apps/billing/{__init__,apps,models,admin,plans}.py`, `apps/billing/migrations/0001_initial.py` (con `makemigrations billing`), `apps/billing/test_models.py`
- Modify: `config/settings.py` (INSTALLED_APPS y ajustes), `core/admin_panel.py` (MENU, grupo «Dinero»: `('Pagos de planes', 'billing_planpayment', 'payments')`), `requirements.txt` (`standardwebhooks>=1.0`)

**Interfaces — Produces:**
- `plans.PLANS: dict[str, tuple[str, Decimal]]` con `basico` y `profesional`.
- `PlanPayment(TenantAwareModel)`: `plan` (CharField, 20), `amount` (Decimal 10,2), `status` (`pending`|`paid`|`review`, por defecto `pending`), `link_id` (CharField 40, unique, null, blank), `link_url` (URLField 500, blank), `period_start`, `period_end` (DateField null, blank), `created_by` (FK User, SET_NULL, null), `created_at`, `paid_at` (null). Orden `-created_at`. Registrado en `auditlog`.
- `models.add_month(day: date) -> date`; `models.paid_until(organization) -> date | None` (mayor `period_end` de los `paid`).
- Ajustes: `PEY_API_KEY`, `PEY_WEBHOOK_SECRET` (de entorno, `''` por defecto), `PUBLIC_BASE_URL` (entorno `PUBLIC_BASE_URL`; si falta, `https://<RENDER_EXTERNAL_HOSTNAME>`; si tampoco, `''`). pey exige URLs HTTPS de regreso.

- [ ] **Step 1: Pruebas que fallan** en `test_models.py` (base `apps.users.testing.TenantTestCase`):
  - `test_add_month`: `add_month(date(2027,1,31)) == date(2027,2,28)`, `add_month(date(2026,12,15)) == date(2027,1,15)`.
  - `test_paid_until_ignores_unpaid_and_other_business`: sin pagos es `None`; un `pending`, un `review` y un `paid` de otro negocio no cuentan.
  - `test_support_console_cannot_add_or_change`: `has_add_permission` y `has_change_permission` del admin son `False`.
- [ ] **Step 2:** `.venv/Scripts/python.exe -m pip install "standardwebhooks>=1.0"`; correr `apps.billing` y ver que falla.
- [ ] **Step 3: Implementar.** `add_month` con `calendar.monthrange`, sin dependencias. Admin de solo lectura con `unfold.admin.ModelAdmin`.
- [ ] **Step 4:** `apps.billing` y `apps.users.test_admin_panel` pasan.
- [ ] **Step 5:** Commit `feat(billing): modelo de pagos de planes`.

### Task 2: Cliente de pey

**Files:** Create: `apps/billing/pey.py`, `apps/billing/test_pey.py`

**Interfaces — Produces:**
- `class PeyError(Exception)`
- `create_link(amount: Decimal, success_url: str, back_url: str, reference: str) -> tuple[str, str]` → `(id, url)`; `POST /payment-link/create`.
- `get_link(link_id: str) -> dict`; `GET /payment-link/{id}`.

- [ ] **Step 1: Pruebas que fallan** (parchando `apps.billing.pey.urlopen`):
  - `test_create_link_sends_amount_and_key`: URL exacta, método POST, `Authorization: Bearer k`, cuerpo `{"amount": 949.0, "successUrl": …, "backUrl": …, "clientReferenceId": "7", "isMultiplePayments": false}`; devuelve `(id, url)`.
  - `test_errors_become_pey_error`: `HTTPError`, `URLError`, `TimeoutError`, respuesta no JSON y respuesta sin `id`/`url` lanzan `PeyError`; el mensaje no contiene la clave.
  - `test_link_url_must_be_https`: una `url` que no empiece con `https://` lanza `PeyError`.
- [ ] **Step 2:** Correr `apps.billing.test_pey`; falla.
- [ ] **Step 3: Implementar** con `urllib.request`, `timeout=5`.
- [ ] **Step 4:** Pasa.
- [ ] **Step 5:** Commit `feat(billing): cliente de la API de pey`.

### Task 3: Confirmar un pago

**Files:** Create: `apps/billing/services.py`, `apps/billing/test_services.py`

**Interfaces:**
- Consumes: `PlanPayment`, `add_month`, `paid_until`, `pey.get_link`, `pey.PeyError`.
- Produces: `confirm_payment(payment: PlanPayment) -> str`: devuelve `'paid'`, `'review'` o `'pending'`; deja pasar `PeyError`.

- [ ] **Step 1: Pruebas que fallan** (parchando `apps.billing.pey.get_link`, con `timezone.localdate` fijo):
  - `test_paid_link_adds_one_month`: `{'status': 'PAID', 'amount': 949.0}` → `'paid'`, `period_start` hoy, `period_end == add_month(hoy)`, `paid_at` puesto.
  - `test_second_payment_starts_where_first_ends`.
  - `test_expired_period_starts_today`.
  - `test_repeated_confirmation_changes_nothing`.
  - `test_wrong_amount_goes_to_review`: `amount: 1` → `'review'`, sin periodo.
  - `test_not_paid_yet_stays_pending`: `PENDING`, `PROCESSING`, `PARTIAL`.
  - `test_integer_amount_matches`: `949` es igual a `Decimal('949.00')`.
- [ ] **Step 2:** Falla.
- [ ] **Step 3: Implementar.** Llamar a pey **antes** de abrir la transacción. Después, en `transaction.atomic`: bloquear la fila de la organización (`select_for_update(no_key=True)`), luego releer el pago; si ya no está `pending`, devolver su estado. Comparar con `Decimal(str(amount))`.
- [ ] **Step 4:** Pasa.
- [ ] **Step 5:** Commit `feat(billing): confirmar pagos contra pey`.

### Task 4: Webhook

**Files:** Create: `apps/billing/webhook.py`, `apps/billing/test_webhook.py`. Modify: `config/urls.py` (`path('api/webhooks/pey', pey_webhook, name='pey_webhook')`)

**Interfaces:**
- Consumes: `confirm_payment`, `PeyError`, `settings.PEY_WEBHOOK_SECRET`.
- Produces: `pey_webhook(request) -> HttpResponse`, `csrf_exempt` y `require_POST`.

- [ ] **Step 1: Pruebas que fallan** (`override_settings(PEY_WEBHOOK_SECRET='whsec_' + base64 de 32 bytes)`, firmando con `standardwebhooks.Webhook.sign`, cliente con `enforce_csrf_checks=True` y sin sesión):
  - `test_valid_paid_event_marks_payment` → 200, `paid`.
  - `test_bad_signature_is_400`, `test_missing_secret_is_400`, `test_old_timestamp_is_400`: el pago sigue `pending` y no se llama a pey.
  - `test_repeated_event_adds_only_one_month` → 200 las dos veces.
  - `test_other_type_or_status_is_ignored` → 200.
  - `test_unknown_link_is_200`.
  - `test_pey_down_is_500`.
  - `test_pey_says_not_paid_is_500`: firma válida y evento `PAID`, pero `confirm_payment` devuelve `pending`; así pey reintenta.
  - `test_signed_body_that_is_not_an_object_is_200`.
  - `test_get_is_405`.
- [ ] **Step 2:** Falla.
- [ ] **Step 3: Implementar.** Verificar sobre `request.body` sin procesar; buscar por `link_id == paymentLinkId`; registrar en `logging.getLogger(__name__)` sin secretos ni cuerpo completo.
- [ ] **Step 4:** Pasa.
- [ ] **Step 5:** Commit `feat(billing): webhook de pey`.

### Task 5: Pantalla «Mi plan»

**Files:** Create: `apps/billing/{views,urls}.py`, `templates/billing/plan.html`, `apps/billing/test_views.py`. Modify: `config/urls.py` (`path('plan/', include('apps.billing.urls', namespace='billing'))`), `templates/partials/rail_links.html` (enlace «Mi plan» dentro de `can.users_manage` en Configuración, icono `#i-receipt`)

**Interfaces:**
- Consumes: `PLANS`, `PlanPayment`, `paid_until`, `pey.create_link`, `confirm_payment`.
- Produces: rutas `billing:plan` (GET `/plan/`), `billing:pay` (POST `/plan/pagar/`, campo `plan`), `billing:check` (POST `/plan/<int:pk>/comprobar/`). Las tres con `login_required`, `tenant_required`, `permission_required('users_manage')`. `views.start_payment(organization, user, plan: str, amount: Decimal) -> PlanPayment` (la usa la Task 6).

- [ ] **Step 1: Pruebas que fallan** (`override_settings(PEY_API_KEY='k', PUBLIC_BASE_URL='https://x.test')`):
  - `test_only_central_admin_sees_the_screen`: `employee` y `branch_manager` → 302.
  - `test_shows_prices_with_iva_and_contact`: «$949», «$1,499», «IVA incluido», contactoisfaj@gmail.com.
  - `test_pay_creates_link_and_shows_plain_anchor`: tras el POST (redirige a `/plan/?pago=<id>`), hay `<a href="<link_url>"` con «Ir a pagar»; `successUrl` es `https://x.test/plan/?pago=<id>`, `backUrl` es `https://x.test/plan/`.
  - `test_double_submit_reuses_the_pending_link`: dos POST → un pago, una llamada a `create_link`.
  - `test_pey_failure_leaves_nothing_pending`: cero pagos y mensaje «No se pudo crear el link de pago. Intenta de nuevo.».
  - `test_unknown_plan_is_rejected`: `empresarial` → sin pago.
  - `test_returning_does_not_activate`: GET `/plan/?pago=<id>` muestra «Esperando confirmación» y sigue `pending`; `?pago=abc` da 200.
  - `test_check_confirms_and_other_business_is_404`.
  - `test_without_api_key_no_pay_button`: sin «Pagar un mes», y el POST no crea nada.
- [ ] **Step 2:** Falla.
- [ ] **Step 3: Implementar.** `start_payment` en `transaction.atomic` con la organización bloqueada: reutiliza el `pending` con `link_url` del mismo plan y monto; si no, crea la fila, pide el link con `reference=str(pk)` y guarda; un `PeyError` revierte todo. La pantalla muestra «Pagado hasta» o «Sin periodo pagado», el historial y «Comprobar pago» en los pendientes. No tocar la CSP.
- [ ] **Step 4:** `apps.billing`, `apps.users.test_shell` y `apps.users.test_pn_ui` pasan.
- [ ] **Step 5:** Revisar `/plan/` en el navegador (escritorio y 375 px) contra una base SQLite temporal.
- [ ] **Step 6:** Commit `feat(billing): pantalla Mi plan`.

### Task 6: Cobro de prueba y guía de publicación

**Files:** Create: `apps/billing/management/{__init__.py,commands/__init__.py,commands/cobro_de_prueba.py}`, `apps/billing/test_command.py`. Modify: `README.md` (sección «Cobro de planes con pey»)

**Interfaces:**
- Consumes: `views.start_payment`.
- Produces: `manage.py cobro_de_prueba <organization_id> --monto 0.01`; crea un pago con `plan='prueba'` e imprime el link.

- [ ] **Step 1: Pruebas que fallan:** `test_prints_link`; `test_rejects_unknown_business_amount_and_missing_key`: negocio inexistente, monto `0` o mayor que `20`, o sin `PEY_API_KEY`/`PUBLIC_BASE_URL` → `CommandError`, sin pago.
- [ ] **Step 2:** Falla.
- [ ] **Step 3: Implementar.** La pantalla muestra `prueba` como «Cobro de prueba». El tope de 20 evita cobros grandes por error.
- [ ] **Step 4:** Pasa.
- [ ] **Step 5:** README: variables `PEY_API_KEY`, `PEY_WEBHOOK_SECRET`, `PUBLIC_BASE_URL`; respaldo de Neon antes de subir; confirmar `migrate` en el log de Render; registrar `https://<dominio>/api/webhooks/pey` en portal.pey.mx después de publicar; probar con un negocio propio (un cobro de prueba pagado cuenta como un mes).
- [ ] **Step 6:** Suite completa (`manage.py test` sin etiqueta) pasa. Commit `feat(billing): cobro de prueba y guía`.
