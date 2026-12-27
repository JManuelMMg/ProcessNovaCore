# Cobro de los planes con pey.mx (link de pago + webhook)

Fecha: 2026-12-26. Estado: **pendiente de aprobación**.

## Para qué

Cobrar la mensualidad de ProcessNova a los negocios clientes y que el sistema registre solo cuándo pagaron.

## Lo que se construye y lo que no

**Sí:** una pantalla «Mi plan», un link de pago de pey por cada mensualidad, un webhook que confirma el pago y un historial de pagos.

**No, en esta etapa:**
- Cargos automáticos o recurrentes.
- Bloquear o suspender cuentas por falta de pago. Hoy ningún negocio tiene periodo pagado; bloquear los dejaría fuera.
- Factura (CFDI) de la mensualidad.
- CoDi dentro del sitio (QR o cobro al celular).
- Plan Empresarial: es por cotización, se muestra solo el contacto.

## Formas consideradas

| | Cómo | A favor | En contra |
|---|---|---|---|
| **A. Link de pago (elegida)** | El cliente paga en la página de pey y regresa | Menos código; CoDi y, con Stripe, tarjeta | Sale un momento del sitio |
| B. CoDi directo | QR o cobro al celular dentro del sitio | Todo se ve propio | Solo CoDi; más pantallas |

Elegida la A por el dueño del proyecto (2026-12-26).

## Restricciones

- Los términos (`templates/legal/terms.html`, secciones 6 y 7) exigen mostrar el total con impuestos y obtener aceptación antes de cobrar, y prohíben cargos automáticos sin consentimiento expreso.
- pey no tiene ambiente de pruebas (documentación versión 2026-10-20): se prueba con dinero real.
- La API key y el secreto del webhook viven solo en variables de entorno.
- La caja y el resto del sistema no cambian.

## Recorrido

1. El **administrador central** abre `/plan/`. Ve su plan, hasta cuándo está pagado y su historial. Los demás roles no entran.
2. Elige Básico o Profesional. Ve el total y confirma «Pagar un mes». No queda nada recurrente.
3. El sistema guarda un pago pendiente y pide a pey el link (`POST https://api.pey.mx/payment-link/create`, con `amount`, `successUrl`, `backUrl`, `clientReferenceId`; `isMultiplePayments` en falso). Si ya hay un pendiente del mismo plan y monto, reutiliza su link.
4. Se muestra el botón «Ir a pagar», un enlace normal. Así no hay que abrir la regla de seguridad que hoy impide que un formulario salga del sitio (`form-action`).
5. Al regresar, la pantalla dice «Pagado» o «Esperando confirmación». Regresar **no** activa nada.
6. pey llama al webhook y el pago se marca como pagado.

## Webhook: `POST /api/webhooks/pey`

Sin sesión ni token CSRF; la autenticidad la da la firma.

1. Verifica la firma con la librería `standardwebhooks` y `PEY_WEBHOOK_SECRET`, sobre el cuerpo sin procesar. Firma mala o secreto ausente: 400, no se toca nada.
2. Otro `type` distinto de `payment_link.status_updated`, o `status` distinto de `PAID`: 200 sin cambios.
3. Busca el pago por `paymentLinkId`. Desconocido: 200 y queda en el log.
4. Confirma con `GET /payment-link/:id` que el estado es `PAID` y el monto es el guardado. Si pey no responde: 500, para que el aviso no se dé por entregado. Si el monto no coincide: el pago queda «por revisar» y no extiende el periodo.
5. Con la fila bloqueada: si ya estaba pagado, 200 sin cambios (avisos repetidos). Si no, se marca pagado y el periodo va del día en que termina lo ya pagado (u hoy, si venció) a un mes después.

pey exige respuesta en 15 segundos; la consulta del paso 4 lleva un límite de 5.

Si un aviso se pierde, la pantalla «Mi plan» tiene «Comprobar pago», que ejecuta los pasos 4 y 5.

## Piezas

- App nueva `apps/billing`: modelo `PlanPayment` (organización, plan, monto, estado pendiente/pagado/por revisar, id y url del link, inicio y fin del periodo, fechas, quién lo creó).
- «Pagado hasta» se calcula del último pago pagado; no se duplica en `Organization`.
- Un archivo cliente de pey con la librería estándar de Python.
- Precios en un solo lugar del código.
- Historial de pagos de solo lectura en la consola de soporte (`/admin/`).
- Sin `PEY_API_KEY`, la pantalla muestra el plan y el contacto, sin botón de pago.

## Pruebas

- Automáticas, con pey simulado: firma válida e inválida, aviso repetido, monto distinto, link desconocido, pey caído, permisos por rol y que un negocio no vea pagos de otro.
- Reales: un comando `cobro_de_prueba <negocio> --monto 0.01` crea un link pequeño que recorre el mismo camino. Falta comprobar si la tarjeta acepta un monto tan bajo y quién paga la comisión.

## Publicación

- Agrega una migración y la dependencia `standardwebhooks`. Antes de subir: respaldo de Neon y confirmar en el log de Render que `migrate` terminó.
- Variables en Render: `PEY_API_KEY`, `PEY_WEBHOOK_SECRET`.
- El webhook se registra en portal.pey.mx **después** de publicar, con `https://<dominio>/api/webhooks/pey`.

## Por decidir

- IVA: se toma que $949 y $1,499 son el total a cobrar, **IVA incluido**.

## A criterio de quien construya

Nombres internos, diseño visual de «Mi plan» (siguiendo el panel actual) y textos de los mensajes.
