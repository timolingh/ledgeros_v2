"""Deployment safety checks; run inside the project's development web container."""
import configparser
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

import pytest
import yaml

PACKAGE = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.geteuid() != 0, reason="Installer tests require the root Linux test container")


def invoke(root, *args):
    return subprocess.run([sys.executable, str(root / "release/deploy/ubuntu/setup.py"), "--root", str(root), *args], capture_output=True, text=True)


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "ledgeros"
    release = root / "release"
    release.mkdir(parents=True)
    (release / "manage.py").touch()
    shutil.copytree(PACKAGE, release / "deploy/ubuntu", ignore=shutil.ignore_patterns("__pycache__"))
    return root


@pytest.fixture
def installed(checkout):
    result = invoke(checkout, "--lan-ip", "192.168.50.20", "--client-cidr", "192.168.50.0/24")
    assert result.returncode == 0, result.stderr
    return checkout


def env_values(root):
    return dict(line.split("=", 1) for line in (root / "ops/runtime.env").read_text().splitlines())


def executable(path, body):
    path.write_text("#!/bin/bash\nset -euo pipefail\n" + body)
    path.chmod(0o755)


def test_first_setup_and_repeat_preserve_secrets_data_and_custom_configuration(installed):
    ops = installed / "ops"
    before = (ops / "runtime.env").read_bytes()
    values = env_values(installed)
    keys = [values[k] for k in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "LEDGEROS_API_CLIENT_FULL_SECRET")]
    assert len(set(keys)) == 3 and all(len(key) >= 64 for key in keys)
    assert values["HTTPS_BIND_IP"] == "127.0.0.1"
    assert stat.S_IMODE((ops / "runtime.env").stat().st_mode) == 0o600
    assert stat.S_IMODE((ops / "server_settings.py").stat().st_mode) == 0o644
    (ops / "nginx.conf").write_text("custom configuration\n")
    (ops / "tls/privkey.pem").write_text("existing key")
    (installed / "backups/keep.dump").write_bytes(b"accounting data")
    result = invoke(installed)
    assert result.returncode == 0, result.stderr
    assert (ops / "runtime.env").read_bytes() == before
    assert (ops / "nginx.conf").read_text() == "custom configuration\n"
    assert (ops / "tls/privkey.pem").read_text() == "existing key"
    assert (installed / "backups/keep.dump").read_bytes() == b"accounting data"
    assert all(key not in result.stdout + result.stderr for key in keys)


@pytest.mark.parametrize("address,cidr", [("8.8.8.8", "192.168.50.0/24"), ("127.0.0.1", "192.168.50.0/24"), ("192.168.50.20", "0.0.0.0/0"), ("192.168.50.20", "192.168.50.1/24")])
def test_reject_invalid_site_before_writing_configuration(checkout, address, cidr):
    result = invoke(checkout, "--lan-ip", address, "--client-cidr", cidr)
    assert result.returncode != 0
    assert not (checkout / "ops").exists()


def test_conflicting_rerun_and_symlink_do_not_replace_existing_configuration(installed):
    before = (installed / "ops/runtime.env").read_bytes()
    assert invoke(installed, "--lan-ip", "192.168.50.21").returncode != 0
    assert (installed / "ops/runtime.env").read_bytes() == before
    target = installed / "untouched"
    target.write_text("original")
    (installed / "ops/nginx.conf").unlink()
    (installed / "ops/nginx.conf").symlink_to(target)
    assert invoke(installed).returncode != 0
    assert target.read_text() == "original"


def test_systemd_units_render_and_install_without_overwriting(installed, tmp_path):
    units = tmp_path / "units"
    result = invoke(installed, "--install-systemd", "--systemd-dir", str(units))
    assert result.returncode == 0, result.stderr
    for path in units.iterdir():
        assert "@DEPLOY_ROOT@" not in path.read_text()
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(path)
        assert parser.has_section("Unit")
    timer = units / "ledgeros-backup.timer"
    timer.write_text("site schedule")
    assert invoke(installed, "--install-systemd", "--systemd-dir", str(units)).returncode == 0
    assert timer.read_text() == "site schedule"


def test_compose_private_ports_and_wrapper_prevents_environment_override(installed, tmp_path):
    ops = installed / "ops"
    compose = yaml.safe_load((ops / "compose.server.yml").read_text())
    assert "ports" not in compose["services"]["db"]
    assert "ports" not in compose["services"]["web"]
    assert compose["networks"]["database"]["internal"]
    assert compose["services"]["web"]["build"]["context"] == str(installed / "release")
    stub = tmp_path / "docker"
    executable(stub, 'printf "%s\\n" "${HTTPS_BIND_IP:-not-exported}" "$*"\n')
    env = {**os.environ, "PATH": str(tmp_path) + ":" + os.environ["PATH"], "HTTPS_BIND_IP": "0.0.0.0"}
    run = subprocess.run([str(ops / "compose.sh"), "config", "--quiet"], env=env, capture_output=True, text=True)
    assert run.returncode == 0
    assert run.stdout.startswith("not-exported\n")
    assert "--project-name ledgeros-server" in run.stdout
    run = subprocess.run([str(ops / "compose.sh"), "--project", "ledgeros-restore", "ps"], env=env, capture_output=True, text=True)
    assert "--project-name ledgeros-restore" in run.stdout


