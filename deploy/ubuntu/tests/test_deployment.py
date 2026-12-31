"""Deployment safety checks; run inside the project's development web container."""
import configparser
import hashlib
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
    result = invoke(checkout)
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
    assert "HTTPS_BIND_IP" not in values
    assert not (ops / "tls").exists()
    assert stat.S_IMODE((ops / "runtime.env").stat().st_mode) == 0o600
    assert stat.S_IMODE((ops / "server_settings.py").stat().st_mode) == 0o644
    (ops / "nginx.conf").write_text("custom configuration\n")
    (ops / "ledgeros.caddy").write_text("site route")
    (installed / "backups/keep.dump").write_bytes(b"accounting data")
    result = invoke(installed)
    assert result.returncode == 0, result.stderr
    assert (ops / "runtime.env").read_bytes() == before
    assert (ops / "nginx.conf").read_text() == "custom configuration\n"
    assert (ops / "ledgeros.caddy").read_text() == "site route"
    assert (installed / "backups/keep.dump").read_bytes() == b"accounting data"
    assert all(key not in result.stdout + result.stderr for key in keys)


def test_rerun_leaves_legacy_tls_configuration_intact(installed):
    config = installed / "ops/runtime.env"
    config.write_text(config.read_text() + "HTTPS_BIND_IP=127.0.0.1\n")
    before = config.read_bytes()

    result = invoke(installed)

    assert result.returncode != 0
    assert "fresh installation behind shared Caddy" in result.stderr
    assert config.read_bytes() == before


def test_symlink_does_not_replace_existing_configuration(installed):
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
    gateway = compose["services"]["gateway"]
    assert gateway["ports"] == ["127.0.0.1:18080:8080"]
    assert gateway["networks"] == ["application"]
    assert "staticfiles:/staticfiles:ro" in gateway["volumes"]
    site = (ops / "ledgeros.caddy").read_text()
    assert site.startswith("ledgeros.forteresources.com {")
    assert "reverse_proxy 127.0.0.1:18080" in site
    assert "dns googleclouddns" in site
    assert "dns_challenge_override_domain {$ACME_DNS_TARGET}" in site
    assert compose["networks"]["database"]["internal"]
    assert compose["services"]["web"]["build"]["context"] == str(installed / "release")
    stub = tmp_path / "docker"
    executable(stub, 'printf "%s\\n" "${NGINX_IMAGE:-not-exported}" "$*"\n')
    env = {**os.environ, "PATH": str(tmp_path) + ":" + os.environ["PATH"], "NGINX_IMAGE": "unreviewed:latest"}
    run = subprocess.run([str(ops / "compose.sh"), "config", "--quiet"], env=env, capture_output=True, text=True)
    assert run.returncode == 0
    assert run.stdout.startswith("not-exported\n")
    assert "--project-name ledgeros-server" in run.stdout
    run = subprocess.run([str(ops / "compose.sh"), "--project", "ledgeros-restore", "ps"], env=env, capture_output=True, text=True)
    assert "--project-name ledgeros-restore" in run.stdout


