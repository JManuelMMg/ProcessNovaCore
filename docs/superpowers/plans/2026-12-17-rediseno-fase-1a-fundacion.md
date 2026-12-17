# Rediseño fase 1A (fundación) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dejar listo lo común del rediseño: colores y componentes nuevos en todo el sistema, armazón con riel de navegación, barra de progreso, esqueletos con brillo, logo dibujado, ayudante de UI optimista y pantalla de inicio de sesión. La caja B es el plan 1B y va después.

**Architecture:** Los colores viven en `@theme` de Tailwind v4 (`brand`, `gray` y colores de estado) y se aplican renombrando de forma mecánica `blue`/`indigo` a `brand`. `templates/base.html` se reescribe con un riel (`<nav id="rail">`) y parciales; toda la lógica de esperas vive en `static/js/pn-ui.js` como fábricas que reciben sus dependencias (probables con node sin navegador) más un `PN.init` que las conecta al DOM. El esqueleto es una capa que cubre `main` sin destruir la página, de modo que cancelar o volver con «atrás» solo la oculta. Este plan solo entrega el ayudante optimista (`PN.optimistic`); sus primeros usos llegan en la caja (plan 1B) y en las fases 2 a 4.

**Tech Stack:** Django 5.2 (plantillas), Tailwind v4 compilado con `npm run build:css`, JavaScript sin framework, pruebas Django + `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-17-rediseno-caja-design.md` (secciones «Sistema visual», «Armazón», «Esperas y respuesta»). La caja B del spec queda fuera de este plan.

## Global Constraints

- **Rama y carpeta:** trabajar en una rama nueva `rediseno-fase-1a` creada desde `etapa-1-unidades`, en una carpeta de trabajo aparte (skill `superpowers:using-git-worktrees`). Nunca en la carpeta del usuario `C:/Users/jmedi/Documents/proyectos/ProcessNovaCore` (tiene cambios sin guardar en `main`). Commits solo en esa rama; **no hacer merge, push ni deploy**.
- **Seguridad de datos:** el `.env` apunta a una base real. Todo `manage.py` lleva `--settings=config.settings_test` (o los ajustes de recorrido con SQLite desechable). Nunca imprimir valores del `.env`. Etiqueta de pruebas: `manage.py test apps`, nunca sin etiqueta.
- **Intérprete:** `PY="C:/Users/jmedi/Documents/proyectos/ProcessNovaCore/.venv/Scripts/python.exe"`. Node ya está instalado; en la carpeta nueva correr `npm ci` una vez.
- Textos en español. Tipografía del sistema `"Segoe UI", system-ui, -apple-system, sans-serif`, sin fuentes ni scripts de otros dominios (se quitan el CDN de Tailwind y Google Fonts).
- Colores (exactos): página `#EDF2F2`, superficie `#FFFFFF`, texto `#1D242C`, secundario `#5C6772`, líneas `#D7E0E1`, acción `#0A7D74`, turquesa vivo `#2EC4B6` (solo decorativo, nunca texto), selección suave `#D9F3EF`, riel `#1D242C` con texto `#8FA0AB` y activo `#2A343E`, éxito `#0B7A5A` sobre `#D9F3EA`, aviso `#6B4700` sobre `#FBECC9`, error `#A12622` sobre `#FDECEA`.
- Barra de progreso: 3 px; tramos 28 %, 64 %, 84 % a los 30, 500 y 1700 ms; cierre al 100 %, desvanece a los 250 ms y reinicia a los 600 ms. Esqueleto: aparece tras **120 ms**; temporizador de seguridad de **10 000 ms**; brillo de 1.4 s. Presentación del logo: ≈ 2.2 s, una vez por pestaña (`sessionStorage`, clave `pn-intro`), saltable con clic o tecla, **nunca** en rutas que empiezan con `/sales/pos` ni sin conexión. Con `prefers-reduced-motion` no hay trazado, brillo ni movimiento fluido.
- Controles de al menos 44 px de alto; foco visible; íconos SVG de trazo 1.75 en sprite único, 18 px; sin emojis, sin degradados de fondo.
- Los bloques de plantilla que existen hoy son solo `title` y `content`; se conservan.
- Cada vez que cambien clases en plantillas o `forms.py`, recompilar: `npm run build:css` y guardar `static/css/tailwind.css` en el mismo commit.

## Review Focus

Lo que el spec implica y es más probable que falle en uso real, con la tarea cuya prueba lo fija:

1. Clics que no deben activar barra ni esqueleto (Ctrl/Cmd/Mayús/Alt, botón no principal, `target="_blank"`, `download`, solo `#ancla`, `mailto:`, otro dominio) — Task 3, `shouldTrackLink`.
2. Esqueleto o barra pegados: navegación cancelada, que nunca termina, o volver con «atrás» desde la caché de páginas — Task 3 (`cancel` y seguridad de 10 s) y Task 8 (volver con «atrás» en navegador).
3. Cambio optimista que falla o se reintenta: se revierte una sola vez, el aviso llega, el reintento reutiliza el mismo identificador y no duplica — Task 3, `optimistic`.
4. Presentación del logo con `sessionStorage` bloqueado o lanzando error, sin conexión o en la caja — Task 3, `shouldPlayIntro`.
5. Roles: un empleado no ve Finanzas, Ventas, RRHH, Correo ni Equipo; un rol sin permiso de inicio no tiene el logo como enlace; ningún hueco vacío en el riel — Task 5.
6. CSS compilado desactualizado ahora que el CDN ya no lo tapa (clases sin estilo en producción) — Task 1, prueba guardia.

## Mapa de archivos

