# Portada nueva

Fecha: 2026-12-17. Estado: **aprobado por el usuario el 2026-12-17** sobre la maqueta `2026-12-17-portada-maqueta.html` (misma carpeta, sin versionar).

## Intención

Que el dueño de una tienda pequeña con sucursales entienda en segundos que aquí se vende como en su mostrador, y que lo que lea sea cierto hoy. El usuario pidió diseño y colores nuevos para la pantalla inicial y aprobó empezar por ella.

## Metas

- Colores y tipografía del rediseño del sistema (turquesa y pizarra, fuente del sistema, sin fuentes ni scripts de otros dominios).
- Sin animación de bienvenida.
- Una demostración que se pueda tocar: venta por monto («$20 de huevo» son 0.476 kg).
- Captura real de la caja nueva, giros, módulos con lo que sí hacen y lo pendiente marcado «Próximamente», precios, contacto y mapa.
- Se ve y se usa bien a 375 px; objetivos de al menos 44 px.

## No metas y anti-metas

No se rediseña `empresa.html`, el registro, el inicio de sesión ni los módulos. A `empresa.html` solo se le quita el enlace «Impacto», que apuntaba a una sección que ya no existe. Anti-meta: prometer algo que el sistema no hace.

## Qué cambia respecto a la portada anterior

| Se quita | Por qué |
|---|---|
| Animación de bienvenida | Hace esperar |
| Estudio de mercado, ROI proyectado, TIR, encuesta | Son datos para un inversionista, no para quien compra |
| Comparativa con Odoo, SAP, Bind y Dynamics | Afirmaciones sobre terceros sin verificar |
| Testimonios | No hay cómo saber si son de clientes reales |
| «~0 % de errores», «100 % ROI» | Sin sustento |
| Timbrado fiscal, rastreo GPS, chatbot para clientes, predicciones, nómina y asistencia como hechas | Hoy no existen (el timbrado genera un UUID inventado en `apps/finance/cfdi.py`) |
| Formulario de contacto | No envía nada: no tiene destino ni nombres de campo. Se cambia por botones de WhatsApp y correo |
| Enlaces «#» del pie (demo, integraciones, aviso de privacidad, términos) | No llevan a ninguna parte |

Se conservan: el lema «Automatiza tu empresa.», precios, datos de contacto, el mapa, el registro IMPI e INDAUTOR y la línea de AxtarGet (ya sin ser antetítulo).

## Enfoques

1. **Reescribir `templates/landing.html` con su propio CSS y los colores del sistema (elegido, decisión del constructor).** Independiente del CSS compilado, no choca con la fase 2.
2. Usar el Tailwind compilado del sistema: comparte componentes, pero cada cambio recompila el mismo archivo que la fase 2 está modificando.
3. Solo recolorear la anterior: barato, pero deja el largo, las promesas y el formulario roto.

## Restricciones

Rama `portada-nueva`, que sale de `rediseno-fase-1a`: la portada anuncia la caja y los giros nuevos, así que se publica junto con ellos o después. Nada se fusiona ni se sube sin permiso. Pruebas con `manage.py test apps --settings=config.settings_test`. La política de seguridad sigue permitiendo solo el mapa.

## Supuestos por confirmar

- El 722 684 2434 recibe WhatsApp.
- Los testimonios no son de clientes reales. Si lo son, vuelven.
- Los planes conservan precio; sus listas quedan con lo que existe.

## Queda a criterio del constructor

Nombres de clases, si el CSS y el script van dentro de la plantilla o en `static/`, la resolución de la captura y las pruebas concretas (como mínimo: sin errores de consola, mapa permitido, sin promesas retiradas y la cuenta de venta por monto igual a la de la caja).

## Cambios durante la construcción (2026-12-17)

La maqueta prometía más de lo que funciona. Se abrió cada pantalla sin parámetros y se buscaron las plantillas que faltan:

- Clientes: prospectos, oportunidades y campañas dan error 500 (sin plantilla). Quedan como «Próximamente».
- Logística: el alta y el detalle de vehículos dan 500. «Vehículos» pasa a «Próximamente».
- Reportes: las pantallas de analítica dan 500. La caja promete las ventas del día, la semana y el mes, que sí muestra el panel.
- Correo: se quitó de la portada. Lee una sola cuenta del servidor para todas las empresas.

