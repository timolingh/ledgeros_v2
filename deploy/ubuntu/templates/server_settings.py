import os
from django.core.exceptions import ImproperlyConfigured
from config.settings.production import *  # noqa: F403

if len(os.environ.get("DJANGO_SECRET_KEY", "")) < 64:
    raise ImproperlyConfigured("Provide a production Django secret key.")
DEBUG = False
ALLOWED_HOSTS = ["ledgeros.forteresources.com"]
CSRF_TRUSTED_ORIGINS = ["https://ledgeros.forteresources.com"]
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
STATIC_URL = "/static/"
STATIC_ROOT = "/staticfiles"