| Archivo | Responsabilidad |
|---|---|
| `assets/tailwind.input.css` | `@theme` (colores, tipografía), capa base, componentes, barra, esqueletos, logo, presentación |
| `static/css/tailwind.css` | Compilado (versionado) |
| `static/js/pn-ui.js` | Barra, esqueleto, optimista, `fetch`, presentación, panel «Más», `PN.init` |
| `tests/js/pn_ui.test.js` | Pruebas de `pn-ui.js` con `node --test` |
| `templates/base.html` | Armazón nuevo |
| `templates/partials/{icons,logo_mark,rail,messages,skeletons,intro}.html` | Piezas del armazón |
| `templates/registration/login.html` | Inicio de sesión con el logo dibujado |
| `static/sw.js`, `static/manifest.json` | Caché v3 sin CDN; color de marca |
| `apps/users/test_css.py`, `test_pn_ui.py`, `test_shell.py` | Pruebas Django de las piezas anteriores |
| `apps/sales/test_pos_page.py` | Se actualizan la prueba del `<aside>` y las del service worker |

---

### Task 1: Colores, componentes base y prueba guardia del CSS

**Files:**
- Modify: `assets/tailwind.input.css`, `static/css/tailwind.css` (compilado)
- Test: `apps/users/test_css.py`

**Interfaces:**
- Produces: utilidades `bg-brand-{50..950}`, `text-brand-*`, `bg-page`, `text-ink`, `text-mute`, `border-line`, `bg-rail`, `text-rail-ink`, `bg-rail-on`, `bg-brand-soft`, `text-vivid`, `bg-ok-bg`, `text-ok`, `bg-warn-bg`, `text-warn`, `bg-err-bg`, `text-err`; escala `gray-*` nueva; clases de componente `.btn`, `.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.field`, `.pill`, `.card`, `.alert`, `.alert-error`, `.alert-warning`, `.alert-success`.

- [ ] **Step 1: Escribir la prueba que falla** en `apps/users/test_css.py` (`SimpleTestCase`, con `needs_node = skipUnless(shutil.which('node'), ...)`):

```python
CSS = settings.BASE_DIR / 'static' / 'css' / 'tailwind.css'

class TokensTests(SimpleTestCase):
    def test_compiled_css_has_the_new_tokens(self):
        css = CSS.read_text(encoding='utf-8')
        for needle in ('--color-brand-600:#0a7d74', '--color-page:#edf2f2', '--color-gray-900:#1d242c',
                       '--color-err:#a12622', '.btn-primary', '.alert-error', '.card'):
            self.assertIn(needle, css)

@needs_node
class CompiledCssIsCurrentTests(SimpleTestCase):
    def test_css_matches_what_the_sources_produce(self):
        # Sin el CDN de Tailwind, un CSS viejo deja clases sin estilo. Se omite si falta node_modules.
        ...  # resolver el CLI desde node_modules/@tailwindcss/cli/package.json ("bin"), compilar a un
             # archivo temporal con -i assets/tailwind.input.css --minify y comparar bytes con CSS
        self.assertEqual(built, CSS.read_bytes(), 'Corre npm run build:css y guarda el resultado.')
```

- [ ] **Step 2: Verlo fallar.** `npm ci` (una vez); `$PY manage.py test apps.users.test_css --settings=config.settings_test --noinput`. Esperado: `TokensTests` falla (no existe `--color-brand-600`).

- [ ] **Step 3: Escribir `assets/tailwind.input.css`.** Conservar `@import "tailwindcss";` y los tres `@source`. Añadir un bloque `@theme static` (con `static` Tailwind emite todas las variables aunque aún ninguna clase las use; sin él la prueba del Step 1 fallaría hasta la Task 2) con: `--font-sans: "Segoe UI", system-ui, -apple-system, sans-serif;` los colores nombrados de Global Constraints como `--color-page`, `--color-ink`, `--color-mute`, `--color-line`, `--color-rail`, `--color-rail-ink`, `--color-rail-on`, `--color-brand-soft`, `--color-vivid`, `--color-ok`, `--color-ok-bg`, `--color-warn`, `--color-warn-bg`, `--color-err`, `--color-err-bg`, y estas escalas (valores derivados por el constructor; ajustables si se ven mal, pero `brand-600` y `gray-900` son fijos):

```
brand: 50 #E8F7F5, 100 #D9F3EF, 200 #B2E6DF, 300 #7DD4CA, 400 #2EC4B6, 500 #12A397,
       600 #0A7D74, 700 #086660, 800 #07524E, 900 #063F3C, 950 #032826
gray:  50 #F6F9F9, 100 #EDF2F2, 200 #D7E0E1, 300 #BAC6C9, 400 #8D9AA1, 500 #5C6772,
       600 #47525C, 700 #333D46, 800 #252D35, 900 #1D242C, 950 #12181E
```

  Capa base: `html` con `font-family: var(--font-sans)`; `body` con fondo `var(--color-page)`, color `var(--color-ink)` y `font-variant-numeric: tabular-nums`. Capa de componentes (con `@apply`): `.btn` (alto mínimo 44 px, radio 10 px, peso 600, `focus-visible` con anillo `brand-600` y desfase 2), `.btn-primary` (`brand-600`, texto blanco, hover `brand-700`, deshabilitado `gray-300`), `.btn-secondary` (blanco, borde `line`), `.btn-ghost` (sin fondo, texto `brand-700`), `.field` (alto 44 px, borde `line`, foco con anillo `brand-600`), `.pill`, `.card` (blanco, borde `line`, radio 16 px, sombra de una capa), `.alert` (+ `-error`, `-warning`, `-success` con los pares de color de Global Constraints, radio 10 px, padding 12×16).

- [ ] **Step 4: Compilar y verificar.** `npm run build:css`; `$PY manage.py test apps.users.test_css --settings=config.settings_test --noinput`. Esperado: 2 pruebas OK.

- [ ] **Step 5: Commit** (`assets/tailwind.input.css`, `static/css/tailwind.css`, `apps/users/test_css.py`): «tokens de color y componentes base».

---

### Task 2: Renombrar `blue`/`indigo` a `brand`

**Files:**
- Modify: todas las plantillas de `templates/` **excepto** `empresa.html`, y `apps/{crm,hr,inventory,notifications,users}/forms.py`; `static/css/tailwind.css`
- Test: `apps/users/test_css.py`

**Interfaces:**
- Consumes: la escala `brand` de Task 1.

- [ ] **Step 1: Escribir la prueba que falla** en `apps/users/test_css.py`:

