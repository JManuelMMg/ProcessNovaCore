"""Pruebas: SQLite y caché local, sin tocar lo que apunte el .env."""
import os

os.environ.update(DEBUG='True', DATABASE_URL='', POSTGRES_HOST='', PGHOST='', REDIS_URL='',
                  OPENROUTER_API_KEY='', NVIDIA_API_KEY='', EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='', RENDER='',
                  EMAIL_HOST='', IMAP_HOST='', IMAP_USER='', IMAP_PASSWORD='')

from .settings import *  # noqa: F401,F403,E402

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
# Las pruebas envían muchos formularios seguidos; el límite se enciende en su propia prueba.
RATELIMIT_ENABLE = False
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
