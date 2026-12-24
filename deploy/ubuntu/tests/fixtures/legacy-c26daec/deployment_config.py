"""Strict, non-executable configuration for deployment scripts (standard library only)."""
from pathlib import Path
import re


def read_env(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in result:
            raise ValueError("Invalid or duplicate key in runtime.env.")
        if not value or re.search(r"[\s$'\"`\\]", value):
            raise ValueError(f"Use a nonempty, unquoted literal value for {key}.")
        result[key] = value
    return result


def validate(values):
    if "HTTPS_BIND_IP" in values:
        raise ValueError("This package expects a fresh installation behind shared Caddy.")
    required = ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "LEDGEROS_API_CLIENT_FULL_SECRET", "PYTHON_IMAGE", "POSTGRES_IMAGE", "NGINX_IMAGE", "GUNICORN_VERSION", "LEDGEROS_APP_IMAGE")
    if any(not values.get(key) for key in required):
        raise ValueError("Missing required deployment configuration.")
    if any("REPLACE_" in value for value in values.values()):
        raise ValueError("Resolve configuration placeholders.")
    for key in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "LEDGEROS_API_CLIENT_FULL_SECRET"):
        if not re.fullmatch(r"[0-9a-fA-F]{64,}", values[key]):
            raise ValueError(f"{key} must be at least 64 random hexadecimal characters.")
    for key in ("PYTHON_IMAGE", "POSTGRES_IMAGE", "NGINX_IMAGE", "LEDGEROS_APP_IMAGE"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]*", values[key]):
            raise ValueError(f"Invalid image reference for {key}.")
    if not re.fullmatch(r"\d+\.\d+\.\d+", values["GUNICORN_VERSION"]):
        raise ValueError("Use an exact Gunicorn version.")
    expected = {"DJANGO_SETTINGS_MODULE": "server_settings", "POSTGRES_HOST": "db", "POSTGRES_PORT": "5432", "LEDGEROS_API_CLIENTS_CONFIG": "/run/ledgeros/api_clients.yml"}
    if any(values.get(key) != value for key, value in expected.items()):
        raise ValueError("Deployment service/module paths must match the packaged configuration.")
    for key in ("POSTGRES_DB", "POSTGRES_USER"):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", values.get(key, "")):
            raise ValueError(f"Invalid database identifier for {key}.")