```python
class NoLegacyBlueTests(SimpleTestCase):
    PATTERN = re.compile(r'(?<=[a-z])-(?:blue|indigo)-\d{2,3}\b')

    def test_no_blue_or_indigo_utilities_remain(self):
        files = [p for p in (settings.BASE_DIR / 'templates').rglob('*.html') if p.name != 'empresa.html']
        files += (settings.BASE_DIR / 'apps').glob('*/forms.py')
        offenders = {str(p): len(self.PATTERN.findall(p.read_text(encoding='utf-8'))) for p in files}
        self.assertEqual({k: v for k, v in offenders.items() if v}, {})
```

- [ ] **Step 2: Verlo fallar.** `$PY manage.py test apps.users.test_css.NoLegacyBlueTests --settings=config.settings_test --noinput`. Esperado: FAIL listando ≈ 53 archivos.

- [ ] **Step 3: Sustitución mecánica** (script de una sola vez, no se guarda en el repositorio) sobre los mismos archivos de la prueba: `re.sub(r'(?<=[a-z])-(?:blue|indigo)-(\d{2,3})\b', r'-brand-\1', texto)`, leyendo y escribiendo en UTF-8 sin cambiar finales de línea. Revisar `git diff --stat` (solo cambian clases) y recompilar con `npm run build:css`.

- [ ] **Step 4: Verificar.** `$PY manage.py test apps.users.test_css --settings=config.settings_test --noinput` pasa (3 pruebas). Después, suite completa `$PY manage.py test apps --settings=config.settings_test --noinput`: debe quedar en 403 + las nuevas, sin fallos.

- [ ] **Step 5: Commit** (todo lo modificado): «blue e indigo pasan a brand».

---

### Task 3: `pn-ui.js` — barra, esqueleto, optimista, fetch, presentación, panel «Más»

**Files:**
- Create: `static/js/pn-ui.js`, `tests/js/pn_ui.test.js`, `apps/users/test_pn_ui.py`

**Interfaces:**
- Produces (en `static/js/pn-ui.js`; `module.exports = PN` si existe `module`, si no `window.PN = PN`; las fábricas no tocan `window` ni `document`):

```js
PN.createProgress({ element, timers })                 // → { start(), finish(), reset(), level() }
PN.shouldTrackLink(anchor, event, location)            // → boolean
PN.createSkeleton({ overlay, markup, delay = 120, safety = 10000, timers, onSafety }) // → { arm(kind), cancel() }
PN.newClientId()                                       // → string único
PN.optimistic({ apply, send, settle, revert, fail, clientId }) // → Promise<{ ok, result?, error?, clientId }>
PN.createFetch({ fetchImpl, progress, getCookie })     // → (url, options = {}) => Promise<Response>
PN.shouldPlayIntro({ storage, pathname, online, reducedMotion }) // → boolean (marca 'pn-intro' al devolver true)
PN.createMorePanel({ button, panel, document })        // → { open(), close(), toggle() }
PN.init(win)                                           // conecta todo al DOM (solo navegador)
```

  `timers` = `{ setTimeout, clearTimeout }` (por omisión los globales). `element` y `overlay` son objetos con `style`, `hidden`, `innerHTML`, `setAttribute`. `anchor` expone `href`, `target`, `hasAttribute(name)`.

- [ ] **Step 1: Escribir las pruebas que fallan** en `tests/js/pn_ui.test.js` (`node:test` + `node:assert/strict`; un `fakeTimers()` con `setTimeout`, `clearTimeout` y `advance(ms)`). Una prueba por cada fila:

| Nombre | Aserciones |
|---|---|
| progress sube por tramos | tras `start()` + `advance(30)` → `level() === 28`; `advance(470)` → `64`; `advance(1200)` → `84`; `start()` repetido no reinicia |
| progress termina y se desvanece | `finish()` → `level() === 100`; `advance(250)` → `element.style.opacity === '0'`; `advance(350)` → `level() === 0` |
| progress reset | `reset()` a medio camino → `level() === 0`, `opacity === '0'` y sin temporizadores pendientes |
| shouldTrackLink sí | enlace del mismo origen, botón 0 → `true` |
| shouldTrackLink no | `false` con: `ctrlKey`, `metaKey`, `shiftKey`, `altKey`, `button: 1`, `target: '_blank'`, `download`, `data-no-progress`, otro origen, `mailto:`, `tel:`, `javascript:`, misma ruta y consulta solo con `#ancla`, `event.defaultPrevented`; sí rastrea `target: '_self'` y la misma página sin ancla |
| skeleton espera 120 ms | `arm('lista')`; `advance(119)` → `overlay.hidden === true`; `advance(1)` → `hidden === false` y `innerHTML` igual a `markup('lista')` |
| skeleton cancelado a tiempo | `arm`; `cancel()` a los 50 ms; `advance(500)` → nunca se mostró |
| skeleton tipo desconocido | `arm('xyz')` usa `markup('generico')` |
| skeleton seguridad | tras mostrarse, `advance(10000)` desde `arm` → `hidden === true` y `onSafety` llamado una vez |
| skeleton re-armado | `arm('lista')` y luego `arm('tabla')` antes de 120 ms → solo se ve `tabla` |
| optimistic éxito | orden de llamadas `apply → send → settle`; `settle` recibe el resultado del servidor; `revert`/`fail` no se llaman; resuelve `{ok: true, result}` |
| optimistic fallo | `send` rechaza → `revert` exactamente 1 vez, `fail(error)` 1 vez, resuelve `{ok: false, error}` sin lanzar |
| optimistic identificador | `apply` y `send` reciben el mismo `clientId`; dos llamadas dan ids distintos; un `clientId` recibido (reintento) se reutiliza |
| fetch con barra | `start` antes de la petición y `finish` después, también cuando la petición rechaza (y el rechazo se propaga) |
| fetch cabeceras | un POST lleva `X-CSRFToken` (de `getCookie('csrftoken')`) y `X-Requested-With: XMLHttpRequest`; un GET no lleva CSRF |
| fetch sin rastreo | `options.track === false` no toca la barra |
| presentación sí | almacenamiento vacío, en línea, ruta `/inventory/`, sin movimiento reducido → `true` y `storage` queda con `pn-intro` |
| presentación no | `false` con: clave ya puesta, ruta `/sales/pos/`, ruta `/sales/pos/x`, `online: false`, `reducedMotion: true`; `getItem` que lanza → `false` sin lanzar; `setItem` que lanza → `true` sin lanzar |
| panel Más | `toggle()` abre (`panel.hidden === false`, `aria-expanded="true"`); `Escape` cierra; clic fuera cierra; clic dentro no; al cerrar se quitan los oyentes del documento |

  Crear `apps/users/test_pn_ui.py` con un único `test_node_suite_passes` (`needs_node`) que ejecute `node --test tests/js/pn_ui.test.js` desde `BASE_DIR` y verifique `returncode == 0` mostrando la salida si falla.

