# Etapa 2: perfiles de giro y elección de giros al registrarse

Fecha: 2026-12-17. Rama de trabajo: `perfiles-de-giro` (cortada de `rediseno-fase-1a`, que ya incluye la etapa 1). Continúa la hoja de ruta de [la etapa 1](2026-11-30-unidades-venta-granel-design.md).

## Intención

ProcessNovaCore se vende a tiendas de barrio con pequeñas sucursales. Cada giro vende distinto: la frutería por kilo y manojo, la ferretería por pieza, metro y cubeta, los materiales por saco, millar y m³. La etapa 1 dejó las piezas (catálogo de unidades, unidad base por producto, presentaciones, venta por monto). Esta etapa hace que **al registrarse el cliente diga a qué se dedica y el sistema le deje listo lo que corresponde**, en vez de empezar con un catálogo vacío y todas las unidades en el mismo orden.

Una tienda real mezcla giros (abarrotes con cremería; ferretería con jarcería), por eso el negocio elige **uno o más giros**.

## Objetivos

- El formulario de registro pide «Giros de tu negocio»: uno o más de los 11 giros, u «Otro / general».
- La organización guarda la lista de giros y el administrador central la puede cambiar después.
- Cada giro tiene un perfil definido en código que aporta: categorías iniciales (cada una con una unidad sugerida), unidades destacadas y nombres de presentaciones sugeridos.
- Con varios giros, los perfiles se **suman** sin repetir.
- En el producto nuevo, elegir una categoría preselecciona su unidad sugerida, y el selector de unidad muestra primero las del negocio.
- Las organizaciones que ya existen no cambian en nada.

## No objetivos

Productos de ejemplo; funciones propias de un giro (caducidades de farmacia, báscula, lotes: etapa 6); permisos o roles por giro; cambiar el catálogo de unidades; un editor de perfiles para el cliente; plantillas de ticket por giro.

## Anti-objetivos (sería un fracaso aunque funcione)

- Que el registro tenga más pasos que hoy: es un campo más, con casillas visibles de una vez.
- Que una organización existente vea categorías nuevas, unidades reordenadas o datos distintos tras desplegar.
- Que agregar un giro cree categorías duplicadas, renombre las que el cliente ya tiene o pise la unidad que el cliente ya eligió.
- Que quitar un giro borre categorías o productos.
- Que la unidad sugerida cambie la unidad de un producto que el usuario ya está capturando o editando.

## Restricciones

- Monolito Django, plantillas del servidor, JavaScript sin framework.
- `build.sh` ejecuta `migrate` en cada despliegue de Render sobre datos reales: las dos migraciones son solo de agregar columnas con valor por defecto, sin tocar filas existentes más que dándoles ese valor.
- Pruebas con `config.settings_test` y `manage.py test apps`; nunca contra la base del `.env`.
- Textos en español; el formulario usa los componentes del rediseño (`.field`, `.btn`, `.pill`, `.card`, `.alert`).

## Enfoques

| | Enfoque | A favor | En contra |
|---|---|---|---|
| **A** | **Perfiles en código; la organización guarda la lista de giros** | Un solo campo nuevo; agregar un giro es editar un archivo; se conoce el giro para las etapas 4 a 6 | Un giro nuevo se agrega con un despliegue |
| B | Perfiles en tablas editables desde el panel | Giros nuevos sin desplegar | Más tablas, migraciones y datos iniciales sobre la base real; demasiado para 11 giros |
| C | Aplicar una vez y no guardar nada | Lo más rápido | No se sabe el giro después ni se puede agregar uno |

**Elegido por el usuario: A** (2026-12-17), con varios giros por negocio.

## Diseño

### Giros y perfiles (`apps/inventory/profiles.py`)

Claves estables sin acentos: `abarrotes`, `ferreteria`, `cremeria`, `fruteria`, `carniceria`, `papeleria`, `farmacia`, `materias_primas`, `jarceria`, `refaccionaria`, `materiales` y `general` («Otro / general»).

Cada perfil es un objeto inmutable con: `key`, `label`, `categories` (pares nombre y unidad sugerida), `featured_units` (códigos del catálogo, en orden) y `presentations` (nombres sugeridos). Funciones:

- `merge(keys) -> MergedProfile`: une los perfiles **en el orden del catálogo** (las casillas llegan al servidor en el orden de la página, no en el de clic). Categorías sin repetir por nombre (sin distinguir mayúsculas ni acentos; si un nombre aparece en dos giros gana el primero de la lista); unidades destacadas sin repetir; presentaciones sin repetir.
- `ordered_unit_choices(keys)`: las `UNIT_CHOICES` con las destacadas primero y el resto en su orden de siempre. Para `general` o una lista vacía devuelve las opciones tal como están hoy.
- `apply_profiles(organization, keys) -> list[Category]`: crea las categorías del perfil que **faltan** (comparando sin mayúsculas ni acentos), con su `default_unit`. No modifica ni borra las que existen. Es idempotente. Devuelve las creadas.

