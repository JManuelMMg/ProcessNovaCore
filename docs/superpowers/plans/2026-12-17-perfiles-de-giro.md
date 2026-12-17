# Perfiles de giro y elección de giros al registrarse: plan de implementación

> **Para agentes:** SUB-SKILL REQUERIDA: usar superpowers:executing-plans (ejecución nativa, que es lo que el usuario ya eligió para este proyecto) o superpowers:subagent-driven-development. Los pasos usan casillas `- [ ]`.

**Meta:** el registro pide uno o más giros; cada giro deja listas categorías con unidad sugerida, unidades destacadas y nombres de presentación, y el administrador puede cambiar los giros después.

**Arquitectura:** los perfiles viven en código (`apps/inventory/profiles.py`, datos y funciones puras). La organización guarda la lista de claves en `Organization.business_types` (JSON) y cada categoría guarda su `default_unit`. Registro y pantalla «Giros del negocio» comparten formulario y fichas; el formulario de producto lee el perfil de la organización.

**Tecnología:** Django 5.2, SQLite en pruebas, PostgreSQL en producción, plantillas del servidor, Tailwind v4 compilado, JavaScript sin framework probado con `node --test`.

**Especificación:** `docs/superpowers/specs/2026-12-17-perfiles-de-giro-design.md` (aprobada el 2026-12-17).

## Restricciones globales

