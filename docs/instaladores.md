# Instalador de Windows y APK de Android

Los dos se descargan desde `/descargar/` y están en `static/downloads/`. Ambos muestran el sistema en línea:
los cambios del sistema llegan solos. Solo se vuelven a armar si cambia el nombre, el icono,
los permisos o la dirección del sitio (`processnovacore.onrender.com` va escrita dentro).

## La llave del APK
Android solo actualiza una app instalada si la versión nueva va firmada con la misma llave.
Guarda `processnova.keystore` y su contraseña en dos lugares tuyos. No van en este proyecto
ni en un chat compartido. Si se pierden, cada teléfono tiene que desinstalar y volver a instalar.

## Armar el APK
Requiere JDK 17 o más, Gradle 8.11 o más y el SDK de Android 35. Sube `versionCode` en
`android/app/build.gradle` y después:

```bash
cd android
PN_KEYSTORE=/ruta/processnova.keystore PN_KEYSTORE_PASSWORD='...' gradle :app:assembleRelease
cp app/build/outputs/apk/release/app-release.apk ../static/downloads/ProcessNova.apk
```

## El programa de Windows
`installer/windows/app` es un programa propio (`ProcessNova.exe`): abre su ventana y muestra el
sistema con el motor WebView2, que ya viene en Windows 11 y en casi todos los Windows 10. No abre
el navegador y guarda su sesión aparte. Las pantallas siguen viniendo del servidor.

## Armar el MSI
Requiere el SDK de .NET 8 y `wixl`. Sube `Version` en `processnova.wxs` y en el `.csproj`, y:

```bash
sh installer/windows/build.sh
```

Ni el programa ni el MSI están firmados: Windows muestra una advertencia. Quitarla requiere
comprar un certificado de firma de código.
