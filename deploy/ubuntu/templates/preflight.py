#!/usr/bin/env python3
"""Validate the installed deployment without changing services or accounting data."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from deployment_config import HOST_FIELDS, host_content, read_env, read_hostname, validate


def run(command, label):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{label} timed out.") from None
    if result.returncode:
        raise ValueError(f"{label} failed (exit {result.returncode}); inspect it locally without publishing secrets.")
    return result.stdout


def check_route(config, host):
    def objects(value):
        if isinstance(value, dict):
            yield value
            for child in value.values():
                yield from objects(child)
        elif isinstance(value, list):
            for child in value:
                yield from objects(child)

    servers = config.get("apps", {}).get("http", {}).get("servers", {})
    routes = [
        route for route in objects(servers)
        if "match" in route
        and any(item.get("dial") == "127.0.0.1:18080" for item in objects(route.get("handle")))
    ]
    if len(routes) != 1 or routes[0]["match"] != [{"host": [host]}]:
        raise ValueError(f"Expected one Caddy route for {host} to 127.0.0.1:18080. "
                         "Check the main Caddyfile imports and remove stale LedgerOS routes.")


def check_running(ops, host):
    compose = str(ops / "compose.sh")
    script = """
import json
from django.conf import settings
keys = ("ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS", "SECURE_SSL_REDIRECT", "DEBUG",
        "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "STATIC_ROOT")
print(json.dumps({key: getattr(settings, key) for key in keys}))
"""
    settings = run([compose, "exec", "-T", "web", "python", "manage.py", "shell", "-c", script],
                   "Running web settings")
    actual = json.loads(settings.splitlines()[-1])
    expected = {
        "ALLOWED_HOSTS": [host], "CSRF_TRUSTED_ORIGINS": ["https://" + host],
        "SECURE_SSL_REDIRECT": True, "DEBUG": False, "SESSION_COOKIE_SECURE": True,
        "CSRF_COOKIE_SECURE": True, "STATIC_ROOT": "/staticfiles",
    }
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"Check web server_settings.py {key}, expected {value}. Recreate web.")
    container = run([compose, "ps", "-q", "web"], "Find web container").strip()
    health = run(["docker", "inspect", "--format", "{{.State.Health.Status}} {{json .Config.Healthcheck.Test}}",
                  container], "Inspect web health check")
    if not health.startswith("healthy ") or f"'Host':'{host}'" not in health:
        raise ValueError(f"Check web health and Compose health-check Host for {host}. Recreate web.")
    if run([compose, "port", "gateway", "8080"], "Gateway port").strip() != "127.0.0.1:18080":
        raise ValueError("Restore gateway publication to 127.0.0.1:18080.")
    nginx = run([compose, "exec", "-T", "gateway", "cat", "/etc/nginx/conf.d/default.conf"],
                "Inspect gateway nginx.conf")
    if nginx != (ops / "nginx.conf").read_text():
        raise ValueError("Running gateway mount differs from nginx.conf. Recreate gateway after web.")
    for name in (host, "wrong.invalid" if host != "wrong.invalid" else "other.invalid"):
        connection = http.client.HTTPConnection("127.0.0.1", 18080, timeout=5)
        try:
            connection.request("GET", "/api/v1/health/", headers={"Host": name, "X-Forwarded-Proto": "https"})
            response = connection.getresponse()
            if name != host or response.status != 200 or json.load(response).get("status") != "ok":
                raise ValueError(f"Unexpected gateway response for {name}. Recreate gateway after web.")
        except http.client.RemoteDisconnected:
            if name == host:
                raise ValueError(f"Gateway rejected {host}. Check nginx.conf and recreate gateway.") from None
        finally:
            connection.close()


def check(ops, args):
    if os.geteuid() != 0:
        raise ValueError("Run preflight as root.")
    for directory in (ops, ops.parent / "backups"):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Expected real deployment directories.")
        if directory.stat().st_uid != 0 or stat.S_IMODE(directory.stat().st_mode) != 0o700:
            raise ValueError(f"Require root-owned mode 700 directory: {directory.name}")
    env_path = ops / "runtime.env"
    if env_path.is_symlink() or not env_path.is_file():
        raise ValueError("Expected regular runtime.env.")
    if env_path.stat().st_uid != 0 or stat.S_IMODE(env_path.stat().st_mode) != 0o600:
        raise ValueError("runtime.env must be root-owned mode 600.")
    values = read_env(env_path)
    validate(values)
    for name in (*HOST_FIELDS, "Dockerfile", "deployment_config.py", "api_clients.yml",
                 "compose.sh", "backup.sh", "recovery_snapshot.py"):
        path = ops / name
        if path.is_symlink() or not path.is_file() or path.stat().st_uid != 0 or path.stat().st_mode & 0o022:
            raise ValueError(f"Require a root-owned file not writable by others: {name}")
    for name in ("server_settings.py", "api_clients.yml", "recovery_snapshot.py"):
        if stat.S_IMODE((ops / name).stat().st_mode) != 0o644:
            raise ValueError(f"{name} must be mode 644 for container UID 10001.")
    host = read_hostname(ops)
    for name in HOST_FIELDS:
        host_content(ops / name, host)
    if args.imported_site:
        site = args.imported_site
        if not site.is_file() or site.read_bytes() != (ops / "ledgeros.caddy").read_bytes():
            raise ValueError(f"{site} missing or stale for {host}. Review and reinstall ops/ledgeros.caddy.")
    if args.caddy_json:
        check_route(json.load(sys.stdin), host)
    if args.config_only:
        print("Configuration checks passed. Docker was not checked.")
        return
    info = run(["docker", "info", "--format", "{{.OSType}} {{.ServerVersion}}"], "Docker daemon check")
    version = re.fullmatch(r"linux (\d+)\.\d+\.\d+\S*", info.strip())
    if not version or int(version[1]) < 28:
        raise ValueError("Use Docker Engine 28 or newer on Linux for loopback-only port publishing.")
    run([str(ops / "compose.sh"), "config", "--quiet"], "Compose validation")
    if args.running:
        check_running(ops, host)
    print("Preflight passed. Verify the shared Caddy service and allowed/denied networks before release.")
    if any("@sha256:" not in values[name] for name in ("PYTHON_IMAGE", "POSTGRES_IMAGE", "NGINX_IMAGE")):
        print("NOTICE: image tags are not digest-pinned; record reviewed image digests before production acceptance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--config-only", action="store_true")
    mode.add_argument("--running", action="store_true", help="Also probe running web and gateway")
    parser.add_argument("--imported-site", type=Path, help="Compare the shared Caddy site with the installed fragment")
    parser.add_argument("--caddy-json", action="store_true", help="Check adapted or active Caddy JSON on stdin")
    args = parser.parse_args()
    try:
        check(Path(__file__).resolve().parent, args)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Preflight stopped: {exc}\n")