- `PY="C:/Users/jmedi/Documents/proyectos/ProcessNovaCore/.venv/Scripts/python.exe"`. Todo `manage.py` lleva `--settings=config.settings_test`: el `.env` apunta a una base REAL. Pruebas: `$PY manage.py test apps --settings=config.settings_test --noinput` (con la etiqueta `apps`, nunca sin ella). Nunca imprimir valores del `.env`.
- Trabajo solo en el worktree `.claude/worktrees/perfiles-de-giro`, rama `perfiles-de-giro`. Sin merge, push ni despliegue.
- Migraciones solo aditivas (`AddField` con valor por defecto), sin datos mezclados con cambios de esquema (lo exige `MigrationStructureTests`).
- Clases de Tailwind nuevas en plantillas o `.py`: `npm run build:css` y commit de `static/css/tailwind.css`.
- Claves de giro sin acentos; textos de la interfaz en español; código e identificadores en inglés, como el resto del proyecto.
- Contraseñas de prueba: una constante del módulo de pruebas con una frase larga que pase los validadores; no se repite en mensajes ni documentos.
- Cada commit termina con la línea `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Decisiones del plan que ajustan el diseño

1. **Orden de los giros = orden del catálogo, no el de clic.** Las casillas llegan al servidor en el orden en que están en la página, así que «el orden elegido» no existe. `clean_business_types` los ordena según `BUSINESS_CHOICES`; «gana el primero» significa el primero de esa lista. (Se corrigió el diseño: criterio 2 y decisión 3.)
2. **URL `/users/giros/`**, nombre `users:business_types` (el diseño decía `/company/giros/`; el prefijo real de la app es `users/`).
3. **El registro hoy no deshace lo que alcanzó a crear.** Su `try/except` interno traga el error dentro de `@transaction.atomic`, así que una falla a mitad deja organización, sucursal y usuario a medias. La creación pasa a un `with transaction.atomic():` interno (punto de guardado) para cumplir el criterio 4.

## Review Focus

Cada línea tiene su prueba en la tarea que se indica.

1. Valores manipulados en el envío (repetidos, claves inventadas, `general` mezclado): se guardan sin repetir, las claves inventadas dan error del formulario, y no se crea nada. Tarea 3.
2. Guardar la pantalla de giros sin ninguno marcado no borra los giros actuales. Tarea 4.
3. Una clave desconocida ya guardada en la organización (se quitó del código o se editó a mano) no rompe ninguna pantalla. Tareas 1 y 5.
4. Una categoría que el cliente ya tiene con otras mayúsculas, acentos o espacios no se duplica, no cambia su unidad y no produce error por nombre repetido. Tarea 2.
5. Una falla a mitad del registro, o un RFC ya registrado, no deja organización, sucursal ni usuario a medias. Tarea 3.

---

## Preparación (antes de la tarea 1)

- [ ] Si falta `node_modules/@tailwindcss/cli`, correr `npm ci` en el worktree.
- [ ] Línea base: `$PY manage.py test apps --settings=config.settings_test --noinput`. Esperado: todas pasan (431 al cierre de la etapa anterior).

### Tarea 1: Perfiles de giro (datos y funciones puras)

**Archivos:**
- Crear: `apps/inventory/profiles.py`
- Probar: `apps/inventory/test_profiles.py`

**Interfaces:**
- Consume: `apps.inventory.units.UNITS`, `UNIT_CHOICES`.
- Produce, en `apps/inventory/profiles.py`:
  - `GENERAL = 'general'`
  - `@dataclass(frozen=True) Profile(key: str, label: str, categories: tuple[tuple[str, str], ...], featured_units: tuple[str, ...], presentations: tuple[str, ...])`; cada categoría es `(nombre, código de unidad)`.
  - `PROFILES: dict[str, Profile]` en el orden del catálogo, `general` al final.
  - `BUSINESS_CHOICES: list[tuple[str, str]]` = `[(clave, etiqueta)]` en ese orden.
  - `@dataclass(frozen=True) MergedProfile(keys, categories, featured_units, presentations)`, todo en tuplas.
  - `normalize_name(text: str) -> str`: sin espacios sobrantes (también los internos), sin acentos, `casefold`.
  - `merge(keys: Iterable[str]) -> MergedProfile`: une los perfiles en el orden recibido, ignora claves desconocidas, sin repetir categorías (por `normalize_name`; gana la primera), unidades ni presentaciones.
  - `ordered_unit_choices(keys) -> list`: igual que `UNIT_CHOICES` si no hay unidades destacadas; si las hay, `[('Para tu negocio', [(código, etiqueta), ...]), ('Todas', [...el resto en su orden de siempre...])]`.

- [ ] **Paso 1: escribir las pruebas que fallan** en `apps/inventory/test_profiles.py` (`SimpleTestCase`). `KEYS = ['abarrotes', 'ferreteria', 'cremeria', 'fruteria', 'carniceria', 'papeleria', 'farmacia', 'materias_primas', 'jarceria', 'refaccionaria', 'materiales', 'general']`.
  - `ProfileCatalogTests`:
    - `test_catalog_has_the_twelve_keys_with_general_last`: `[k for k, _ in BUSINESS_CHOICES] == KEYS` y `BUSINESS_CHOICES[-1] == ('general', 'Otro / general')`.
    - `test_every_suggested_and_featured_unit_exists_in_the_unit_catalog`: para cada perfil, cada unidad de `categories` y de `featured_units` está en `UNITS`.
    - `test_category_names_do_not_repeat_inside_a_profile`: `normalize_name` de los nombres de un perfil son todos distintos.
    - `test_values_the_spec_pins`: `PROFILES['ferreteria'].featured_units == ('pza', 'm', 'L', 'kg', 'rollo', 'juego', 'caja')`; `('Quesos', 'kg')` en cremería; `('Chiles y hierbas', 'manojo')` en frutería; `('Cemento, cal y yeso', 'saco')` y `('Arena y grava', 'm3')` en materiales; `PROFILES['materiales'].label == 'Materiales de construcción'`; `PROFILES['general'].categories == ()`, `.featured_units == ()` y `.presentations == ('Caja', 'Paquete')`.
  - `MergeTests`:
    - `test_union_of_two_profiles_has_no_repeats`: `merge(['abarrotes', 'cremeria'])` incluye categorías de ambos, y `presentations`, `featured_units` y los nombres normalizados no tienen repetidos.
    - `test_first_profile_wins_when_a_category_name_repeats`: con `mock.patch.dict(PROFILES, {...})` dos perfiles de prueba comparten «Quesos» / «quesos » con unidades distintas; gana la del primero.
    - `test_unknown_keys_and_empty_list_are_ignored`: `merge(['inventada', 'ferreteria']) == merge(['ferreteria'])`; `merge([]).categories == ()`; `merge(['inventada']).keys == ()`.
    - `test_general_alone_offers_only_caja_and_paquete`.
  - `OrderedUnitChoicesTests`:
    - `test_general_empty_and_unknown_keys_keep_the_current_list`: `ordered_unit_choices(k) == UNIT_CHOICES` para `['general']`, `[]`, `['inventada']`.
    - `test_featured_units_come_first_in_their_own_group`: con `['ferreteria']` los grupos son `['Para tu negocio', 'Todas']`, los códigos del primero son los de la ferretería en su orden, y la unión de ambos grupos son exactamente los códigos de `UNITS`, sin repetir.
  - `NormalizeNameTests`: `'  Crema   y Mantequilla '` → `'crema y mantequilla'`; `'Cremería'` → `'cremeria'`.
- [ ] **Paso 2: ver que fallan.** `$PY manage.py test apps.inventory.test_profiles --settings=config.settings_test --noinput`. Esperado: error de importación (no existe `profiles`).
- [ ] **Paso 3: implementar `apps/inventory/profiles.py`** con las firmas de Interfaces. Los datos se copian **tal cual** de la tabla «Contenido de los perfiles» de la especificación: las claves de `KEYS`, las etiquetas de la primera columna, categorías con su unidad, unidades destacadas en ese orden y presentaciones. Sin importar modelos en este archivo todavía.
- [ ] **Paso 4: ver que pasan.** Mismo comando. Esperado: OK.
- [ ] **Paso 5: commit.** `git add apps/inventory/profiles.py apps/inventory/test_profiles.py && git commit -m "perfiles de giro: datos y combinación en código"`

### Tarea 2: Giros en la organización, unidad sugerida en la categoría y `apply_profiles`

**Archivos:**
- Modificar: `apps/users/models.py`, `apps/inventory/models.py`, `apps/inventory/forms.py` (`CategoryForm`), `apps/inventory/profiles.py`
- Crear: dos migraciones (generadas), `apps/users/test_business_types_migration.py`, `apps/inventory/test_profile_apply.py`

**Interfaces:**
- Consume: de la tarea 1, `merge`, `normalize_name`.
- Produce:
  - `apps.users.models.default_business_types() -> list[str]` (devuelve `['general']`, una lista nueva en cada llamada) y `Organization.business_types = JSONField(default=default_business_types, blank=True)`.
  - `Category.default_unit = CharField(max_length=10, choices=UNIT_CHOICES, blank=True, default='')`.
  - `apps.inventory.profiles.apply_profiles(organization, keys) -> list[Category]`: devuelve las categorías **creadas** en esta llamada.

- [ ] **Paso 1: escribir las pruebas que fallan.**
  - `apps/users/test_business_types_migration.py`, con `MigrationTestCase` (de `apps.sales.test_migrations`) y `BEFORE = [('users', '0009_remove_branch_branch_org_active_idx_and_more'), ('inventory', '0010_tax_inclusive_prices')]`. `test_existing_rows_get_their_defaults`: con `old = self.rewind(BEFORE).get_model` crea una `Organization` (`name='Org', rfc='XAXX010101000'`) y una `Category` (`name='Vieja'`); con `new = self.migrate().get_model` comprueba `business_types == ['general']` y `default_unit == ''`.
  - `apps/inventory/test_profile_apply.py` (`TenantTestCase`):
    - `ApplyProfilesTests.test_creates_the_profile_categories_with_their_unit`: `apply_profiles(self.org, ['cremeria'])` devuelve esas categorías; los nombres de la organización son los de `PROFILES['cremeria'].categories`; `Quesos` tiene `default_unit == 'kg'`.
    - `test_second_run_creates_nothing`: segunda llamada devuelve `[]` y el conteo no cambia.
    - `test_two_profiles_create_the_union_once`.
    - `test_existing_category_with_other_case_accents_or_spaces_is_kept_as_is` (Review Focus 4): el cliente tiene `Category(name='QUESOS', default_unit='pza')` y `Category(name='Leche y yogurt ')`; tras `apply_profiles(['cremeria'])` no existe otro «Quesos» ni «Leche y yogurt», y `QUESOS` sigue con `'pza'`; no hay excepción.
    - `test_general_and_unknown_keys_create_nothing`.
    - `test_other_organizations_are_untouched`: otra `Organization` (otro RFC) queda sin categorías.
  - `ModelDefaultsTests`: `Organization.objects.create(...)` sin `business_types` da `['general']`, y mutar la lista de una organización no cambia el valor por defecto de la siguiente.
  - `CategoryFormTests` (`self.client.post(reverse('inventory:category_create'), ...)`): con `default_unit='kg'` queda guardado; sin el campo queda `''`; con `'xx'` el formulario es inválido y no se crea la categoría.
- [ ] **Paso 2: ver que fallan.** `$PY manage.py test apps.inventory.test_profile_apply apps.users.test_business_types_migration --settings=config.settings_test --noinput`. Esperado: fallan por `apply_profiles`, `business_types` y `default_unit` inexistentes.
- [ ] **Paso 3: modelos.** Agregar los dos campos con las firmas de Interfaces. Generar las migraciones con `$PY manage.py makemigrations users -n organization_business_types --settings=config.settings_test` y `... makemigrations inventory -n category_default_unit ...`. Esperado: `0010_organization_business_types` y `0011_category_default_unit`, cada una solo con `AddField`. `makemigrations --check --dry-run` debe decir «No changes detected».
- [ ] **Paso 4: `apply_profiles`** en `profiles.py`, importando `Category` dentro de la función (evita ciclos de importación al cargar los formularios). Algoritmo: `existing = {normalize_name(n) for n in Category.objects.for_org(organization).values_list('name', flat=True)}`; para cada `(nombre, unidad)` de `merge(keys).categories` cuyo nombre normalizado no esté en `existing`, `Category.objects.get_or_create(organization=organization, name=nombre, defaults={'default_unit': unidad})`; guardar en la lista de devueltas solo las creadas. `get_or_create` absorbe la carrera de un doble envío.
- [ ] **Paso 5: `CategoryForm`.** Agregar `'default_unit'` a `Meta.fields`, etiqueta «Unidad sugerida (opcional)», widget `Select` con `INPUT`, y en `__init__` `self.fields['default_unit'].choices = [('', 'Sin sugerencia'), *UNIT_CHOICES]`. La plantilla `category_form.html` ya recorre todos los campos.
- [ ] **Paso 6: ver que pasan** (mismo comando del paso 2) y correr `apps.inventory` y `apps.users` completos. Esperado: OK.
- [ ] **Paso 7: commit.** `git add apps/users apps/inventory && git commit -m "giros en la organización, unidad sugerida en la categoría y apply_profiles"`

### Tarea 3: Giros en el formulario de registro

**Archivos:**
- Modificar: `apps/users/forms.py`, `core/views.py`, `templates/registration/register.html`, `static/css/tailwind.css` (compilado)
- Crear: `templates/partials/giro_chips.html`, `apps/users/test_registration.py`

**Interfaces:**
- Consume: de las tareas 1 y 2, `BUSINESS_CHOICES`, `merge`, `apply_profiles`, `Organization.business_types`.
- Produce, en `apps/users/forms.py`:
  - `business_types_field() -> forms.MultipleChoiceField`: `choices=BUSINESS_CHOICES`, `widget=CheckboxSelectMultiple(attrs={'class': 'sr-only'})`, `label='Giros de tu negocio'`, `error_messages={'required': 'Elige al menos un giro.'}`.
  - `BusinessTypesCleanMixin.clean_business_types(self) -> list[str]`: devuelve la lista sin repetidos, en el orden de `BUSINESS_CHOICES`, quitando `general` si hay otros giros.
  - `BusinessTypesForm(BusinessTypesCleanMixin, forms.Form)` con el campo; `OrganizationRegistrationForm` también usa el mixin y declara `business_types = business_types_field()`.
  - Parcial `partials/giro_chips.html`, variable de contexto `field` (el campo `business_types` ya ligado).

- [ ] **Paso 1: escribir las pruebas que fallan** en `apps/users/test_registration.py`. `class RegistrationTests(TenantTestCase)` con `setUp` que llama a `super().setUp()` y `self.client.logout()`. `data(**fields)` arma un envío válido (`organization_name`, `rfc='LUPA800101AB1'`, `razon_social`, `regimen_fiscal='612'`, `codigo_postal='01000'`, `branch_name`, `username='lupita'`, `email`, `first_name`, `last_name`, `password1`, `password2`, `business_types=['ferreteria']`); `register(**fields)` hace el POST a `reverse('register')`.
  - `test_one_business_type_creates_the_organization_with_its_categories`: redirige a `reverse('dashboard')`; la organización con ese RFC tiene `business_types == ['ferreteria']`; `dict(Category.objects.filter(organization=org).values_list('name', 'default_unit')) == dict(PROFILES['ferreteria'].categories)`; el usuario queda como `admin_central` de esa organización.
  - `test_several_business_types_are_saved_in_catalog_order_and_unite_their_categories`: envía `['cremeria', 'abarrotes']`; se guarda `['abarrotes', 'cremeria']`; el número de categorías es `len(merge(['abarrotes', 'cremeria']).categories)`.
  - `test_missing_or_unknown_business_types_are_form_errors_and_create_nothing` (Review Focus 1): con `subTest` para `[]`, `['inventada']`, `['ferreteria', 'inventada']`: respuesta 200, `'business_types'` en los errores del formulario, y no existen la organización con ese RFC, el usuario `lupita` ni sus categorías.
  - `test_general_next_to_others_is_dropped`: `['general', 'cremeria']` guarda `['cremeria']`. `test_general_alone_is_valid_and_creates_no_categories`. `test_repeated_values_are_stored_once`: `['cremeria', 'cremeria']` guarda `['cremeria']`.
  - `test_failure_applying_profiles_leaves_nothing_behind` (Review Focus 5): con `mock.patch('core.views.apply_profiles', side_effect=RuntimeError('boom'))` la respuesta es 200 con el mensaje «Ocurrió un error al crear tu cuenta» y no existen la organización, la sucursal «Sucursal Principal» de esa organización, el usuario ni la membresía.
  - `test_registered_rfc_creates_nothing_and_keeps_the_warning` (Review Focus 5): con `rfc=self.org.rfc`, 200, mensaje de advertencia que contiene «ya está registrada», y siguen siendo 1 organización y los mismos usuarios y categorías de antes.
  - `test_form_keeps_its_contract_and_shows_one_chip_per_business_type`: GET; están los ids `id_organization_name`, `id_rfc`, `id_razon_social`, `id_regimen_fiscal`, `id_codigo_postal`, `id_branch_name`, `id_username`, `id_email`, `id_first_name`, `id_last_name`, `id_password1`, `id_password2`, `csrfmiddlewaretoken`, la leyenda «Giros de tu negocio», y exactamente 12 `<input type="checkbox" name="business_types"`.
  - `test_selection_is_kept_after_an_error`: con `password2` distinto y `['cremeria']`, el `<input>` de valor `cremeria` lleva `checked` y el de `ferreteria` no.
- [ ] **Paso 2: ver que fallan.** `$PY manage.py test apps.users.test_registration --settings=config.settings_test --noinput`. Esperado: fallan (no existe el campo; el formulario no pide giros).
- [ ] **Paso 3: formularios** según Interfaces.
- [ ] **Paso 4: vista `register`** en `core/views.py`. Importar `apply_profiles` a nivel de módulo (para que la prueba pueda sustituirlo). Dentro del `try`, envolver la creación de organización (con `business_types=form.cleaned_data['business_types']`), sucursal, usuario, membresía y `apply_profiles(org, form.cleaned_data['business_types'])` en `with transaction.atomic():`; `login`, el mensaje de bienvenida y el redirect quedan fuera del bloque. El resto de la vista (rama del RFC existente, mensajes de error) no cambia.
- [ ] **Paso 5: plantilla.** Crear `partials/giro_chips.html`: un `<fieldset>` con la leyenda (`field.label`), la ayuda «Te prepara categorías, unidades y presentaciones. Lo puedes cambiar después.», y por cada `choice` de `field` un `<label for="{{ choice.id_for_label }}">` con `{{ choice.tag }}` y el texto como ficha: `inline-flex min-h-11 cursor-pointer items-center rounded-full border border-line bg-white px-4 text-sm font-semibold text-ink hover:bg-gray-50 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-600 has-[:checked]:text-white has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-600 has-[:focus-visible]:ring-offset-2`, más los errores del campo en un `<p class="alert alert-error mt-2">`. En `register.html`, `{% include 'partials/giro_chips.html' with field=form.business_types %}` en un `div md:col-span-2` justo después del nombre de la empresa. No se tocan los demás campos.
- [ ] **Paso 6: CSS.** `npm run build:css`; correr `apps.users.test_css` (el guard de CSS al día). Esperado: OK.
- [ ] **Paso 7: ver que pasan** `apps.users` completo y `apps.inventory.test_profiles`. Esperado: OK.
- [ ] **Paso 8: commit.** `git add apps/users core templates static/css/tailwind.css && git commit -m "registro: elección de giros y categorías iniciales"`

### Tarea 4: Pantalla «Giros del negocio»

**Archivos:**
- Modificar: `apps/users/views.py`, `apps/users/urls.py`, `templates/partials/rail.html`
- Crear: `templates/users/business_types.html`, `apps/users/test_business_types.py`

**Interfaces:**
- Consume: `BusinessTypesForm`, `partials/giro_chips.html` (tarea 3), `apply_profiles` (tarea 2).
- Produce: vista `business_types_edit(request)` con nombre de URL `users:business_types` en `giros/` (`/users/giros/`), decorada `@login_required @tenant_required @permission_required('users_manage')`.

- [ ] **Paso 1: escribir las pruebas que fallan** en `apps/users/test_business_types.py` (`TenantTestCase`; `url = reverse('users:business_types')`).
  - `test_admin_sees_the_current_business_types_checked`: con `business_types=['cremeria']`, GET 200, la casilla `cremeria` va `checked` y `ferreteria` no.
  - `test_adding_a_business_type_creates_missing_categories_and_says_which`: POST `['abarrotes', 'cremeria']` redirige a la misma URL; la organización guarda `['abarrotes', 'cremeria']`; existen sus categorías; el mensaje contiene «Se agregaron» y «Quesos».
  - `test_saving_again_says_there_are_no_new_categories`: mensaje «No hubo categorías nuevas».
  - `test_removing_a_business_type_deletes_nothing`: tras aplicar cremería, POST `['abarrotes']`; «Quesos» sigue, `self.product` sigue, la organización guarda `['abarrotes']`.
  - `test_empty_or_unknown_selection_is_rejected_and_keeps_the_current_ones` (Review Focus 2): POST `[]` y `['inventada']` dan 200 y la lista de giros no cambia.
  - `test_only_central_admins_can_use_it`: con `branch_manager` y `employee` (`make_user`), GET y POST redirigen a `reverse('dashboard')`, no cambian los giros y no crean categorías. Sin sesión, GET redirige a `login`.
  - `test_cannot_touch_another_organization`: otra organización con `['general']` no cambia cuando el admin guarda.
  - `test_rail_link_is_only_for_central_admins`: en `reverse('inventory:product_list')` el enlace a la pantalla aparece para el admin y no para `employee`.
- [ ] **Paso 2: ver que fallan.** `$PY manage.py test apps.users.test_business_types --settings=config.settings_test --noinput`. Esperado: `NoReverseMatch` para `users:business_types`.
- [ ] **Paso 3: vista y URL.** GET: formulario con `initial={'business_types': request.organization.business_types}`. POST válido: `with transaction.atomic()` guardar `organization.business_types` (`save(update_fields=['business_types', 'updated_at'])`) y `created = apply_profiles(...)`; mensaje de éxito «Se agregaron N categorías: A, B.» (en singular «Se agregó 1 categoría: A.») o «No hubo categorías nuevas.»; redirigir a la misma URL. POST inválido: vuelve a mostrar el formulario con 200 sin guardar nada.
- [ ] **Paso 4: plantilla y enlace.** `users/business_types.html` extiende `base.html` con `.card`, el parcial de fichas, la nota «Quitar un giro no borra nada: tus categorías, productos y presentaciones se quedan igual.» y un botón `btn btn-primary` «Guardar giros». En `rail.html`, dentro del bloque `can.users_manage` y después de Sucursales, un enlace `menu-link` «Giros del negocio» con el ícono `#i-box`, `data-skeleton="formulario"` y `aria-current` cuando `view_name == 'users:business_types'`.
- [ ] **Paso 5: CSS** si se usó alguna clase nueva (`npm run build:css`, `apps.users.test_css`).
- [ ] **Paso 6: ver que pasan** `apps.users` completo. Esperado: OK (incluidas las pruebas de la barra lateral de `test_shell.py`).
- [ ] **Paso 7: commit.** `git add apps/users templates static/css/tailwind.css && git commit -m "pantalla para cambiar los giros del negocio"`

