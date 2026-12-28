"""Local HTTP behind the development Nginx gateway; never use in production."""
from .local import *  # noqa: F403

STATIC_URL = "/static/"
STATIC_ROOT = "/staticfiles"
