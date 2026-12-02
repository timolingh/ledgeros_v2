#!/usr/bin/env python3
"""Validate the installed deployment without changing services or accounting data."""
import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from deployment_config import read_env, validate


def run(command, label):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{label} timed out.") from None
    if result.returncode:
        raise ValueError(f"{label} failed (exit {result.returncode}); inspect it locally without publishing secrets.")
    return result.stdout


def check(ops, config_only=False):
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
    for name in ("compose.server.yml", "Dockerfile", "server_settings.py", "deployment_config.py", "api_clients.yml", "nginx.conf", "ledgeros.caddy", "compose.sh", "backup.sh", "recovery_snapshot.py"):
        path = ops / name
        if path.is_symlink() or not path.is_file() or path.stat().st_uid != 0 or path.stat().st_mode & 0o022:
            raise ValueError(f"Require a root-owned file not writable by others: {name}")
    for name in ("server_settings.py", "api_clients.yml", "recovery_snapshot.py"):
        if stat.S_IMODE((ops / name).stat().st_mode) != 0o644:
            raise ValueError(f"{name} must be mode 644 for container UID 10001.")
    if config_only:
        print("Configuration checks passed. Docker was not checked.")
        return
    info = run(["docker", "info", "--format", "{{.OSType}} {{.ServerVersion}}"], "Docker daemon check")
    version = re.fullmatch(r"linux (\d+)\.\d+\.\d+\S*", info.strip())
    if not version or int(version[1]) < 28:
        raise ValueError("Use Docker Engine 28 or newer on Linux for loopback-only port publishing.")
    run([str(ops / "compose.sh"), "config", "--quiet"], "Compose validation")
    print("Preflight passed. Verify the shared Caddy service and allowed/denied networks before release.")
    if any("@sha256:" not in values[name] for name in ("PYTHON_IMAGE", "POSTGRES_IMAGE", "NGINX_IMAGE")):
        print("NOTICE: image tags are not digest-pinned; record reviewed image digests before production acceptance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-only", action="store_true")
    args = parser.parse_args()
    try:
        check(Path(__file__).resolve().parent, args.config_only)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Preflight stopped: {exc}\n")