### Tarea 5: Formulario de producto con el perfil del negocio

**Archivos:**
- Modificar: `apps/inventory/forms.py`, `apps/inventory/views.py`, `templates/inventory/product_form.html`
- Crear: `static/js/pn-unit-suggest.js`, `tests/js/unit_suggest.test.js`, `apps/inventory/test_profile_form.py`

**Interfaces:**
- Consume: `merge`, `ordered_unit_choices` (tarea 1), `Category.default_unit` (tarea 2).
- Produce: `ProductForm` con unidades ordenadas por giro, opciones de categoría con `data-unit`, `<form id="product-form" data-suggest-unit>` solo al crear, `<datalist id="presentation-names">`, y `unitToSuggest({categoryUnit, touched, available}) -> string | null` exportado por `static/js/pn-unit-suggest.js`.

- [ ] **Paso 1: escribir las pruebas que fallan.**
  - `tests/js/unit_suggest.test.js` (`node:test`, `require('../../static/js/pn-unit-suggest.js')`): sugiere la unidad de la categoría cuando `touched` es falso y la unidad está en `available`; devuelve `null` si `touched` es verdadero, si la categoría no tiene unidad (`''` o `undefined`) o si esa unidad no está disponible.
  - `apps/inventory/test_profile_form.py`, con `ProductPostMixin` (de `.tests`) y `TenantTestCase`; ayudante `unit_groups(html)` que lee de `id="id_base_unit"` los `<optgroup label>` y los `value` de cada `<option>`.
    - `test_general_organization_sees_the_units_exactly_as_before`: los códigos coinciden con `[c for c, _ in UNIT_CHOICES]` y no hay `<optgroup`.
    - `test_ferreteria_shows_its_units_first_in_two_groups`: etiquetas `['Para tu negocio', 'Todas']`, primer grupo `['pza', 'm', 'L', 'kg', 'rollo', 'juego', 'caja']`, y entre los dos grupos están todas las unidades una sola vez.
    - `test_a_unit_outside_the_featured_group_is_accepted`: con ferretería, `self.create(base_unit='m3')` redirige y el producto queda en `m3`.
    - `test_locked_product_still_offers_only_its_unit`: ferretería, producto con existencias (`self.product`), la edición ofrece una sola opción.
    - `test_unknown_stored_key_does_not_break_the_page` (Review Focus 3): `business_types=['inventada']`, GET de alta y de edición dan 200 y las unidades salen como antes.
    - `test_new_product_page_carries_each_category_suggested_unit`: categoría «Quesos» con `kg` y «Sin sugerencia» sin unidad; `<option value="\d+" data-unit="kg">Quesos</option>` presente y `<option value="\d+">Sin sugerencia</option>` sin `data-unit`.
    - `test_only_the_new_product_page_arms_the_suggestion`: `data-suggest-unit` está en el alta y no en la edición.
    - `test_presentation_names_come_from_the_business_types`: general: el `datalist` tiene solo «Caja» y «Paquete»; con ferretería incluye «Cubeta» y «Galón»; el campo de nombre de presentación lleva `list="presentation-names"`.
