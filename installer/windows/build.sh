#!/bin/sh
# Compila el programa y arma el MSI. Requiere el SDK de .NET 8 y wixl.
set -e
cd "$(dirname "$0")/../.."
dotnet build installer/windows/app -c Release
wixl -a x64 -o static/downloads/ProcessNova.msi installer/windows/processnova.wxs
