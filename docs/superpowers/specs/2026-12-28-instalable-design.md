# Versión instalable de ProcessNova

## Para qué
Que los clientes tengan ProcessNova instalado en su equipo.

## Orden acordado
1. **A. Botón «Instalar app»** (este documento).
2. **B. Programa para Windows** que abre el sistema en la nube. Diseño pendiente.
3. **C. Sistema local** que funciona sin internet. Diseño pendiente: cobro, copia del código,
   respaldos y sincronización entre sucursales.

## Opciones consideradas para instalar
- A: el navegador instala. Costo bajo; sin internet solo funciona la caja.
- B: instalador de Windows. Costo medio; sin firma, Windows muestra una advertencia.
- C: todo en la computadora del cliente. Costo y mantenimiento altos.

Se eligieron las tres, una por una.

## A: diseño
- Botón en la barra lateral y en «Menú» del celular, solo con sesión iniciada.
- Chrome, Edge y Android: abre la ventana de instalación del navegador.
- iPhone y iPad: muestra los pasos «Compartir → Agregar a inicio».
- No aparece si ya está instalada o el navegador no lo permite.
- Al instalar el service worker se guardan también los archivos que nombra la caja.
- No cambia cuentas, planes ni datos. No hay ventana que salte sola.