- [ ] **Paso 2: ver que fallan.** `node --test tests/js/unit_suggest.test.js` (esperado: no encuentra el módulo) y `$PY manage.py test apps.inventory.test_profile_form --settings=config.settings_test --noinput` (esperado: fallan).
- [ ] **Paso 3: `ProductForm`.** En `__init__`, con organización, `self.fields['base_unit'].choices = ordered_unit_choices(organization.business_types)` antes del bloqueo por inventario (que sigue igual). Un `Select` propio para `category` (`CategorySelect`) cuyo `create_option` agrega `data-unit` según un diccionario `{pk: default_unit}` que se asigna por formulario en `__init__` (el valor puede ser un `ModelChoiceIteratorValue`: usar `getattr(value, 'value', value)`); solo las categorías con unidad llevan el atributo. En `PresentationForm.Meta.widgets['name']` agregar `'list': 'presentation-names'`.
- [ ] **Paso 4: vista.** En `_product_page` agregar al contexto `presentation_names = merge(request.organization.business_types).presentations`.
- [ ] **Paso 5: `static/js/pn-unit-suggest.js`.** `unitToSuggest` puro y exportado con `module.exports` cuando existe `module`; en el navegador, `bind(document)`: si hay `[data-suggest-unit]`, marca `touched = true` cuando la persona cambia `#id_base_unit`, y al cambiar `#id_category` asigna a `#id_base_unit` el resultado de `unitToSuggest` (`categoryUnit` sale del `data-unit` de la opción elegida, `available` de las opciones del selector). Asignar `value` por código no marca `touched`.
- [ ] **Paso 6: plantilla.** En `product_form.html`: `{% load static %}`; `data-suggest-unit` en el `<form id="product-form">` solo `{% if not editing %}`; `<datalist id="presentation-names">` con `{% for name in presentation_names %}<option value="{{ name }}">`; `<script src="{% static 'js/pn-unit-suggest.js' %}"></script>`.
- [ ] **Paso 7: ver que pasan.** `node --test tests/js/unit_suggest.test.js tests/js/pn_ui.test.js` y `$PY manage.py test apps.inventory --settings=config.settings_test --noinput`. Esperado: todas OK (las pruebas de producto existentes siguen pasando).
- [ ] **Paso 8: commit.** `git add apps/inventory static/js/pn-unit-suggest.js tests/js/unit_suggest.test.js templates/inventory && git commit -m "formulario de producto: unidades, sugerencia y presentaciones según el giro"`