def test_preflight_rejects_unsafe_permissions_and_invalid_bind(installed):
    path = installed / "ops/preflight.py"
    run = subprocess.run([sys.executable, str(path), "--config-only"], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    config = installed / "ops/runtime.env"
    config.chmod(0o644)
    assert subprocess.run([sys.executable, str(path), "--config-only"], capture_output=True).returncode != 0
    config.chmod(0o600)
    config.write_text(config.read_text().replace("HTTPS_BIND_IP=127.0.0.1", "HTTPS_BIND_IP=0.0.0.0"))
    assert subprocess.run([sys.executable, str(path), "--config-only"], capture_output=True).returncode != 0


def test_preflight_checks_real_certificate_name_key_and_expiry(installed, tmp_path):
    ops = installed / "ops"
    cert, key = ops / "tls/fullchain.pem", ops / "tls/privkey.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert), "-days", "30", "-subj", "/CN=ledgeros.forteresources.com", "-addext", "subjectAltName=DNS:ledgeros.forteresources.com"], check=True, capture_output=True)
    key.chmod(0o600)
    stub = tmp_path / "docker"
    executable(stub, 'if [ "$1" = info ]; then printf "linux\\n"; fi\n')
    env = {**os.environ, "PATH": str(tmp_path) + ":" + os.environ["PATH"]}
    run = subprocess.run([sys.executable, str(ops / "preflight.py")], env=env, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert "Verify client CA trust" in run.stdout
    subprocess.run(["openssl", "genrsa", "-aes256", "-passout", "pass:qa-only", "-out", str(key), "2048"], check=True, capture_output=True)
    run = subprocess.run([sys.executable, str(ops / "preflight.py")], env=env, capture_output=True, text=True, timeout=10)
    assert run.returncode != 0 and "Private key check" in run.stderr
    subprocess.run(["openssl", "genrsa", "-out", str(key), "2048"], check=True, capture_output=True)
    run = subprocess.run([sys.executable, str(ops / "preflight.py")], env=env, capture_output=True, text=True)
    assert run.returncode != 0 and "do not match" in run.stderr


@pytest.mark.parametrize("hostname", ["forteresources.com", "otherapp.forteresources.com"])
def test_preflight_rejects_certificate_for_another_host(installed, hostname):
    ops = installed / "ops"
    cert, key = ops / "tls/fullchain.pem", ops / "tls/privkey.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert), "-days", "30", "-subj", f"/CN={hostname}", "-addext", f"subjectAltName=DNS:{hostname}"], check=True, capture_output=True)
    key.chmod(0o600)
    run = subprocess.run([sys.executable, str(ops / "preflight.py")], capture_output=True, text=True)
    assert run.returncode != 0
    assert "Certificate must contain exact SAN ledgeros.forteresources.com." in run.stderr


@pytest.mark.parametrize("failure", ["dump", "archive", "checksum", "none"])
def test_backup_only_reports_completion_after_success(installed, tmp_path, failure):
    stub = tmp_path / "docker"
    executable(stub, '''case "$*" in
  *pg_dump*) printf fixture; [ "$QA_FAILURE" != dump ] ;;
  *pg_restore*) [ "$(cat)" = fixture ]; [ "$QA_FAILURE" != archive ] ;;
  *) exit 9 ;;
esac
''')
    env = {**os.environ, "PATH": str(tmp_path) + ":" + os.environ["PATH"], "QA_FAILURE": failure}
    if failure == "checksum":
        executable(tmp_path / "sha256sum", "exit 5\n")
    run = subprocess.run([str(installed / "ops/backup.sh")], env=env, capture_output=True, text=True)
    dumps = list((installed / "backups").glob("*.dump"))
    if failure != "none":
        assert run.returncode != 0 and not dumps and "Local backup complete" not in run.stdout
    else:
        assert run.returncode == 0, run.stderr
        assert len(dumps) == 1
        assert Path(str(dumps[0]) + ".sha256").read_text().startswith(hashlib.sha256(b"fixture").hexdigest())


def test_firewall_is_repeatable_and_does_not_flush_rules(installed, tmp_path):
    stub = tmp_path / "iptables"
    log, state = tmp_path / "log", tmp_path / "state"
    executable(stub, '''printf '%s\\n' "$*" >> "$QA_LOG"
case "$*" in
  *"-nL DOCKER-USER"*) [ "${QA_MISSING:-0}" = 0 ] ;;
  *"-C DOCKER-USER"*) test -f "$QA_STATE" ;;
  *"-I DOCKER-USER 1"*) touch "$QA_STATE" ;;
  *) exit 9 ;;
esac
''')
    script = installed / "ops/firewall-test.sh"
    script.write_text((installed / "ops/firewall.sh").read_text().replace("/usr/sbin/iptables", str(stub)))
    env = {**os.environ, "QA_LOG": str(log), "QA_STATE": str(state)}
    for _ in range(2):
        assert subprocess.run(["bash", str(script)], env=env, capture_output=True).returncode == 0
    assert log.read_text().count("-I DOCKER-USER 1") == 1
    assert "--ctdir ORIGINAL --ctorigdst 192.168.50.20 --ctorigdstport 443 ! -s 192.168.50.0/24 -j DROP" in log.read_text()
    assert subprocess.run(["bash", str(script)], env={**env, "QA_MISSING": "1"}, capture_output=True).returncode != 0