- [ ] **Step 2: Verlas fallar.** `$PY manage.py test apps.users.test_pn_ui --settings=config.settings_test --noinput`. Esperado: FAIL (no existe `static/js/pn-ui.js`).

- [ ] **Step 3: Implementar `static/js/pn-ui.js`** con las firmas de Interfaces y los números de Global Constraints. Detalles que las pruebas no fijan: `createProgress` usa `element.style.width`/`opacity`; `createSkeleton.cancel()` limpia sus temporizadores, pone `overlay.hidden = true` y vacía `innerHTML`; `optimistic` genera el id con `crypto.randomUUID` si existe y, si no, con `Date.now()` + contador. `PN.init(win)` (sin prueba unitaria): crea `progress` sobre `#pn-bar`, `skeleton` sobre `#pn-skeleton` con `markup(kind)` leyendo `document.querySelector('template[data-skeleton="'+kind+'"]')?.innerHTML`, y `onSafety: () => progress.reset()`; en `click` (captura) sobre un `a` que pase `shouldTrackLink` llama `progress.start()` y, salvo `data-no-skeleton`, `skeleton.arm(anchor.dataset.skeleton || 'generico')`; expone `PN.fetch = createFetch({ fetchImpl: win.fetch.bind(win), progress, getCookie })` con `getCookie` leyendo `document.cookie`; en `submit` llama `progress.start()`; en `pageshow` (también con `persisted`) llama `skeleton.cancel()` y `progress.reset()`; conecta el panel «Más» (`#more-button`, `#more-panel`); si existe `#pn-intro` y `shouldPlayIntro(...)`, lo muestra (`hidden = false`), lo cierra a los 2400 ms o con clic/tecla. Si `storage` no está disponible, `shouldPlayIntro` devuelve `false`.

- [ ] **Step 4: Verlas pasar.** `node --test tests/js/pn_ui.test.js` y `$PY manage.py test apps.users.test_pn_ui --settings=config.settings_test --noinput`. Esperado: todo en verde.

- [ ] **Step 5: Commit** (`static/js/pn-ui.js`, `tests/js/pn_ui.test.js`, `apps/users/test_pn_ui.py`): «pn-ui: barra, esqueleto, optimista, fetch, presentación».

---

### Task 4: Parciales y estilos de esperas

**Files:**
- Create: `templates/partials/icons.html`, `logo_mark.html`, `skeletons.html`, `intro.html`
- Modify: `assets/tailwind.input.css`, `static/css/tailwind.css`

**Interfaces:**
- Produces: `{% include "partials/icons.html" %}` (sprite oculto con `<symbol id="i-…">`); `{% include "partials/logo_mark.html" with animate=True variant="light" %}` (`variant` es `light` o `dark`); `{% include "partials/skeletons.html" %}` (siete `<template data-skeleton="…">` para `generico`, `lista`, `tabla`, `formulario`, `detalle`, `tablero`, `caja`); `{% include "partials/intro.html" %}` (`<div id="pn-intro" hidden aria-hidden="true">`); clases `.pn-bar` (se usa como `#pn-bar`), `.sk`, `.sk-line`, `.sk-block`, `.logo-draw`, `.logo-on-light`, `.logo-on-dark`, `.pn-intro`.

- [ ] **Step 1: Escribir la prueba que falla** (en `apps/users/test_shell.py`, clase `PartialsTests(TenantTestCase)`; el resto de ese archivo llega en Task 5). Renderizar con `render_to_string`:

```python
def test_sprite_has_every_icon_the_shell_uses(self):
    html = render_to_string('partials/icons.html')
    for name in ('cart', 'receipt', 'box', 'users', 'chart', 'more', 'home', 'user', 'logout',
                 'people', 'truck', 'spark', 'mail', 'building', 'team'):
        self.assertIn(f'id="i-{name}"', html)

def test_logo_has_twelve_drawn_paths_and_real_text(self):
    html = render_to_string('partials/logo_mark.html', {'animate': True, 'variant': 'light'})
    self.assertEqual(html.count('pathLength="1"'), 12)      # 2 mitades del hexágono + 10 circuitos
    self.assertIn('logo-draw', html); self.assertIn('logo-on-light', html)
    for text in ('Process', 'NovaCore', 'AxtarGet Development'):
        self.assertIn(text, html)

def test_skeleton_templates_cover_every_kind(self):
    html = render_to_string('partials/skeletons.html')
    for kind in ('generico', 'lista', 'tabla', 'formulario', 'detalle', 'tablero', 'caja'):
        self.assertIn(f'data-skeleton="{kind}"', html)

def test_intro_is_hidden_until_script_shows_it(self):
    html = render_to_string('partials/intro.html')
    self.assertIn('id="pn-intro"', html); self.assertIn('hidden', html); self.assertIn('aria-hidden="true"', html)
```

- [ ] **Step 2: Verlas fallar.** `$PY manage.py test apps.users.test_shell.PartialsTests --settings=config.settings_test --noinput`. Esperado: `TemplateDoesNotExist`.