---

## Verificación final y cierre

- [ ] **Suite completa:** `$PY manage.py test apps --settings=config.settings_test --noinput`. Esperado: exit 0, sin fallas.
- [ ] **JavaScript:** `node --test tests/js/pn_ui.test.js tests/js/unit_suggest.test.js` y `node --check static/js/pn-unit-suggest.js`. Esperado: todas pasan.
- [ ] **Migraciones:** `$PY manage.py makemigrations --check --dry-run --settings=config.settings_test`. Esperado: «No changes detected».
- [ ] **CSS al día:** `npm run build:css` no cambia nada respecto a lo comiteado (ignorando CRLF).
- [ ] **Recorrido en el navegador** con el servidor de recorrido (ajustes `walk_settings` copiados del worktree hermano `rediseno-fase-1a/.superpowers/sdd/w/`, que usan SQLite desechable; nunca la base del `.env`), a 375 px y a 1280 px:
  - Registro: las fichas se acomodan en varias líneas, se marcan con Espacio, el foco se ve, el texto blanco sobre ficha marcada se lee; registrar con dos giros lleva al tablero.
  - «Más» muestra «Giros del negocio» solo al administrador central; agregar un giro avisa qué categorías se agregaron; guardar de nuevo avisa que no hubo nuevas.
  - Producto nuevo: «Para tu negocio» y «Todas» en el selector; elegir «Quesos» pone kg; si antes se cambió la unidad a mano, no se pisa; el alta con categoría nueva por el modal no rompe nada; en edición no se sugiere nada; el campo de presentación ofrece nombres.
  - Organización existente (sin giros): el formulario de producto se ve igual que antes.