### Contenido de los perfiles (para revisar y corregir)

Formato: Categoría *(unidad sugerida)*. Las categorías van planas (sin jerarquía).

| Giro | Categorías | Unidades destacadas | Presentaciones sugeridas |
|---|---|---|---|
| Abarrotes | Abarrotes secos *(pza)*, Bebidas *(pza)*, Botanas y dulces *(pza)*, Enlatados y conservas *(pza)*, Granos y semillas *(kg)*, Aceites *(L)*, Limpieza del hogar *(pza)*, Cuidado personal *(pza)* | pza, kg, L, paquete, caja | Caja, Paquete, Reja, Cartón |
| Ferretería / tlapalería | Herramienta manual *(pza)*, Herramienta eléctrica *(pza)*, Tornillería y fijación *(pza)*, Plomería *(pza)*, Material eléctrico *(pza)*, Cable y cordón *(m)*, Pinturas y solventes *(L)*, Cerrajería *(pza)*, Adhesivos y selladores *(pza)* | pza, m, L, kg, rollo, juego, caja | Caja, Ciento, Rollo, Galón, Cubeta |
| Cremería | Quesos *(kg)*, Crema y mantequilla *(kg)*, Leche y yogurt *(L)*, Embutidos frescos *(kg)*, Huevo *(kg)* | kg, pza, L, paquete | Paquete, Cartón, Charola, Medio kilo |
| Frutería / verdulería | Frutas *(kg)*, Verduras *(kg)*, Chiles y hierbas *(manojo)*, Frutos secos y semillas *(kg)* | kg, manojo, pza, bolsa, caja | Caja, Bolsa, Costal, Charola, Reja |
| Carnicería | Res *(kg)*, Cerdo *(kg)*, Pollo *(kg)*, Pescados y mariscos *(kg)*, Chorizo y longaniza *(kg)*, Menudencias *(kg)* | kg, pza, paquete | Paquete, Charola, Medio kilo |
| Papelería / mercería | Escolar *(pza)*, Oficina *(pza)*, Papel y cartón *(pza)*, Arte y manualidades *(pza)*, Telas y listones *(m)*, Hilos y botones *(pza)* | pza, m, paquete, rollo, juego, caja, par | Paquete, Caja, Rollo, Juego |
| Farmacia | Medicamentos *(caja)*, Material de curación *(pza)*, Vitaminas y suplementos *(pza)*, Higiene y cuidado personal *(pza)*, Bebé *(pza)*, Perfumería *(pza)* | pza, caja, paquete | Caja, Blíster, Frasco |
| Materias primas | Harinas y féculas *(kg)*, Azúcares y endulzantes *(kg)*, Chocolates y coberturas *(kg)*, Especias y condimentos *(kg)*, Aditivos y colorantes *(kg)*, Aceites y grasas *(L)*, Empaques y desechables *(pza)* | kg, L, saco, bolsa, pza | Saco, Bolsa, Cubeta, Garrafa |
| Jarcería | Escobas y trapeadores *(pza)*, Cubetas y botes *(pza)*, Limpiadores *(L)*, Desechables *(paquete)*, Cuerdas y mecates *(m)*, Hogar y cocina *(pza)* | pza, paquete, L, kg, m | Docena, Ciento, Paquete, Caja, Galón, Garrafa |
| Refaccionaria | Aceites y lubricantes *(L)*, Filtros *(pza)*, Frenos *(juego)*, Encendido y bujías *(pza)*, Suspensión y dirección *(pza)*, Baterías *(pza)*, Líquidos y aditivos *(L)*, Eléctrico y focos *(pza)*, Accesorios *(pza)* | pza, juego, par, L, caja | Caja, Juego, Cubeta, Garrafa |
| Materiales de construcción | Cemento, cal y yeso *(saco)*, Varilla y alambrón *(pza)*, Arena y grava *(m3)*, Block y tabique *(pza)*, Tubería y conexiones *(pza)*, Pintura e impermeabilizante *(L)*, Tablaroca y plafón *(pza)*, Malla y herrería *(m)* | saco, pza, m3, m, kg, rollo | Tonelada, Millar, Ciento, Cubeta, Rollo |
| Otro / general | ninguna | ninguna (orden de hoy) | Caja, Paquete |

Todas las unidades sugeridas y destacadas deben existir en `UNITS`; una prueba lo exige.

### Modelo de datos

- `Organization.business_types`: `JSONField` con la lista de claves, por defecto `['general']` (función, no lista compartida). Las organizaciones existentes quedan en `['general']`. Funciona igual en SQLite y PostgreSQL.
- `Category.default_unit`: `CharField(max_length=10, choices=UNIT_CHOICES, blank=True, default='')`. Vacío significa que no hay sugerencia. Aparece en el formulario de categoría como «Unidad sugerida (opcional)».
- Dos migraciones aditivas (una por app). No hay migración de datos.

### Registro (`OrganizationRegistrationForm` y `register`)

