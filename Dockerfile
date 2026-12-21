FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Archivos estáticos: se recopilan al construir la imagen. La copia de staticfiles/ que guarda
# git no se confía: está vieja y le faltan scripts (caja, compras, clientes). Los valores de
# este paso son solo para que Django arranque: collectstatic no usa la base ni la clave.
RUN SECRET_KEY=solo-para-collectstatic DATABASE_URL=sqlite:////tmp/collectstatic.sqlite3 \
    python manage.py collectstatic --clear --no-input

# Las migraciones se aplican al arrancar, antes de atender. Si una falla, el contenedor no
# arranca y el despliegue no queda en línea (la versión anterior sigue atendiendo).
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --no-input && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2"]