"""Run inside the Nginx development web container; create/delete a disposable admin."""
import http.cookiejar
import os
from pathlib import Path
import re
import secrets
import sys
import urllib.parse
import urllib.request

import django

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings.nginx_development":
    raise SystemExit("Run only with the Nginx development settings and disposable local data.")
django.setup()
from django.contrib.auth import get_user_model  # noqa: E402

base = "http://gateway:8080"
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def request(path, data=None):
    payload = urllib.parse.urlencode(data).encode() if data is not None else None
    message = urllib.request.Request(base + path, data=payload, headers={"Host": "localhost:8080"})
    with opener.open(message, timeout=10) as response:
        return response.geturl(), response.read().decode()


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)[1]


password = secrets.token_urlsafe(24)
user = get_user_model().objects.create_superuser(
    username="nginx-smoke-" + secrets.token_hex(6), password=password,
    email="smoke@example.invalid",
)
try:
    _, health = request("/api/v1/health/")
    assert '"ok"' in health
    _, css = request("/static/admin/css/base.css")
    assert "body" in css
    _, page = request("/admin/login/")
    url, page = request("/admin/login/", {"csrfmiddlewaretoken": csrf(page), "username": user.username, "password": password, "next": "/admin/"})
    assert urllib.parse.urlparse(url).path == "/admin/", "Login failed"
    _, page = request("/admin/password_change/")
    new_password = secrets.token_urlsafe(24)
    url, _ = request("/admin/password_change/", {"csrfmiddlewaretoken": csrf(page), "old_password": password, "new_password1": new_password, "new_password2": new_password})
    assert urllib.parse.urlparse(url).path == "/admin/password_change/done/", "Protected save failed"
    user.refresh_from_db()
    assert user.check_password(new_password)
    print("Nginx development smoke passed: health, static CSS, CSRF login and protected password save.")
finally:
    user.delete()