def test_preflight_rejects_unsafe_permissions_and_weak_secret(installed):
    path = installed / "ops/preflight.py"
    run = subprocess.run([sys.executable, str(path), "--config-only"], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    config = installed / "ops/runtime.env"
    config.chmod(0o644)
    assert subprocess.run([sys.executable, str(path), "--config-only"], capture_output=True).returncode != 0
    config.chmod(0o600)
    key = env_values(installed)["DJANGO_SECRET_KEY"]
    config.write_text(config.read_text().replace(key, "short"))
    assert subprocess.run([sys.executable, str(path), "--config-only"], capture_output=True).returncode != 0


@pytest.mark.parametrize(
    "daemon, accepted",
    [("linux 28.0.0", True), ("linux 29.1.2", True), ("linux 27.5.1", False), ("windows 28.0.0", False)],
)
def test_preflight_requires_linux_docker_with_safe_loopback_binding(installed, tmp_path, daemon, accepted):
    stub = tmp_path / "docker"
    executable(stub, 'if [ "$1" = info ]; then printf "%s\\n" "$QA_DAEMON"; fi\n')
    env = {**os.environ, "PATH": str(tmp_path) + ":" + os.environ["PATH"], "QA_DAEMON": daemon}
    run = subprocess.run([sys.executable, str(installed / "ops/preflight.py")], env=env, capture_output=True, text=True)
    if accepted:
        assert run.returncode == 0, run.stderr
        assert "Preflight passed." in run.stdout
    else:
        assert run.returncode != 0
        assert "Docker Engine 28 or newer on Linux" in run.stderr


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


@pytest.mark.parametrize("host", ["https://example.net", "*.example.net", "a..net", "127.0.0.1",
                                  "a.net:443", "-bad.net", "ab cd.net", "x.net\n", "a" * 64 + ".net"])
def test_invalid_hostname_leaves_checkout_clean(checkout, host):
    assert invoke(checkout, "--hostname", host).returncode
    assert not (checkout / "ops").exists()


def test_hostname_lifecycle(installed, tmp_path):
    ops = installed / "ops"
    original = (ops / "runtime.env").read_bytes()
    default = "ledgeros.forteresources.com"
    host = "books.example.net"
    files = ("server_settings.py", "nginx.conf", "compose.server.yml", "ledgeros.caddy", "staging.caddy")
    for name in files:
        assert default in (ops / name).read_text()
    assert invoke(installed, "--hostname", host).returncode
    assert invoke(installed, "--change-hostname", host).returncode == 0
    (ops / "nginx.conf").unlink()
    assert invoke(installed, "--install-systemd", "--systemd-dir", str(tmp_path / "units")).returncode == 0
    for name in files:
        content = (ops / name).read_text()
        assert host in content and default not in content
    assert (ops / "runtime.env").read_bytes() == original
    check = [sys.executable, str(ops / "preflight.py"), "--config-only"]
    assert subprocess.run(check).returncode == 0
    for name in files:
        path = ops / name
        saved = path.read_text()
        path.write_text(saved.replace(host, default, 1))
        result = subprocess.run(check, capture_output=True, text=True)
        assert result.returncode and name in result.stderr
        path.write_text(saved)


def test_adopt_legacy_and_detect_import_drift(checkout, tmp_path):
    host = "ledgeros.forteresources.net"
    assert invoke(checkout, "--hostname", host).returncode == 0
    ops = checkout / "ops"
    (ops / "hostname").unlink()
    (ops / "staging.caddy").unlink()
    assert invoke(checkout).returncode
    assert invoke(checkout, "--change-hostname", host).returncode == 0
    site = tmp_path / "ledgeros.caddy"
    site.write_text("old.example.com {}")
    result = subprocess.run([sys.executable, str(ops / "preflight.py"), "--config-only",
                             "--imported-site", str(site)], capture_output=True, text=True)
    assert result.returncode and str(site) in result.stderr
    (ops / "nginx.conf").write_text("custom")
    assert invoke(checkout, "--change-hostname", "new.example.net").returncode
    assert (ops / "hostname").read_text().strip() == host


def test_effective_caddy_route(installed):
    import json

    ops = installed / "ops"
    host = (ops / "hostname").read_text().strip()
    command = [sys.executable, str(ops / "preflight.py"), "--config-only", "--caddy-json"]

    def route(name, port):
        return {"match": [{"host": [name]}],
                "handle": [{"handler": "subroute", "routes": [{"handle": [
                    {"handler": "reverse_proxy", "upstreams": [{"dial": f"127.0.0.1:{port}"}]}
                ]}]}]}

    def check(*routes):
        server = {"routes": [route("other.example.net", 18081), *routes]}
        config = {"apps": {"http": {"servers": {"srv0": server}}}}
        return subprocess.run(command, input=json.dumps(config), capture_output=True, text=True)

    assert check(route(host, 18080)).returncode == 0
    assert check().returncode
    assert check(route("stale.example.net", 18080)).returncode
    assert check(route(host, 18080), route("stale.example.net", 18080)).returncode


def test_change_preserves_custom_settings_and_backups(installed):
    ops = installed / "ops"
    site = ops / "ledgeros.caddy"
    site.write_text(site.read_text() + "# local settings for ledgeros.forteresources.com\n")
    before = site.read_bytes()
    result = invoke(installed, "--change-hostname", "Books.Example.NET")
    assert result.returncode == 0, result.stderr
    assert site.read_text().startswith("books.example.net {")
    assert site.read_text().endswith("# local settings for ledgeros.forteresources.com\n")
    assert next(ops.glob("hostname-backup-*/ledgeros.caddy")).read_bytes() == before
    assert (ops / "hostname").read_text() == "books.example.net\n"


def prepare_candidate(root, *args):
    return subprocess.run(
        [sys.executable, str(root / "release/deploy/ubuntu/prepare_upgrade.py"),
         "--root", str(root), *args], capture_output=True, text=True,
    )


def test_candidate_upgrades_real_legacy_validator_without_mutating_live_files(installed):
    ops = installed / "ops"
    fixture = PACKAGE / "tests/fixtures/legacy-c26daec"
    for name in ("deployment_config.py", "preflight.py"):
        shutil.copyfile(fixture / name, ops / name)
    (ops / "hostname").unlink()
    (ops / "staging.caddy").unlink()
    (ops / "nginx.conf").write_text((ops / "nginx.conf").read_text() + "# local customization\n")
    before = {p.relative_to(ops): p.read_bytes() for p in ops.rglob("*") if p.is_file()}
    result = prepare_candidate(installed, "--hostname", "ledgeros.forteresources.com")
    assert result.returncode == 0, result.stderr
    candidate = next(installed.glob("upgrade-candidate-*")) / "ops"
    assert before == {p.relative_to(ops): p.read_bytes() for p in ops.rglob("*") if p.is_file()}
    for name in ("runtime.env", "api_clients.yml"):
        assert (candidate / name).read_bytes() == before[Path(name)]
    assert (candidate / "hostname").read_text() == "ledgeros.forteresources.com\n"
    assert (candidate / "staging.caddy").exists()
    assert "# local customization" not in (candidate / "nginx.conf").read_text()
    assert "Review all configuration differences" in result.stdout
    assert "@DEPLOY_ROOT@" not in (candidate / "compose.server.yml").read_text()
    assert str(installed / "release") in (candidate / "compose.server.yml").read_text()
    check = subprocess.run([sys.executable, str(candidate / "preflight.py"), "--config-only"], capture_output=True, text=True)
    assert check.returncode == 0, check.stderr
    secret = env_values(installed)["POSTGRES_PASSWORD"]
    assert secret not in result.stdout + result.stderr


def test_candidate_requires_verified_legacy_name_and_rejects_rename(installed):
    assert prepare_candidate(installed, "--hostname", "other.example.net").returncode
    (installed / "ops/hostname").unlink()
    assert prepare_candidate(installed).returncode
    assert not list(installed.glob("upgrade-candidate-*"))


def test_candidate_rejects_secret_symlink(installed):
    secret = installed / "ops/runtime.env"
    external = installed / "saved.env"
    secret.rename(external)
    secret.symlink_to(external)
    assert prepare_candidate(installed).returncode
    assert not list(installed.glob("upgrade-candidate-*"))


def test_candidate_for_current_installation_preserves_credentials(installed):
    result = prepare_candidate(installed)
    assert result.returncode == 0, result.stderr
    candidate = next(installed.glob("upgrade-candidate-*")) / "ops"
    assert (candidate / "runtime.env").read_bytes() == (installed / "ops/runtime.env").read_bytes()
    assert stat.S_IMODE(candidate.stat().st_mode) == 0o700
    assert stat.S_IMODE((candidate / "runtime.env").stat().st_mode) == 0o600


def operator_shell(ops, commands, env=None):
    return subprocess.run(['bash', '-c', commands], cwd=ops, env=env,
                          capture_output=True, text=True)


def configure_operator(ops, **values):
    path = ops / 'operator-site.env'
    content = path.read_text()
    for key, value in values.items():
        import re
        content = re.sub(rf'^{key}=.*$', f'{key}={value}', content, flags=re.M)
    path.write_text(content)


def test_operator_install_loading_and_rerun_preservation(installed):
    ops = installed / 'ops'
    for name in ('operator-common.sh', 'operator-application.sh', 'operator-infrastructure.sh'):
        assert subprocess.run(['bash', '-n', str(ops / name)]).returncode == 0
    run = operator_shell(ops, '. ./operator-application.sh && type dc && ! type check_ledgeros_site')
    assert run.returncode == 0, run.stderr
    run = operator_shell(ops, '. ./operator-infrastructure.sh && type check_ledgeros_site && ! type dc')
    assert run.returncode == 0, run.stderr
    assert operator_shell(ops, '. ./operator-application.sh && ledgeros_require SERVER_IP').returncode
    configure_operator(ops, SERVER_IP='192.168.50.20')
    before = (ops / 'operator-site.env').read_bytes()
    assert invoke(installed).returncode == 0
    assert (ops / 'operator-site.env').read_bytes() == before
    run = operator_shell(ops, '. ./operator-application.sh && ledgeros_require SERVER_IP && printf "%s" "$APP_HOST"')
    assert run.returncode == 0 and run.stdout == 'ledgeros.forteresources.com'
    assert invoke(installed, '--change-hostname', 'new.example.net').returncode == 0
    run = operator_shell(ops, '. ./operator-application.sh && printf "%s" "$CHALLENGE_NAME"')
    assert run.stdout == '_acme-challenge.new.example.net'


def test_operator_upgrade_preserves_settings_and_adopts_missing_package(installed):
    ops = installed / 'ops'
    configure_operator(ops, SERVER_IP='192.168.50.20')
    original = (ops / 'operator-site.env').read_bytes()
    (ops / 'operator-application.sh').write_text('# old custom helper\n')
    assert prepare_candidate(installed).returncode == 0
    candidate = next(installed.glob('upgrade-candidate-*')) / 'ops'
    assert (candidate / 'operator-site.env').read_bytes() == original
    assert '# old custom helper' not in (candidate / 'operator-application.sh').read_text()
    assert (ops / 'operator-application.sh').read_text() == '# old custom helper\n'
    assert operator_shell(candidate, '. ./operator-application.sh && ledgeros_require SERVER_IP').returncode == 0
    # A legacy install has no packaged helpers. Setup adds them without changing local legacy files.
    legacy = installed / 'ledgeros-site.sh'
    legacy.write_text('echo DO_NOT_EXECUTE\ncustom_function() { :; }\n')
    for path in ops.glob('operator*'):
        path.unlink()
    assert invoke(installed).returncode == 0
    assert legacy.read_text() == 'echo DO_NOT_EXECUTE\ncustom_function() { :; }\n'
    assert operator_shell(ops, '. ./operator-application.sh').returncode == 0
    assert operator_shell(ops, '. ./operator-application.sh && ledgeros_require SERVER_IP').returncode


@pytest.mark.parametrize('problem', ['symlink', 'permissions', 'executable_value', 'missing_loader'])
def test_operator_rejects_unsafe_or_missing_configuration(installed, problem):
    ops = installed / 'ops'
    path = ops / 'operator-site.env'
    if problem == 'symlink':
        saved = ops / 'saved-site.env'
        path.rename(saved)
        path.symlink_to(saved)
        assert prepare_candidate(installed).returncode
    elif problem == 'permissions':
        path.chmod(0o644)
        assert prepare_candidate(installed).returncode
    elif problem == 'executable_value':
        configure_operator(ops, SERVER_IP='$(touch /tmp/ledgeros-unwanted-execution)')
    else:
        (ops / 'operator_config.py').unlink()
    run = operator_shell(ops, '. ./operator-application.sh')
    assert run.returncode != 0
    assert run.stderr


@pytest.mark.parametrize('mode', ['candidate', 'live'])
@pytest.mark.parametrize('failure', ['none', 'adapt', 'preflight', 'missing_tree', 'pending'])
def test_operator_caddy_selection_and_failure_propagation(installed, tmp_path, mode, failure):
    import json
    ops = installed / 'ops'
    host = (ops / 'hostname').read_text().strip()
    for tree in ('candidate', 'live'):
        directory = tmp_path / tree
        (directory / 'sites').mkdir(parents=True)
        (directory / 'Caddyfile').write_text('import sites/*.caddy\n')
        shutil.copyfile(ops / 'ledgeros.caddy', directory / 'sites/ledgeros.caddy')
    credential_env = tmp_path / 'caddy.env'
    credential_env.touch()
    caddy = tmp_path / 'caddy'
    executable(caddy, 'exit 99\n')
    # systemd-run is stubbed; only adapt --validate is permitted, never service activation.
    executable(tmp_path / 'systemd-run', '''printf '%s\\n' "$*" > "$QA_ARGS"
[[ "$*" == *" adapt --validate --config "* ]] || exit 90
cat "$QA_JSON"
[ "$QA_FAILURE" != adapt ]
''')
    route = {'match': [{'host': [host]}], 'handle': [
        {'handler': 'reverse_proxy', 'upstreams': [{'dial': '127.0.0.1:18080'}]}]}
    payload = tmp_path / 'adapted.json'
    payload.write_text(json.dumps({'apps': {'http': {'servers': {'srv0': {'routes': [route]}}}}}))
    configure_operator(ops, SERVER_IP='192.168.50.20', ACME_DNS_TARGET='books.acme.example.net',
                       ACME_EMAIL='ops@example.net', GCP_PROJECT='test-project',
                       CADDY_CANDIDATE_DIR=str(tmp_path / 'candidate'), CADDY_LIVE_DIR=str(tmp_path / 'live'),
                       CADDY_ENV_FILE=str(credential_env), CADDY_BINARY=str(caddy))
    if failure == 'preflight':
        (tmp_path / mode / 'sites/ledgeros.caddy').write_text('stale.example.net {}')
    elif failure == 'missing_tree':
        (tmp_path / mode / 'Caddyfile').unlink()
    elif failure == 'pending':
        configure_operator(ops, GCP_PROJECT='PENDING')
    env = {**os.environ, 'PATH': str(tmp_path) + ':' + os.environ['PATH'],
           'QA_ARGS': str(tmp_path / 'args'), 'QA_JSON': str(payload), 'QA_FAILURE': failure}
    before = {p: p.read_bytes() for p in ops.iterdir() if p.is_file()}
    run = operator_shell(ops, f'. ./operator-infrastructure.sh && check_ledgeros_site {mode}', env)
    assert (run.returncode == 0) == (failure == 'none'), run.stdout + run.stderr
    if failure in ('pending', 'missing_tree'):
        assert not (tmp_path / 'args').exists()
    else:
        assert str(tmp_path / mode / 'Caddyfile') in (tmp_path / 'args').read_text()
    assert before == {p: p.read_bytes() for p in ops.iterdir() if p.is_file()}


def test_operator_rejects_alias_of_live_tree_and_bad_mode(installed, tmp_path):
    ops = installed / 'ops'
    live = tmp_path / 'live'
    live.mkdir()
    candidate = tmp_path / 'candidate'
    candidate.symlink_to(live, target_is_directory=True)
    configure_operator(ops, CADDY_CANDIDATE_DIR=str(candidate), CADDY_LIVE_DIR=str(live))
    run = operator_shell(ops, '. ./operator-infrastructure.sh')
    assert run.returncode and 'must differ' in run.stderr
    configure_operator(ops, CADDY_CANDIDATE_DIR=str(tmp_path / 'different'))
    run = operator_shell(ops, '. ./operator-infrastructure.sh && check_ledgeros_site unknown')
    assert run.returncode
