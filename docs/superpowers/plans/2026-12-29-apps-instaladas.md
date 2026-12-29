# ProcessNova instalado en PC y Android: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** La app instalada no pide entrar de nuevo, recibe las versiones nuevas sola y puede publicarse en Google Play.

**Architecture:** Se reutiliza la web instalable que ya existe. La app instalada avisa al servidor para alargar su sesión; cada página compara su versión con `/version.json`; Android envuelve la web (Trusted Web Activity) y la verifica con `assetlinks.json`.

**Tech Stack:** Django 5, JavaScript sin librerías, pruebas con `python manage.py test` y `node --test`, PWABuilder.

**Spec:** docs/superpowers/specs/2026-12-29-apps-instaladas-design.md

## Global Constraints

- Sesión en la app instalada: 30 días (2592000 s) sin uso. Resto: como hoy (1800 s, se cierra con el navegador).
- Aviso exacto: «Hay una versión nueva». Botón: «Actualizar».
- Nunca recargar a media venta.
- La llave de firma del APK no entra al repositorio.
- Commits con `Juan <jmedinagarcia983@gmail.com>`, sin líneas de coautoría ni de sesión.

## Review Focus

- Cuenta de soporte (staff o superusuario) abre la app: su sesión no se alarga (Tarea 1).
- Sin internet o con `/version.json` fallando: ni aviso ni recarga (Tarea 2).
- Venta vacía en pantalla pero con ventana abierta, texto escrito o cobro en curso: no recarga (Tarea 3).
- El navegador y la app del mismo equipo comparten sesión: el navegador de ese equipo también dura 30 días. Se informa, no se puede separar.
- Abrir la app de Android debe llegar ya con sesión (cookie `SameSite=Strict`): solo se comprueba en un teléfono (Tarea 4).

---

### Task 1: Sesión larga en la app instalada

**Files:**
- Create: `apps/users/app_session.py`, `static/js/pn-app.js`, `apps/users/test_app_session.py`, `tests/js/pn_app.test.js`
- Modify: `config/urls.py`, `templates/base.html`

**Interfaces:**
- Produces: `POST /app/session/` (vista `extend`, nombre `app_session`) → 204; `PNApp.init(window)`.

- [ ] **Step 1: Pruebas que fallan.** En `test_app_session.py`: `test_installed_app_keeps_the_session_30_days` (usuario de empresa: 204, `client.session.get_expiry_age() == 2592000`, `get_expire_at_browser_close()` es falso); `test_support_accounts_keep_the_short_session` (staff: 204 y la edad sigue en 1800); `test_needs_login_and_post` (anónimo redirige, GET da 405). En `pn_app.test.js`: con `display-mode: standalone` hace un POST a `/app/session/` con `X-CSRFToken` una sola vez por `sessionStorage`; en navegador normal no hace ninguno; si falla, no guarda la marca.
- [ ] **Step 2:** `python manage.py test apps.users.test_app_session` y `node --test tests/js/pn_app.test.js` → FAIL.
- [ ] **Step 3:** `extend(request)` con `@login_required @require_POST`: `request.session.set_expiry(2592000)` salvo `is_staff` o `is_superuser`. `pn-app.js` con la forma de `pn-install.js`; el token sale de la cookie `csrftoken`. Cargarlo en `base.html` solo con sesión.
- [ ] **Step 4:** Los dos comandos → PASS.
- [ ] **Step 5:** Commit «La app instalada mantiene la sesión 30 días».

### Task 2: Aviso de versión nueva

**Files:**
- Create: `static/js/pn-update.js`, `tests/js/pn_update.test.js`, `core/test_version.py`
- Modify: `config/settings.py`, `config/urls.py`, `core/views.py`, `templates/base.html`