- [ ] **Step 3: Crear los parciales.**
  - `icons.html`: `<svg width="0" height="0" style="position:absolute" aria-hidden="true">` con 15 `<symbol id="i-…" viewBox="0 0 24 24">` (trazo, sin relleno, redondeado; el CSS pone `stroke: currentColor; stroke-width: 1.75`). Copiar los símbolos `i-cart`, `i-receipt`, `i-box`, `i-users`, `i-chart`, `i-more`, `i-back` de la maqueta `C:/Users/jmedi/Documents/proyectos/ProcessNovaCore/.superpowers/brainstorm/1267-1797540562/content/paleta-y-carga.html` (archivo fuera de la rama; si no está, dibujarlos con el mismo estilo) y dibujar `home`, `user`, `logout`, `people`, `truck`, `spark`, `mail`, `building`, `team`.
  - `logo_mark.html`: un `<svg viewBox="0 0 120 120" class="logo-draw logo-on-{{ variant }}{% if animate %} go{% endif %}" aria-hidden="true">` con **2 trazos de hexágono** (`class="d hx"`, `d="M55 10 17 33V87L55 110"` y `d="M65 10 103 33V87L65 110"`), **10 circuitos** (`class="d tr"`, `style="--i:N"`, N = 0…9) con estos `d`: `M21 46H32L40 54H49`, `M21 74H32L40 66H49`, `M27 60H48`, `M99 46H88L80 54H71`, `M99 74H88L80 66H71`, `M93 60H72`, `M47 28V38L55 47`, `M73 28V38L65 47`, `M47 92V82L55 73`, `M73 92V82L65 73`, y `<circle class="orb" cx="60" cy="60" r="9"/>`; todos los trazos con `pathLength="1"`. Junto al SVG, el texto real: `<span class="wm">Process<i>NovaCore</i></span>` y `<span class="tg">AxtarGet Development</span>`.
  - `skeletons.html`: cada `<template>` compone `.sk-line` y `.sk-block` para su tipo (lista: título + 6 filas; tabla: encabezado + 8 filas de 4 columnas; formulario: 5 campos + botón; detalle: título + 2 columnas; tablero: 4 tarjetas + 2 bloques; caja: 3 zonas; genérico: título + 3 líneas + bloque). Sin texto.
  - `intro.html`: `<div id="pn-intro" class="pn-intro" hidden aria-hidden="true">` con el logo `animate=True variant="dark"`.

- [ ] **Step 4: Estilos** en `assets/tailwind.input.css` (capa de componentes): `#pn-bar` (fijo arriba, alto 3 px, ancho 0, opacidad 0, `z-index` máximo, degradado `brand-600` a `vivid`, sombra turquesa suave, `pointer-events: none`); `.sk` con brillo (`linear-gradient(90deg, gray-100 25%, gray-50 50%, gray-100 75%)`, tamaño 300 %, animación 1.4 s lineal infinita); `#pn-skeleton` (`absolute inset-0`, fondo `page`, `z-index` por encima del contenido; `main` es `relative`); `.logo-draw` con los trazos en `stroke-dasharray: 1; stroke-dashoffset: 1` y, bajo `.go`, las animaciones de la maqueta (hexágono 0.8 s; circuitos 0.7 s con retraso `.45s + var(--i) * .06s`; núcleo 0.5 s a 1.15 s; nombre con `clip-path` a 1.2 s; lema a 1.7 s); `.logo-on-dark` (hexágono `#7B8794`, nombre `#C7D2DC`, «NovaCore» `#2EC4B6`) y `.logo-on-light` (hexágono `#47525C`, nombre `gray-900`, «NovaCore» `brand-600`); circuitos y núcleo siempre `#2EC4B6`; `.pn-intro` (fijo, pantalla completa, fondo `#0A0F13`, centrado, `z-index` mayor que la barra no, menor que ella). Bloque `@media (prefers-reduced-motion: reduce)`: `.sk` sin animación, `.logo-draw` con todo visible (`stroke-dashoffset: 0`, núcleo y textos con opacidad 1, `clip-path: none`), barra sin transición. Recompilar con `npm run build:css`.

- [ ] **Step 5: Verlas pasar.** `$PY manage.py test apps.users.test_shell.PartialsTests apps.users.test_css --settings=config.settings_test --noinput`. Esperado: OK (incluida la prueba guardia).

- [ ] **Step 6: Commit** (parciales, `assets/tailwind.input.css`, `static/css/tailwind.css`, `apps/users/test_shell.py`): «parciales de íconos, logo, esqueletos y presentación».

---

### Task 5: Armazón nuevo (`base.html`, riel, mensajes)

**Files:**
- Modify: `templates/base.html` (reescritura completa), `apps/sales/test_pos_page.py` (una prueba)
- Create: `templates/partials/rail.html`, `templates/partials/messages.html`
- Test: `apps/users/test_shell.py`

**Interfaces:**
- Consumes: parciales de Task 4, `PN.init` de Task 3, `can.*`, `current_organization`, `current_branch`, `user_role_label` del procesador de contexto, `request.resolver_match`.
- Produces: bloques `title` y `content` (los mismos de hoy); ids `rail`, `more-button`, `more-panel`, `main`, `pn-bar`, `pn-skeleton`, `pn-intro`.

- [ ] **Step 1: Escribir las pruebas que fallan** en `apps/users/test_shell.py` (`ShellTests(TenantTestCase)`; usar la página de perfil, `reverse('user_profile')`, porque casi no tiene contenido propio):

