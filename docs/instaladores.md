# Instalador de Windows y APK de Android

Los dos se descargan desde `/descargar/` y están en `static/downloads/`. Ambos abren la web:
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

## Armar el MSI
Requiere `wixl` (paquete `wixl` en Ubuntu). Sube `Version` en el `.wxs` y después, desde la raíz:

```bash
wixl -o static/downloads/ProcessNova.msi installer/windows/processnova.wxs
```

El MSI crea accesos directos que abren Microsoft Edge en una ventana propia. No está firmado:
Windows muestra una advertencia. Quitarla requiere comprar un certificado de firma de código.
