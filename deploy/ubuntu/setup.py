#!/usr/bin/env python3
"""Install the Ubuntu deployment package without starting services or changing books."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import sys


PACKAGE = Path(__file__).resolve().parent
REPOSITORY = PACKAGE.parent.parent
SAFE_PATH = re.compile(r"/[A-Za-z0-9/_.-]+")
IMAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]*")
PRIVATE_NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
FILES = {
    "compose.server.yml": 0o644,
    "Dockerfile": 0o644,
    "Dockerfile.dockerignore": 0o644,
    "server_settings.py": 0o644,
    "nginx.conf": 0o644,
    "api_clients.yml": 0o644,
    "compose.sh": 0o700,
    "preflight.py": 0o700,
    "deployment_config.py": 0o644,
    "backup.sh": 0o700,
    "firewall.sh": 0o700,
    "recovery_snapshot.py": 0o644,
    "systemd/ledgeros.service": 0o644,
    "systemd/ledgeros-firewall.service": 0o644,
    "systemd/ledgeros-backup.service": 0o644,
    "systemd/ledgeros-backup.timer": 0o644,
}


def check_site(lan_ip, client_cidr):
    address = ipaddress.IPv4Address(lan_ip)
    network = ipaddress.IPv4Network(client_cidr, strict=True)
    if not any(address in n for n in PRIVATE_NETWORKS):
        raise ValueError("LAN address must be an RFC1918 private IPv4 address.")
    if not any(network.subnet_of(n) for n in PRIVATE_NETWORKS):
        raise ValueError("Client CIDR must be a private IPv4 subnet, with no host bits.")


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
    for path in (root, ops, ops / "tls", ops / "systemd", root / "backups"):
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
        sys.path.insert(0, str(PACKAGE / "templates"))
        from deployment_config import read_env, validate
        current = read_env(env_path)
        validate(current)
        if args.lan_ip and args.lan_ip != current["LEDGEROS_LAN_IP"]:
            raise ValueError("Existing LAN IP differs; edit/review runtime.env explicitly.")
        if args.client_cidr and args.client_cidr != current["LEDGEROS_CLIENT_CIDR"]:
            raise ValueError("Existing client CIDR differs; edit/review runtime.env explicitly.")
    elif not args.lan_ip or not args.client_cidr:
        raise ValueError("First setup requires --lan-ip and --client-cidr.")
    else:
        check_site(args.lan_ip, args.client_cidr)
    # Inspect every destination before creating files; a rerun never replaces content.
    systemd_dir = Path(args.systemd_dir)
    targets = [ops / name for name in FILES]
    if args.install_systemd:
        targets += [systemd_dir / Path(name).name for name in FILES if name.startswith("systemd/")]
    for path in targets:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Unsafe installation destination: {path}")
        if path.exists() and (path.stat().st_uid != 0 or path.stat().st_mode & 0o022):
            raise ValueError(f"Existing installation file must be root-owned and not writable by others: {path}")
    for path, mode in ((root, 0o750), (ops, 0o700), (ops / "tls", 0o700), (ops / "systemd", 0o700), (root / "backups", 0o700)):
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
            "HTTPS_BIND_IP": "127.0.0.1",
            "LEDGEROS_LAN_IP": args.lan_ip, "LEDGEROS_CLIENT_CIDR": args.client_cidr,
        }
        write_new(env_path, "".join(f"{k}={v}\n" for k, v in values.items()), 0o600)
    for name, mode in FILES.items():
        content = (PACKAGE / "templates" / name).read_text()
        content = content.replace("@DEPLOY_ROOT@", str(root)).replace("@RELEASE_ROOT@", str(REPOSITORY))
        write_new(ops / name, content, mode)
    if args.install_systemd:
        systemd_dir.mkdir(parents=True, exist_ok=True)
        for name in FILES:
            if name.startswith("systemd/"):
                write_new(systemd_dir / Path(name).name, (ops / name).read_text(), 0o644)
    write_new(ops / "installation.json", json.dumps({"root": str(root), "source": str(REPOSITORY), "package": "deploy/ubuntu"}, indent=2) + "\n", 0o600)
    print("Setup complete. Existing files and secrets were preserved. No services were started.")
    print("Install the TLS certificate/key, then run: python3 " + str(ops / "preflight.py"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/srv/ledgeros")
    parser.add_argument("--lan-ip")
    parser.add_argument("--client-cidr")
    parser.add_argument("--python-image", default="python:3.12-slim")
    parser.add_argument("--postgres-image", default="postgres:16")
    parser.add_argument("--nginx-image", default="nginx:stable-alpine")
    parser.add_argument("--gunicorn-version", default="27.0.1")
    parser.add_argument("--install-systemd", action="store_true", help="Copy units, but do not enable/start them")
    parser.add_argument("--systemd-dir", default="/etc/systemd/system", help=argparse.SUPPRESS)
    try:
        install(parser.parse_args())
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Setup stopped: {exc}\n")


if __name__ == "__main__":
    main()