```python
LINKS = {   # nombre de ruta → roles que lo ven
    'sales:pos': {'admin_central', 'branch_manager', 'employee'},
    'sales:sale_list': {'admin_central', 'branch_manager'},
    'inventory:product_list': {'admin_central', 'branch_manager', 'employee'},
    'crm:customer_list': {'admin_central', 'branch_manager', 'employee'},
    'finance:dashboard': {'admin_central', 'branch_manager'},
    'hr:employee_list': {'admin_central'},
    'logistics:shipment_list': {'admin_central', 'branch_manager', 'employee'},
    'ai_engine:assistant': {'admin_central', 'branch_manager', 'employee'},
    'notifications:inbox': {'admin_central', 'branch_manager'},
    'users:user_list': {'admin_central'}, 'users:branch_list': {'admin_central'},
}
def test_old_shell_is_gone(self):  # admin, página de perfil
    for text in ('splash-screen', 'mobile-menu-btn', 'cdn.tailwindcss.com', 'fonts.googleapis.com',
                 'id="sidebar"', '<aside'):
        self.assertNotIn(text, html)
    for needle in ('id="rail"', 'id="pn-bar"', 'id="pn-skeleton"', 'id="pn-intro"',
                   '/static/js/pn-ui.js'):
        self.assertIn(needle, html)
def test_rail_links_follow_the_role(self):  # los tres roles con make_user + force_login
    for name, roles in LINKS.items(): presente si el rol está en roles; ausente si no (href exacto)
def test_rail_has_five_main_destinations_and_more_panel(self):
    # Caja, Ventas, Inventario, Clientes, Finanzas visibles (admin) con etiqueta; panel #more-panel
    # contiene RRHH, Logística, Asistente IA, Correo, Equipo, Sucursales, el nombre de la organización,
    # la sucursal «Matriz», el rol «Administrador Central» y un <form method="post" action="/logout/…">
def test_current_destination_is_marked(self):  # GET sales:pos
    self.assertRegex(html, r'<a[^>]*href="/sales/pos/"[^>]*aria-current="page"')
    # y el enlace a sales:sale_list no lleva aria-current
def test_logo_links_home_only_with_dashboard_permission(self):
    # con permiso: <a … href="/" …> envolviendo el logo; sin él (mock.patch.dict(
    # core.permissions.MODULE_PERMISSIONS, {'dashboard': ['admin_central']}) y entrar como 'employee'):
    # el logo no está dentro de un <a> y el riel no contiene enlaces vacíos (href="")
def test_messages_use_alert_classes(self):  # añadir un mensaje de error y uno de éxito
    # 'alert alert-error' con role="alert" y 'alert alert-success' con role="status"
def test_every_icon_used_exists_in_the_sprite(self):
    usados = set(re.findall(r'<use href="#(i-[a-z]+)"', html)); definidos = set(re.findall(r'<symbol id="(i-[a-z]+)"', html))
    self.assertTrue(usados); self.assertEqual(usados - definidos, set())
def test_unauthenticated_pages_have_no_rail_or_intro(self):  # cliente sin sesión: reverse('login')
    self.assertNotIn('id="rail"', html); self.assertNotIn('id="pn-intro"', html); self.assertIn('id="pn-bar"', html)
```

  Y en `apps/sales/test_pos_page.py` reemplazar `test_cart_panel_is_not_styled_as_the_sidebar` por `test_cart_panel_lives_inside_the_new_shell`: `html.count('<aside') == 0`, `html.count('id="rail"') == 1` y el `assertRegex` existente de `<section id="cart-panel"`.

- [ ] **Step 2: Verlas fallar.** `$PY manage.py test apps.users.test_shell.ShellTests apps.sales.test_pos_page.PosPageTests.test_cart_panel_lives_inside_the_new_shell --settings=config.settings_test --noinput`. Esperado: FAIL.

- [ ] **Step 3: Reescribir `templates/base.html`.** Estructura: `<head>` con `charset`, `viewport`, `{% block title %}ProcessNova{% endblock %}`, `<link rel="manifest" href="/manifest.json">`, `<meta name="theme-color" content="#0A7D74">`, `<link rel="stylesheet" href="{% static 'css/tailwind.css' %}">` y el registro del service worker actual (solo autenticado); sin CDN ni fuentes. `<body class="bg-page text-ink">`: sprite de íconos, `<div id="pn-bar" aria-hidden="true"></div>`; si hay sesión, `<div class="flex min-h-screen">` con `partials/rail.html` y `<main id="main" class="relative flex-1 min-w-0 p-4 pb-24 md:p-8 md:pb-8">` (se conserva el relleno de hoy para que la caja actual siga cuadrando) que contiene `partials/messages.html`, `{% block content %}` y `<div id="pn-skeleton" hidden aria-hidden="true"></div>`; sin sesión, un `<main id="main" class="min-h-screen">` con mensajes y contenido. Al final: `partials/skeletons.html`, `partials/intro.html` (solo con sesión), `<script src="/static/js/pn-ui.js"></script>` (ruta fija, como las de la caja, para que coincida con la caché del service worker) y `<script>PN.init(window)</script>`. Se eliminan la animación de bienvenida, las esferas de fondo, el botón de menú flotante, el estilo de `aside` y los scripts de barra lateral.

  `partials/rail.html`: `<nav id="rail" aria-label="Principal">` (64 px, `bg-rail`, `sticky top-0 h-screen`; por debajo de 768 px es una barra inferior fija con los mismos destinos). Logo (`logo_mark.html` sin animar, `variant="dark"`) envuelto en `<a href="{% url 'dashboard' %}">` solo con `can.dashboard`. Cinco destinos, cada uno `<a href aria-current data-skeleton>` con ícono 18 px y etiqueta de 11 px: Caja (`can.pos`, `sales:pos`, `caja`), Ventas (`can.sales_history`, `sales:sale_list`, `tabla`), Inventario (`can.inventory_view`, `inventory:product_list`, `tabla`), Clientes (`can.crm`, `crm:customer_list`, `lista`), Finanzas (`can.finance`, `finance:dashboard`, `tablero`). `aria-current="page"` cuando `request.resolver_match.view_name` es el del destino o, para Ventas, Inventario, Clientes y Finanzas, cuando el `namespace` coincide (`sales` excepto `sales:pos`, `inventory`, `crm`, `finance`). Botón «Más» (`id="more-button"`, `aria-expanded="false"`, `aria-controls="more-panel"`) y `<div id="more-panel" hidden>` con: Inicio (`can.dashboard`), RRHH (`can.hr`), Logística (`can.logistics`), Asistente IA (`can.ai`), Correo (`can.email`), Equipo y Sucursales (`can.users_manage`), después organización, sucursal (sin emoji), `user_role_label`, enlace al perfil (`user_profile`, nombre completo o usuario) y el formulario `POST` a `{% url 'logout' %}` con `{% csrf_token %}` y botón «Cerrar sesión».
  `partials/messages.html`: por cada mensaje `<div class="alert alert-{error|warning|success}" role="alert|status">` (error y warning usan `alert`; el resto `status`).

