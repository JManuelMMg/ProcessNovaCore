#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt

# Compilar Tailwind CSS (requiere Node.js en el entorno de build)
if command -v npm &> /dev/null; then
  npm ci
  npm run build:css
fi

# --clear: git guarda una copia vieja de staticfiles/ y collectstatic se salta los archivos
# que parecen más nuevos que el original. Sin vaciarla, un checkout limpio podría seguir
# sirviendo scripts viejos (por ejemplo el de ventas sin conexión del POS, que trae la
# regla de sucursal de la versión anterior).
python manage.py collectstatic --clear --no-input
python manage.py migrate --no-input
