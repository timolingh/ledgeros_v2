#!/usr/bin/env python3
"""Install the Ubuntu deployment package without starting services or changing books."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import tempfile


PACKAGE = Path(__file__).resolve().parent
REPOSITORY = PACKAGE.parent.parent
sys.path.insert(0, str(PACKAGE / "templates"))
from deployment_config import HOST_FIELDS, host_content, hostname, read_env, read_hostname, render, validate

SAFE_PATH = re.compile(r"/[A-Za-z0-9/_.-]+")
IMAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]*")
FILES = {
    "operator-site.env": 0o600,
    "operator_config.py": 0o700,
    "operator-common.sh": 0o600,
    "operator-application.sh": 0o600,
    "operator-infrastructure.sh": 0o600,
    "compose.server.yml": 0o644,
    "Dockerfile": 0o644,
    "Dockerfile.dockerignore": 0o644,
    "server_settings.py": 0o644,
    "nginx.conf": 0o644,
    "staging.caddy": 0o644,
    "ledgeros.caddy": 0o644,
    "api_clients.yml": 0o644,
    "compose.sh": 0o700,
    "preflight.py": 0o700,
    "deployment_config.py": 0o644,
    "backup.sh": 0o700,
    "recovery_snapshot.py": 0o644,
    "systemd/ledgeros.service": 0o644,
    "systemd/ledgeros-backup.service": 0o644,
    "systemd/ledgeros-backup.timer": 0o644,
}


def write_new(path, content, mode):
    if path.is_symlink():
        raise ValueError(f"Refusing symlink: {path}")
    if path.exists():
        if not path.is_file():
            raise ValueError(f"Expected regular file: {path}")
        print(f"Preserved {path.name}")
        return
    with path.open("x", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), mode)
        stream.write(content)
    print(f"Installed {path.name}")


def change_hostname(ops, host):
    updates = {}
    for name in HOST_FIELDS:
        path = ops / name
        if path.exists():
            updates[path] = host_content(path, host, change=True)
        else:
            updates[path] = render(PACKAGE / "templates" / name, ops.parent, host)
    updates[ops / "hostname"] = host + "\n"
    backup = Path(tempfile.mkdtemp(prefix="hostname-backup-", dir=ops))
    print(f"Rollback directory: {backup}")
    with tempfile.TemporaryDirectory(dir=ops) as temporary:
        for path, content in updates.items():
            if path.exists():
                shutil.copy2(path, backup / path.name)
            write_new(Path(temporary) / path.name, content, FILES.get(path.name, 0o600))
        # Commit the selection last. Interrupted changes can be retried with the same command.
        for path in updates:
            os.replace(Path(temporary) / path.name, path)


def install(args):
    if sys.platform != "linux" or os.geteuid() != 0:
        raise ValueError("Run with sudo/root on the Ubuntu server.")
    root = Path(args.root)
    if not SAFE_PATH.fullmatch(str(root)) or ".." in root.parts:
        raise ValueError("Root must be an absolute path using letters, digits, /, _, . and - only.")
    for path in (root, *root.parents):
        if path.is_symlink():
            raise ValueError("Deployment root must not contain symlinks.")
    if REPOSITORY != root / "release":
        raise ValueError("Clone the repository into ROOT/release before running setup.")
    if not (REPOSITORY / "manage.py").is_file():
        raise ValueError("Application checkout is missing manage.py.")
    for image in (args.python_image, args.postgres_image, args.nginx_image):
        if not IMAGE.fullmatch(image):
            raise ValueError("Invalid container image reference.")
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.gunicorn_version):
        raise ValueError("Use an exact Gunicorn version, such as 27.0.1.")
    ops = root / "ops"
    for path in (root, ops, ops / "systemd", root / "backups"):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f"Expected real directory: {path}")
        if path.exists() and (path.stat().st_uid != 0 or path.stat().st_mode & 0o022):
            raise ValueError(f"Directory must be root-owned and not group/world writable: {path}")
        if path != root and path.exists() and path.stat().st_mode & 0o777 != 0o700:
            raise ValueError(f"Private deployment directory must have mode 700: {path}")
    env_path = ops / "runtime.env"
    if env_path.is_symlink():
        raise ValueError("Refusing symlinked runtime.env.")
    if env_path.exists():
        if env_path.stat().st_uid != 0 or env_path.stat().st_mode & 0o777 != 0o600:
            raise ValueError("Existing runtime.env must be root-owned mode 600.")
        current = read_env(env_path)
        validate(current)
    # Check every destination before writing any files.
    systemd_dir = Path(args.systemd_dir)
    targets = [ops / name for name in (*FILES, "hostname", "installation.json")]
    if args.install_systemd:
        targets += [systemd_dir / Path(name).name for name in FILES if name.startswith("systemd/")]
    for path in targets:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Unsafe installation destination: {path}")
        if path.exists() and (path.stat().st_uid != 0 or path.stat().st_mode & 0o022):
            raise ValueError(f"Existing installation file must be root-owned and not writable by others: {path}")
    host_path = ops / "hostname"
    if args.change_hostname is not None:
        if not env_path.exists():
            raise ValueError("Hostname changes require an existing runtime.env. Use --hostname for first install.")
        host = hostname(args.change_hostname)
        change_hostname(ops, host)
    elif env_path.exists():
        host = read_hostname(ops)
        if args.hostname is not None and hostname(args.hostname) != host:
            raise ValueError(f"Installed hostname is {host}. Use --change-hostname for an explicit change.")
    else:
        if any(path.exists() for path in targets if path.parent == ops):
            raise ValueError("Incomplete installation. Recover runtime.env before running setup.")
        host = hostname("ledgeros.forteresources.com" if args.hostname is None else args.hostname)
    for path, mode in ((root, 0o750), (ops, 0o700), (ops / "systemd", 0o700), (root / "backups", 0o700)):
        if not path.exists():
            path.mkdir(mode=mode)
    if not env_path.exists():
        values = {
            "DJANGO_SETTINGS_MODULE": "server_settings",
            "DJANGO_SECRET_KEY": secrets.token_hex(48),
            "POSTGRES_DB": "ledgeros", "POSTGRES_USER": "ledgeros",
            "POSTGRES_PASSWORD": secrets.token_hex(32),
            "POSTGRES_HOST": "db", "POSTGRES_PORT": "5432",
            "LEDGEROS_API_CLIENTS_CONFIG": "/run/ledgeros/api_clients.yml",
            "LEDGEROS_API_CLIENT_FULL_SECRET": secrets.token_hex(32),
            "LEDGEROS_APP_IMAGE": "ledgeros-server:initial",
            "PYTHON_IMAGE": args.python_image, "POSTGRES_IMAGE": args.postgres_image,
            "NGINX_IMAGE": args.nginx_image, "GUNICORN_VERSION": args.gunicorn_version,
        }
        write_new(env_path, "".join(f"{k}={v}\n" for k, v in values.items()), 0o600)
    write_new(host_path, host + "\n", 0o600)
    for name, mode in FILES.items():
        content = render(PACKAGE / "templates" / name, root, host)
        write_new(ops / name, content, mode)
    if args.install_systemd:
        systemd_dir.mkdir(parents=True, exist_ok=True)
        for name in FILES:
            if name.startswith("systemd/"):
                write_new(systemd_dir / Path(name).name, (ops / name).read_text(), 0o644)
    write_new(ops / "installation.json", json.dumps({"root": str(root), "source": str(REPOSITORY), "package": "deploy/ubuntu"}, indent=2) + "\n", 0o600)
    for name in HOST_FIELDS:
        try:
            host_content(ops / name, host)
        except ValueError as exc:
            print(f"Configuration drift: {exc}", file=sys.stderr)
    print(f"Setup complete. Application hostname: {host}. No services were started.")
    print("Run: python3 " + str(ops / "preflight.py"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--hostname", help="Application DNS name for a new installation")
    selection.add_argument("--change-hostname", help="Explicitly adopt or change an existing installation's DNS name")
    parser.add_argument("--root", default="/srv/ledgeros")
    parser.add_argument("--python-image", default="python:3.12-slim")
    parser.add_argument("--postgres-image", default="postgres:16")
    parser.add_argument("--nginx-image", default="nginx:stable-alpine")
    parser.add_argument("--gunicorn-version", default="27.0.1")
    parser.add_argument("--install-systemd", action="store_true", help="Copy units, but do not enable/start them")
    parser.add_argument("--systemd-dir", default="/etc/systemd/system", help=argparse.SUPPRESS)
    try:
        args = parser.parse_args()
        # Serialize setup and hostname changes without leaving a lock file.
        directory = os.open(REPOSITORY.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            install(args)
        finally:
            os.close(directory)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Setup stopped: {exc}\n")


if __name__ == "__main__":
    main()