- [ ] **Step 4: Verlas pasar.** Mismo comando del Step 2. Después `npm run build:css` y la suite completa `$PY manage.py test apps --settings=config.settings_test --noinput`. Esperado: todo en verde (si falla una prueba del service worker de la caja por el CDN, es de Task 6: no tocarla aquí).

- [ ] **Step 5: Commit** (`templates/`, `apps/users/test_shell.py`, `apps/sales/test_pos_page.py`, CSS compilado): «armazón nuevo con riel de navegación».

---

### Task 6: Service worker v3, manifest y color de marca

**Files:**
- Modify: `static/sw.js`, `static/manifest.json`, `apps/sales/test_pos_page.py` (clase `ServiceWorkerTests`)

**Interfaces:**
- Produces: caché `processnova-pos-v3` que precachea las rutas locales de la caja y `/static/js/pn-ui.js`, y ya no el CDN de Tailwind.

- [ ] **Step 1: Actualizar las pruebas** de `ServiceWorkerTests` (esperado: fallan contra el `sw.js` actual): `CACHE = 'processnova-pos-v3'`; añadir `'/static/js/pn-ui.js'` a `LOCAL`; borrar `TAILWIND`, su ruta en `run_worker` y todo lo que lo afirme (`test_precache_survives_a_third_party_failure` espera ahora `sorted(ORIGIN + path for path in LOCAL)`; `test_offline_page_only_answers_navigation` pierde la clave `tailwind`; en `test_what_is_stored_while_online` el literal pasa a `'processnova-pos-v3'`). Conservar la prueba de que un tercero que falla (`JSDELIVR`) no impide guardar lo demás.

- [ ] **Step 2: Verlas fallar.** `$PY manage.py test apps.sales.test_pos_page.ServiceWorkerTests --settings=config.settings_test --noinput`. Esperado: FAIL.

- [ ] **Step 3: Editar `static/sw.js`:** `CACHE_NAME = 'processnova-pos-v3'`; quitar `'https://cdn.tailwindcss.com'` de `OFFLINE_URLS`; añadir `'/static/js/pn-ui.js'` junto a los demás. El resto del archivo no cambia (el CSS compilado ya se guarda al servirse desde `/static/`). En `static/manifest.json` cambiar `background_color` y `theme_color` a `#0A7D74` y, en el ícono SVG embebido, `%231d4ed8` por `%230a7d74`.

- [ ] **Step 4: Verlas pasar.** Mismo comando; después `grep -c "1d4ed8" static/manifest.json templates/base.html` debe dar 0 en ambos.

- [ ] **Step 5: Commit** (`static/sw.js`, `static/manifest.json`, `apps/sales/test_pos_page.py`): «service worker v3 sin CDN y color de marca».

---

### Task 7: Pantalla de inicio de sesión

**Files:**
- Modify: `templates/registration/login.html`
- Test: `apps/users/test_shell.py`

**Interfaces:**
- Consumes: `partials/logo_mark.html` (`animate=True variant="light"`), componentes `.card`, `.field`, `.btn-primary`.

- [ ] **Step 1: Escribir la prueba que falla** (`LoginPageTests(TenantTestCase)`, cliente sin sesión con `self.client.logout()`):

```python
def test_login_draws_the_logo_and_keeps_the_form_contract(self):
    html = self.client.get(reverse('login')).content.decode()
    self.assertRegex(html, r'class="[^"]*\blogo-draw\b[^"]*\bgo\b')   # el trazado arranca solo
    for needle in ('name="username"', 'id="id_username"', 'name="password"', 'id="id_password"',
                   'name="next"', 'csrfmiddlewaretoken', 'Iniciar sesión',
                   reverse('password_reset'), reverse('username_recovery'), reverse('register')):
        self.assertIn(needle, html)
    self.assertNotIn('id="rail"', html)

def test_login_error_is_shown_next_to_the_form(self):
    response = self.client.post(reverse('login'), {'username': 'x', 'password': 'y'})
    self.assertContains(response, 'Tu usuario y contraseña no coinciden')
    self.assertContains(response, 'alert-error')
```

- [ ] **Step 2: Verla fallar.** `$PY manage.py test apps.users.test_shell.LoginPageTests --settings=config.settings_test --noinput`. Esperado: FAIL (`logo-draw` no está).

- [ ] **Step 3: Reescribir `login.html`** (sigue extendiendo `base.html`, bloques `title` y `content`): columna centrada con el logo dibujado arriba (`animate=True variant="light"`, ancho ≈ 112 px) y debajo una `.card` con el formulario: mismos nombres, ids, `csrf_token`, campo oculto `next`, enlaces y textos de hoy; campos con `.field`, botón con `.btn btn-primary w-full`, error con `.alert alert-error`. Sin degradados ni emojis.

- [ ] **Step 4: Verla pasar.** Mismo comando; luego `npm run build:css` y comprobar que `git status` no deja el CSS compilado sin guardar.

- [ ] **Step 5: Commit**: «inicio de sesión con el logo dibujado».

---

### Task 8: Verificación final

**Files:** ninguno (solo se corrige lo que salga).

