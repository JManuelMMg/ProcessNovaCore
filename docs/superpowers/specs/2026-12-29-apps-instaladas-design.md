# ProcessNova instalado en PC y Android (diseño aprobado, 2026-12-29)

## Intención
Ofrecer ProcessNova en web, escritorio y Android, con actualizaciones que llegan solas
sin sacar al usuario. Solo un cambio de la app misma (icono, permisos, acceso a aparatos)
obliga a publicar otra versión en la tienda. Para qué: que la tienda no pierda ventas
ni tenga que reinstalar (interpretación aceptada).

## Qué se hace
- PC: la web instalada desde el navegador (botón «Instalar app»). Sin instalador aparte.
- Android: la misma web empaquetada para Google Play (Trusted Web Activity).
- Actualizaciones: aviso «Hay una versión nueva». Se aplica sola con el carrito vacío,
  nunca a media venta. Una caja abierta todo el día se entera sin recargar a mano.
- Sesión: en la app instalada dura hasta 30 días aunque se cierre. En el navegador
  normal queda como hoy (30 minutos sin uso o al cerrar).

## No entra
- Programas nativos aparte para PC o Android.
- Impresión Bluetooth desde Android (no se pidió).
- Vender sin conexión fuera de la caja.

## Alternativas
1. Web instalable + envoltura de Play (elegida): una sola versión que mantener.
2. Envoltorio con Capacitor/Electron: acceso a aparatos, pero instaladores que actualizar.
3. Apps nativas: otra base de código por plataforma.

## Riesgos y requisitos
- Quien tome un equipo desbloqueado con la app entra sin contraseña (aceptado).
- Google Play: 25 USD una vez; una cuenta personal nueva pide prueba cerrada con
  12 personas durante 14 días. Publicar lo hace el dueño de la cuenta.
- La llave de firma del APK no va en el repositorio.