**Interfaces:**
- Produces: `settings.APP_VERSION` (`RENDER_GIT_COMMIT`, o `'dev'`); `GET /version.json` → `{"version": "..."}` con `Cache-Control: no-store`, sin sesión; `<meta name="pn-version">`; `PNUpdate.init(window)` y el gancho `window.PNIsIdle(): boolean` que puede definir una página.

- [ ] **Step 1: Pruebas que fallan.** Django: `/version.json` responde la versión, `no-store`, y no renueva la sesión; `base.html` trae el meta. Node: misma versión → nada; distinta sin `PNIsIdle` → aviso con botón, sin recargar; distinta con `PNIsIdle()` verdadero → `location.reload()`; falso → aviso; petición que falla o sin conexión → nada.
- [ ] **Step 2:** `python manage.py test core.test_version` y `node --test tests/js/pn_update.test.js` → FAIL.
- [ ] **Step 3:** Consultar cada 5 minutos y al volver a la pestaña; con aviso puesto, revisar `PNIsIdle` cada 15 s. El meta se llena con un procesador de contexto `core.context_processors.app_version`. La consulta usa `credentials: 'omit'`.
- [ ] **Step 4:** Pruebas → PASS.
- [ ] **Step 5:** Commit «Aviso y actualización de versión sin cerrar sesión».

### Task 3: La caja solo se recarga sin venta en curso

**Files:**
- Modify: `templates/sales/pos.html`, `static/sw.js` (agregar `/static/js/pn-update.js` y `pn-app.js` a `OFFLINE_URLS`, subir a `processnova-pos-v11`)
- Test: `tests/js/pos_update.test.js` (usa `tests/js/pos_harness.js`)

**Interfaces:**
- Consumes: `window.PNIsIdle` de la Tarea 2.

- [ ] **Step 1: Pruebas que fallan.** `PNIsIdle()` es verdadero con la caja recién abierta; falso con venta local, venta del servidor, cambios pendientes, cobro en curso o sin respuesta, `<dialog open>` o ventana de línea abierta, texto en un campo, y menos de 30 s desde la última tecla o toque.
- [ ] **Step 2:** `node --test tests/js/pos_update.test.js` → FAIL.
- [ ] **Step 3:** Definir `window.PNIsIdle` en `pos.html` con `currentLines()`, `pendingChanges`, `checkoutBusy`, `checkoutUnanswered`, `lineWindow`.
- [ ] **Step 4:** `node --test tests/js/*.test.js` y `python manage.py test` → PASS.
- [ ] **Step 5:** Commit «La caja se actualiza sola cuando no hay venta».

### Task 4: Android para Google Play

**Files:**
- Create: `docs/android.md`, `core/test_assetlinks.py`
- Modify: `config/settings.py`, `config/urls.py`, `core/views.py`, `static/manifest.json`, `render.yaml`

**Interfaces:**
- Produces: `GET /.well-known/assetlinks.json` con `ANDROID_PACKAGE` (por omisión `com.axtarget.processnova`) y `ANDROID_CERT_SHA256` (lista separada por comas); 404 sin huellas.

- [ ] **Step 1: Pruebas que fallan.** Sin huellas → 404; con dos huellas → JSON con `relation: ["delegate_permission/common.handle_all_urls"]`, `namespace: "android_app"`, el paquete y ambas huellas; el manifiesto declara `"id": "/sales/pos/"`.
- [ ] **Step 2:** `python manage.py test core.test_assetlinks` → FAIL.
- [ ] **Step 3:** Vista, variables en `render.yaml` (`sync: false`) y `id` en el manifiesto. `docs/android.md`: generar el paquete en PWABuilder, guardar la llave fuera del repositorio, poner en Render las huellas de la llave propia y de Play, prueba cerrada, y comprobar en un teléfono que abre sin barra del navegador y con sesión. Advertir que el paquete y el dominio quedan fijos.
- [ ] **Step 4:** `python manage.py test` → PASS.
- [ ] **Step 5:** Commit «Enlace verificado para la app de Android».
