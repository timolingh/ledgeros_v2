#!/usr/bin/env python3
"""Prepare target-release configuration for review; never replace live files."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

from setup import FILES, PACKAGE, REPOSITORY, SAFE_PATH, write_new
from deployment_config import hostname, read_env, read_hostname, render, validate


def prepare(root, requested_host):
    if sys.platform != "linux" or os.geteuid() != 0:
        raise ValueError("Run as root on Linux.")
    if not SAFE_PATH.fullmatch(str(root)) or ".." in root.parts:
        raise ValueError("Use an absolute deployment root without shell metacharacters.")
    if REPOSITORY != root / "release":
        raise ValueError("The target release must be checked out at ROOT/release.")
    for path in (root, *root.parents):
        if path.is_symlink():
            raise ValueError("Deployment root must not contain symlinks.")
    if not root.is_dir() or root.stat().st_uid or root.stat().st_mode & 0o022:
        raise ValueError("Require a root-owned deployment directory not writable by others.")
    ops = root / "ops"
    if ops.is_symlink() or not ops.is_dir() or ops.stat().st_uid or stat.S_IMODE(ops.stat().st_mode) != 0o700:
        raise ValueError("Require root-owned mode 700 ops directory.")
    preserved = ["runtime.env", "api_clients.yml"]
    if (ops / "operator-site.env").exists() or (ops / "operator-site.env").is_symlink():
        preserved.append("operator-site.env")
    for name in preserved:
        path = ops / name
        if path.is_symlink() or not path.is_file() or path.stat().st_uid or path.stat().st_mode & 0o022:
            raise ValueError(f"Require root-owned regular file not writable by others: {name}")
    if stat.S_IMODE((ops / "runtime.env").stat().st_mode) != 0o600:
        raise ValueError("runtime.env must be mode 600.")
    if "operator-site.env" in preserved and stat.S_IMODE((ops / "operator-site.env").stat().st_mode) != 0o600:
        raise ValueError("operator-site.env must be mode 600.")
    validate(read_env(ops / "runtime.env"))
    if (ops / "hostname").exists() or (ops / "hostname").is_symlink():
        host = read_hostname(ops)
        if requested_host and hostname(requested_host) != host:
            raise ValueError("This is an upgrade, not a hostname change. Keep the installed name.")
    elif requested_host:
        host = hostname(requested_host)
    else:
        raise ValueError("Legacy installation: supply --hostname with the verified existing site name.")
    candidate = Path(tempfile.mkdtemp(prefix="upgrade-candidate-", dir=root))
    target = candidate / "ops"
    target.mkdir(mode=0o700)
    (candidate / "backups").mkdir(mode=0o700)
    (target / "systemd").mkdir(mode=0o700)
    for name in preserved:
        shutil.copyfile(ops / name, target / name)
        (target / name).chmod(0o600 if name == "runtime.env" else FILES[name])
    for name, mode in FILES.items():
        if name not in preserved:
            write_new(target / name, render(PACKAGE / "templates" / name, root, host), mode)
    write_new(target / "hostname", host + "\n", 0o600)
    write_new(target / "installation.json", json.dumps({"root": str(root), "source": str(REPOSITORY), "package": "deploy/ubuntu"}) + "\n", 0o600)
    print("Candidate prepared; live files and services were not changed.")
    print("Review all configuration differences and preserve required local settings before promotion.")
    print(f"Candidate: {candidate}")
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/srv/ledgeros"))
    parser.add_argument("--hostname", help="Verified existing hostname for a legacy installation only")
    args = parser.parse_args()
    try:
        prepare(args.root, args.hostname)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Preparation stopped: {exc}\n")


if __name__ == "__main__":
    main()
