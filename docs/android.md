# Publicar ProcessNova en Google Play

La app de Android es el mismo sitio web dentro de una envoltura. Lo que cambies en el sitio llega solo a los teléfonos. Solo publicas otra versión en la tienda si cambia la app misma (nombre, icono, permisos o acceso a aparatos) o si Google pide actualizarla.

## Antes de empezar: dos cosas que quedan fijas

- **Identificador del paquete:** `com.axtarget.processnova`. Una vez publicada la app, no se puede cambiar.
- **Dirección del sitio:** hoy es `https://processnovacore.onrender.com`. Queda escrita dentro de la app.

**Recomendación: compra y pon un dominio propio antes de publicar** (por ejemplo, uno de ProcessNova). La dirección `onrender.com` es de Render: si te mudas a AWS, la pierdes. Con un dominio tuyo te mudas y la app no se entera. Cambiar de dirección después obliga a publicar otra versión de la app, a mantener la dirección vieja mientras los teléfonos se actualizan y a reinstalar la app en las computadoras.

Si te mudas a AWS, crea ahí la variable `APP_VERSION` con un valor que cambie en cada publicación (por ejemplo, el identificador del commit): sin ella, las cajas abiertas no se enteran de que hay versión nueva.

## Qué necesitas

- Una cuenta de Google para desarrolladores: 25 USD, un solo pago.
- Si la cuenta es personal y nueva: una prueba cerrada con 12 personas durante 14 días antes de poder publicar.
- Un teléfono Android para probar.
- Un lugar seguro, fuera de este proyecto, para la llave de firma.

## Resuelve esto antes de mandar la app a revisión

Son reglas de Google que pueden hacer que rechace la app. Confírmalas en la ayuda de Play Console, porque cambian.

1. **Cobro de la mensualidad.** Google exige su propio sistema de cobro para suscripciones de programas usados dentro de la app, con algunas excepciones. Hoy ProcessNova cobra con pey.mx en la pantalla del plan. Revisa esta regla antes de publicar y, si hace falta, pide que dentro de la app de Android se oculte el cobro y cualquier enlace o invitación a pagar por fuera.
2. **Borrar la cuenta.** Como el sitio permite crear cuentas, Google pide ofrecer cómo borrarlas, desde la app y desde una página web. ProcessNova ya lo ofrece en **Mi perfil → Eliminar mi cuenta** y en la página https://processnovacore.onrender.com/eliminar-cuenta/ (es la dirección que se pone en Play Console).
3. **Cuenta para el revisor.** La app pide entrar: dale a Google un usuario y contraseña de prueba, de una empresa de ejemplo, sin datos reales.
4. **Datos y privacidad.** Te pedirán la dirección de tu aviso de privacidad (`/privacidad/` en tu sitio) y declarar qué datos recoge la app.

## Pasos

### 1. Preparar el sitio

Si vas a usar dominio propio (en los ejemplos, `midominio.mx`), haz primero los puntos 1 a 6:

1. En el panel de Render, entra al servicio y agrega el dominio personalizado.
2. Render te muestra los registros DNS que debes crear. Créalos donde compraste el dominio y espera a que Render lo marque como verificado.
3. En las variables de entorno del servicio, agrega al final de `ALLOWED_HOSTS` una coma y el dominio, **sin espacios y sin `https://`**: `processnovacore.onrender.com,midominio.mx`.
4. Agrega al final de `CSRF_TRUSTED_ORIGINS`, separado por coma, `https://midominio.mx`. Si la variable no existe, créala con ese valor.
5. Pon `SITE_URL` y `PUBLIC_BASE_URL` en `https://midominio.mx`, sin diagonal al final. Guarda, espera a que reinicie y comprueba que puedes iniciar sesión en `https://midominio.mx`.
6. Si tienes activado «Entrar con Google», agrega `https://midominio.mx/google/callback/` a los URI de redireccionamiento autorizados de tu cliente en Google Cloud.
7. Publica en el sitio la versión que trae este documento.

### 2. Generar el paquete

1. Entra a <https://www.pwabuilder.com> y escribe la dirección de tu sitio.
2. Elige generar el paquete para Android (Google Play).
3. En las opciones, pon como identificador del paquete `com.axtarget.processnova`. Revisa que la dirección sea la definitiva.
4. Deja que PWABuilder cree una llave de firma nueva.
5. Descarga el archivo comprimido. **No lo descomprimas ni lo guardes dentro de la carpeta del proyecto.**

### 3. Guardar la llave

1. Del archivo descargado, guarda `signing.keystore` y `signing-key-info.txt` (tiene las contraseñas).
2. Haz dos copias en lugares seguros, por ejemplo tu administrador de contraseñas y una memoria.
3. **Nunca los copies a la carpeta del proyecto, ni los subas a GitHub, ni los mandes por chat.** Sin ellos te costará mucho publicar actualizaciones.
4. Cuando las dos copias existan y se puedan abrir, borra de Descargas el archivo comprimido y lo que hayas descomprimido, menos lo que todavía vayas a usar (`.aab` y `assetlinks.json`, que no llevan la llave).

### 4. Subir la app a Play Console

1. Abre <https://play.google.com/console>, paga la cuenta y completa la verificación que pida.
2. Crea la app.
3. Crea una prueba cerrada y sube el archivo `.aab` del paquete.

### 5. Enlazar la app con el sitio

Se necesitan **dos huellas SHA-256** (textos como `AB:CD:12:...`, 32 pares).

1. **La de tu llave:** abre el `assetlinks.json` que viene en el archivo de PWABuilder y copia la huella.
2. **La de Google Play:** Google vuelve a firmar la app. En Play Console, busca la sección de firma de apps (integridad de la app) y copia la huella SHA-256 del certificado de **firma de la app** (no la de subida).
3. En el panel de Render, en las variables de entorno del servicio, crea `ANDROID_CERT_SHA256` con las dos huellas separadas por una coma.
4. Si usaste otro identificador de paquete, crea también `ANDROID_PACKAGE` con ese valor. Si no, no la crees.
5. Guarda y espera a que el servicio reinicie.
6. Abre `https://TU-DOMINIO/.well-known/assetlinks.json`. Debe verse un texto con tu paquete y las dos huellas, sin pedir contraseña. Si da «no encontrado», falta la variable.

### 6. Probar en un teléfono

Instala la app desde el enlace de la prueba cerrada (no desde el `.apk` suelto) y comprueba:

1. Abre **sin la barra de direcciones** del navegador. Si aparece la barra, revisa las huellas del paso 5, borra la app e instálala de nuevo.
2. Inicia sesión, cierra la app por completo, espera más de 30 minutos y ábrela: debe entrar **sin pedir la contraseña**.
3. Reinicia el teléfono y repite la apertura.

Si pide la contraseña cada vez, no publiques todavía: repórtalo para corregirlo.

### 7. Prueba cerrada y publicación

1. Invita a 12 personas o más (con su correo de Google). Deben aceptar la invitación, instalar la app y usarla.
2. Deben seguir inscritas 14 días seguidos. Invita a algunas de más por si alguien se sale.
3. Completa todo lo que Play Console marque como pendiente: ficha de la tienda, capturas de pantalla, clasificación de contenido y seguridad de los datos.
4. Al cumplirse los 14 días, pide en Play Console el acceso a producción y publica. La revisión de Google puede tardar varios días.