- [ ] **Cierre:** actualizar `memory-bank/activeContext.md` y `progress.md` de la carpeta del usuario; revisión final de toda la rama (con subagente si hay herramienta, si no autorrevisión declarada); `superpowers:finishing-a-development-branch` presenta las opciones y el usuario decide. Sin merge ni push por cuenta propia.

## Autorrevisión del plan

- **Cobertura del diseño.** Criterio 1 y 2 en tarea 3 (primera y segunda prueba); 3 en tarea 3 (tercera, cuarta y quinta); 4 en tarea 3 (falla de `apply_profiles`); 5 en tarea 2; 6 y 7 en tarea 4; 8 en tarea 5 (primera prueba y las de producto ya existentes); 9 en tarea 5 (segunda); 10 en tarea 5 (`data-unit`, `data-suggest-unit` y las pruebas de Node); 11 en tarea 1; 12 en tarea 3 (contrato del formulario y RFC repetido). Falta de cobertura: ninguna.
- **Consistencia de nombres.** `merge`, `normalize_name`, `ordered_unit_choices`, `apply_profiles`, `BUSINESS_CHOICES`, `PROFILES`, `business_types`, `default_unit`, `BusinessTypesForm`, `partials/giro_chips.html` y `users:business_types` se definen en una tarea y se usan con el mismo nombre en las siguientes.
- **Lo que el diseño pide y el plan decide distinto:** las tres decisiones de arriba.