- Campo `business_types`: casillas múltiples (`MultipleChoiceField` con `CheckboxSelectMultiple`), debajo de «Nombre de la empresa», dibujado como fichas seleccionables. Ayuda: «Te prepara categorías, unidades y presentaciones. Lo puedes cambiar después.»
- Obligatorio: al menos una opción. Una clave que no exista es un error del formulario.
- Si llega `general` junto con otros giros, se descarta `general` sin error.
- La vista guarda la lista en `Organization.business_types` y llama a `apply_profiles` **dentro de la misma transacción** que crea la organización, la sucursal y el usuario. Si algo falla, no queda nada creado y se muestra el mensaje de error que ya existe.

### Pantalla «Giros del negocio» (nueva, solo administrador central)

- Ruta `users:business_types` (`/users/giros/`), permiso `users_manage` (solo `admin_central`, como Equipo y Sucursales). Enlace en el panel «Más», junto a Sucursales.
- Muestra las mismas fichas que el registro, con los giros actuales marcados, y guarda. Al guardar, `apply_profiles` agrega las categorías que falten y un aviso dice cuáles se agregaron («Se agregaron 5 categorías: …» o «No hubo categorías nuevas»).
- Quitar un giro solo cambia la lista: no borra categorías, productos ni presentaciones.
- Solo opera sobre la organización de quien la usa.

### Formulario de producto

- El selector de unidad usa `ordered_unit_choices` con las unidades destacadas del negocio primero, bajo un encabezado «Para tu negocio» y el resto bajo «Todas». Si el producto tiene inventario y la unidad está bloqueada (regla de la etapa 1), no cambia nada.
- Solo en producto **nuevo**: al elegir una categoría con unidad sugerida, se preselecciona esa unidad **mientras el usuario no haya tocado el selector de unidad**. Nunca en edición. Los datos de las sugerencias salen del servidor (atributo `data-unit` por opción de categoría); no hay llamadas extra.
- El campo «Nombre» de las presentaciones ofrece como sugerencias (`<datalist>`) los nombres de presentaciones del negocio. El factor, el precio y el código siguen siendo manuales y la sugerencia no los rellena.

### Organizaciones existentes

`['general']`: sin categorías nuevas, selector de unidad en el orden actual, sin sugerencias de unidad, y las sugerencias de presentación son solo «Caja» y «Paquete». Si quieren, el administrador puede elegir giros después.

## Pruebas de aceptación

1. Registrar con un giro crea la organización con `business_types=['ferreteria']` y todas las categorías de ese giro con su unidad sugerida.
2. Registrar con abarrotes y cremería crea la unión de categorías, sin repetir, y la organización guarda ambos giros en el orden del catálogo.
3. Registrar sin ningún giro, con una clave inventada o con `general` más otros: lo primero y lo segundo dan error de formulario y **no crean nada**; lo tercero guarda solo los otros giros.
4. Si `apply_profiles` falla durante el registro, no queda organización, sucursal ni usuario.
5. `apply_profiles` es idempotente y no crea una categoría que el cliente ya tiene con otro uso de mayúsculas o acentos; tampoco cambia su `default_unit`.
6. Agregar un giro en la pantalla crea solo las categorías faltantes y avisa cuáles; quitar un giro no borra nada.
7. La pantalla solo la abren y guardan administradores centrales de esa organización; un encargado y un empleado no la ven en «Más» ni entran por URL; una organización no cambia los giros de otra.
8. Una organización existente (`general`) ve el selector de unidad en el orden de hoy, y un producto existente se guarda igual que antes.
9. Con giros de ferretería, el selector de unidad muestra primero pza, m, L, kg, rollo, juego, caja.
10. En producto nuevo, elegir «Quesos» preselecciona kg; si el usuario ya cambió la unidad, no se pisa; en edición no se preselecciona nada.
11. Cada unidad de cada perfil existe en `UNITS`, y los nombres de categoría de un mismo perfil no se repiten.
12. El formulario de registro conserva los campos, nombres, ids y token que tiene hoy, y el flujo de «RFC ya registrado» sigue igual.

## Queda a criterio del constructor

El ícono del enlace en «Más» (nuevo o reutilizado); cómo se dibujan las fichas (siempre con el estilo del rediseño y con foco visible); el texto exacto de los avisos; el JavaScript mínimo de la preselección de unidad; si la lista de claves se valida también en el modelo; dónde se guardan las pruebas del perfil.

## Decisiones del constructor (para que el usuario las revise)

1. Claves de giro sin acentos y `general` para «Otro».
2. Categorías planas, sin jerarquía, y sin productos de ejemplo.
3. Si un nombre de categoría aparece en dos giros, gana el del giro que aparece primero en la lista de giros.
4. `general` junto con otros giros se descarta sin error.
5. La pantalla de giros usa el permiso `users_manage`.
6. La unidad sugerida pertenece a la **categoría**, no al negocio, porque con varios giros no hay una unidad única.
7. Las presentaciones sugeridas son solo nombres: el factor depende del producto.
8. Quitar un giro nunca borra nada.