- [ ] **Step 1: Suite completa.** `$PY manage.py test apps --settings=config.settings_test --noinput`. Esperado: `OK`, con las 403 pruebas anteriores más las nuevas; `node --test tests/js/pn_ui.test.js` en verde; `node --check static/js/pn-ui.js` y `node --check static/sw.js` sin salida.
- [ ] **Step 2: CSS al día.** `npm run build:css` y `git status --short static/css/tailwind.css` sin cambios pendientes.
- [ ] **Step 3: Recorrido en navegador** con base SQLite desechable (los ajustes `walk_settings` y `seed.py` de la prueba anterior, fuera del repositorio) y un middleware temporal de pruebas que duerma 900 ms en cada GET (no se guarda). Comprobar y anotar el resultado de cada punto:
  1. `/accounts/login/` (o `reverse('login')`): el logo se traza en ≈ 2 s y no bloquea el formulario.
  2. Tras iniciar sesión, en una página que no sea la caja: la presentación aparece, se salta con un clic, y no vuelve a salir al navegar (ni al recargar en la misma pestaña); en `/sales/pos/` nunca aparece; en una pestaña nueva sí vuelve a salir.
  3. Riel con los tres roles (admin, encargado, empleado): enlaces según la tabla de Task 5; «Más» abre y cierra con clic fuera y con Esc.
  4. Navegar de Inventario a Clientes con el retraso: barra visible de inmediato, esqueleto a los ≈ 120 ms, nada cuando la respuesta tarda menos de 120 ms (quitar el retraso para esta prueba).
  5. Ctrl+clic en un enlace del riel: no aparecen barra ni esqueleto en la pestaña actual.
  6. Navegación cancelada (clic y Esc antes de que responda): a los 10 s la pantalla se restaura. Volver con «atrás» después de navegar: sin esqueleto ni barra pegados.
  7. Pestaña de red: ninguna petición a `cdn.tailwindcss.com` ni a `fonts.googleapis.com`.
  8. La caja actual sigue funcionando dentro del armazón nuevo: agregar 250 g de jamón, cobrar y ver la venta; el carrito no queda debajo de la barra inferior a 375 px de ancho.
  9. Consola del navegador sin errores en login, inicio, caja e inventario.
  10. Con «reducir movimiento» activado en el sistema (o emulado): el logo aparece completo y el esqueleto no brilla.
- [ ] **Step 4: Detector de diseño.** Ejecutar `C:/Users/jmedi/.claude/skills/impeccable/scripts/impeccable.cmd detect templates/base.html templates/partials templates/registration/login.html`; corregir los hallazgos reales o dejar anotado por qué se descartan.
- [ ] **Step 5: Reporte.** Anotar en `docs/superpowers/plans/2026-12-17-rediseno-fase-1a-fundacion.md` (al pie, sección «Resultado») qué pasó en cada punto del Step 3, sin repetir el plan, y hacer el commit final: «verificación de la fundación del rediseño». No hacer merge ni push.


---

## Resultado

Recorrido del 2026-12-17 sobre la rama `rediseno-fase-1a`, con base SQLite desechable (fuera del repositorio), un middleware temporal que retrasa 900 ms cada GET (no se guarda) y sesiones de prueba creadas con `force_login` (sin escribir contraseñas).

| # | Punto | Resultado |
|---|---|---|
| 1 | Login | El trazado dura 2 200 ms (15 animaciones), no hay riel ni presentación para anónimos y se puede escribir en el formulario mientras se dibuja. |
| 2 | Presentación | Sale en la primera página que no es la caja, se salta con un clic, no vuelve al navegar ni al recargar en la misma pestaña; en `/sales/pos/` no sale ni marca la pestaña; en una pestaña nueva vuelve a salir. |
| 3 | Riel por rol | Administrador: Caja, Ventas, Inventario, Clientes, Finanzas + «Más» (Inicio, RRHH, Logística, Asistente IA, Correo, Equipo, Sucursales). Encargado: sin Equipo/Sucursales/RRHH. Empleado: Caja, Inventario, Clientes; «Más» con Inicio, Logística, Asistente IA. «Más» abre y cierra con clic fuera y con Esc (el foco vuelve al botón). |
| 4 | Barra y esqueleto | Con 900 ms de retraso: barra al 28 % a los ~30 ms y al 64 % a los 500 ms; esqueleto a los ~120 ms. Sin retraso (respuesta < 120 ms): el esqueleto nunca aparece. |
| 5 | Ctrl+clic | Ctrl+clic y clic central no encienden barra ni esqueleto. |
| 6 | Cancelada y «atrás» | Con la navegación cancelada, a los 10 s barra en 0 % y esqueleto fuera. Volver con «atrás» después de navegar deja la página sin barra ni esqueleto. |
| 7 | Red | Login, inicio, caja, inventario, clientes, finanzas, historial y perfil: 0 hosts externos (ni `cdn.tailwindcss.com` ni Google Fonts). |
| 8 | Caja | 250 g de jamón a $180/kg = $45.00 (impuestos incluidos), cobrado en efectivo: venta VEN-2026-000001 en el historial. A 375 px, al final del desplazamiento «Pagar venta» queda 16 px por encima de la barra inferior. |
| 9 | Consola | Todos los recursos de login, inicio, caja e inventario responden 200. El único mensaje es «unknown error when fetching the script» del registro del service worker: el panel del navegador no lo registra, y falla igual con el `sw.js` v2 original (probado en el servidor de etapa 1). **Sin verificar en un Chrome real.** |
| 10 | Reducir movimiento | El panel no permite emularlo; se aplicaron las reglas del CSS compilado de forma incondicional: 0 elementos animados y 0 trazos a medias (sin ellas, 26 animados), barra sin transición. |

**Hallazgos corregidos durante la verificación:** (a) el bloque de «reducir movimiento» no quitaba el brillo de la barra, que la especificación pide (`ReducedMotionTests`, rojo→verde); (b) el lema del logo medía 10,6 px en el login y se subió el logo a 1,8 rem (11,2 px).

**Detector de diseño (Impeccable)** sobre `base.html`, parciales y login, y sobre el HTML renderizado de login, inventario y caja:
- Descartados con motivo: `cramped-padding` en `.card` del login (el navegador mide 32 px de relleno; el detector no entiende `@layer`), `dark-glow` de `#2ec4b6` (es el brillo de la barra, que la especificación nombra y desactiva con movimiento reducido).
- Fuera del alcance de 1A (contenido heredado, se restilizan en sus fases): contraste de los verdes `#00a63e`/`#009966` y del gris `#90a1b9` en inventario y caja, rellenos y salto de encabezado h1→h3 de la caja (fase 1B), tarjetas de inventario (fase 2).

**Pruebas:** suite completa y `node --test` (43) en verde, `node --check` sin salida, CSS compilado idéntico al recompilar.

**Sin verificar:** registro real del service worker y modo sin conexión en Chrome; `prefers-reduced-motion` del sistema (solo simulado); lectores de pantalla.
