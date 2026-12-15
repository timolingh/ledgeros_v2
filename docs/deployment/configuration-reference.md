# Configuration reference

[Return to the installation guide](../deployment-manual.md). This reference describes the hostname-aware `prod_readiness` installer; it does not add application features. Do not use the development Compose file for server operations.

## Authoritative settings and paths

| Parameter or path | Owner / purpose |
|---|---|
| `/srv/ledgeros/ops/hostname` | Canonical application name, written by setup. Read it; change it only via `setup.py --change-hostname`. |
| `/srv/ledgeros/release` | Approved source checkout, including installer/templates |
| `/srv/ledgeros/ops` | Root-owned mode 700 installed settings/scripts; files are preserved on setup reruns |
| `/srv/ledgeros/ops/runtime.env` | Root-owned mode 600 configuration and generated application/database/integration secrets; data file, not a shell script |
| `/srv/ledgeros/ops/compose.sh` | Server Compose wrapper, project `ledgeros-server`, protects environment selection |
| `/srv/ledgeros/ops/{server_settings.py,compose.server.yml,nginx.conf,ledgeros.caddy,staging.caddy}` | Generated hostname-dependent files; do not separately substitute the hostname |
| `/srv/ledgeros/ops/{deployment_config.py,preflight.py}` | Installed configuration checks and running validation |
| `/srv/ledgeros/ops/api_clients.yml` | Optional integration-client registry |
| `/srv/ledgeros/backups` | Protected local backup staging, not an independent backup destination |
| `/etc/caddy/Caddyfile` | Shared host Caddy global options and imports, owned by proxy administrator; private IPv4 bind is configured here |
| `/etc/ledgeros-candidate/` | Separate Caddyfile and sites directory for review and validation before activation |
| `/etc/caddy/sites/ledgeros.caddy` | Imported copy of the generated production fragment; installed explicitly by proxy owner |
| `/etc/caddy/cloud-dns.env` | Root-only systemd environment, includes actual DNS project ID, override target, credential path and staging ACME contact |
| `/etc/caddy/google-cloud-dns.json` | Approved active service-account key baseline; root:caddy 640; protect key material |
| `/var/lib/caddy/.local/share/caddy` | Typical persistent production Caddy account/cert/key storage (verify actual service configuration) |
| `/var/lib/ledgeros-acme-staging` | Separate test config, ACME account/cert/key material; temporary service, persistent test storage |
| `127.0.0.1:18080` | Fixed backend host port; gateway maps container 8080 to loopback |

The supplied installer supports `--hostname`, `--change-hostname`, `--root`, `--install-systemd`, and first-install image/Gunicorn options. It does not offer an IP, Cloud DNS project or target option. Do not invent one. A custom root requires adapting all paths and matching checkout location. Use the standard root in this guide. For exact implementation see [setup.py](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/setup.py), [deployment README](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/README.md) and [runtime reference](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/runtime.env.example).

## Shell conventions

**Where:** Ubuntu root, after Step 3 setup. Create this small, non-secret operator helper once for the remainder of the runbook; it is not an installer feature. It reads the canonical hostname rather than duplicating it. Revisit the DNS parameters when a hostname or delegated zone changes. On existing installations merge the function below into the helper, preserving approved site values. Earlier versions always inspected the live directory even when passed a candidate argument. Never source application or Caddy environment files.

```bash
umask 077
nano /root/ledgeros-site.sh
```

File contents: replace illustrative values with the worksheet. The actual Cloud project ID and assigned NS can remain explicit placeholders until Step 5. Do not proceed with placeholder values at a dependent step.

```bash
APP_HOST=$(cat /srv/ledgeros/ops/hostname) || return 1
export APP_HOST
export SERVER_IP='192.168.50.20'
export PARENT_DOMAIN='example.net'
export DNS_ZONE='acme.example.net'
export CHALLENGE_NAME="_acme-challenge.$APP_HOST"
export ACME_DNS_TARGET='ledgeros.acme.example.net'
export ACME_EMAIL='ops@example.net'
export GCP_PROJECT='REPLACE_WITH_ACTUAL_PROJECT_ID'
export ASSIGNED_NS='REPLACE_WITH_ACTUAL_ASSIGNED_NS'

dc() { /srv/ledgeros/ops/compose.sh "$@"; }

check_ledgeros_site() {
  (
    set -o pipefail
    case "${1:-}" in
      candidate) config_dir=/etc/ledgeros-candidate ;;
      live) config_dir=/etc/caddy ;;
      *) echo "Use check_ledgeros_site candidate or check_ledgeros_site live" >&2; exit 2 ;;
    esac
    systemd-run --quiet --wait --pipe --collect --property=User=caddy \
      --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
      /usr/bin/caddy adapt --validate --config "$config_dir/Caddyfile" \
        --adapter caddyfile |
      python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
        --imported-site "$config_dir/sites/ledgeros.caddy"
  )
}
```

The helper contains shell code and non-secret settings; make it root-owned, not world-writable. The candidate Caddy check is usable after Caddy is configured (Step 6); the subshell checks the whole pipeline's exit status. It sends adapted JSON directly to preflight instead of dumping it. If a nonstandard shared proxy is used, the proxy owner must adapt the service environment and config path to the actual setup.

```bash
chown root:root /root/ledgeros-site.sh
chmod 0600 /root/ledgeros-site.sh
bash -n /root/ledgeros-site.sh
. /root/ledgeros-site.sh
printf '%s\n' "$APP_HOST" "$SERVER_IP" "$PARENT_DOMAIN" "$DNS_ZONE" \
  "$CHALLENGE_NAME" "$ACME_DNS_TARGET" "$ACME_EMAIL"
```

Expected: actual approved hostname and values, no reserved examples. Confirm `APP_HOST` against `cat /srv/ledgeros/ops/hostname`. Shell variables/functions disappear when you log out; after each SSH reconnect:

```bash
sudo -i
. /root/ledgeros-site.sh
```

For a client terminal, define only the required actual `APP_HOST` and `SERVER_IP` in that terminal. Never copy the root helper to a client. `dc ps` is equivalent to `/srv/ledgeros/ops/compose.sh ps`; use the full path if preferred. Do not mix the development Compose configuration or alter the production project name. In a restore drill use the explicit separate project. Never run `make reset` or remove production volumes.

## Runtime configuration

**Where:** Ubuntu root. Edit the installed file only when the documented task requires it:

```bash
nano /srv/ledgeros/ops/runtime.env
stat -c '%a %U:%G %n' /srv/ledgeros/ops/runtime.env
```

Enter one `NAME=value` per line, without quoting or executing. Keep generated passwords and keys. The `runtime.env.example` in the release is explanatory only; do not replace generated secrets with its placeholders. Expected `600 root:root`. Selected application config and recovery files are root-owned mode 644 so UID 10001 can read them inside containers; the private `ops` directory remains 700. Anyone with Docker root-equivalent access can read secrets. Investigate a particular file's permissions instead of loosening directories. Changing the runtime DB password does not update the existing PostgreSQL role.

## What preflight verifies

| Command | Scope |
|---|---|
| `python3 /srv/ledgeros/ops/preflight.py` | Root ownership, protected files, installed hostname consistency, runtime settings, Docker Linux 28+, Compose syntax, digest notice |
| `python3 /srv/ledgeros/ops/preflight.py --config-only` | Configuration only; no Docker probes |
| `python3 /srv/ledgeros/ops/preflight.py --running --imported-site /etc/caddy/sites/ledgeros.caddy` | Standard preflight plus relevant Django settings, running web health-check, gateway mount, exact loopback publication, correct-host response and wrong-host rejection; compares imported site to generated site |
| `check_ledgeros_site candidate` | Validate the separate candidate tree and compare its site with the generated source through Step 9 |
| `check_ledgeros_site live` | Validate the on-disk production tree after promotion in Step 10, before service activation |
| Local Caddy admin JSON piped to `preflight.py --config-only --caddy-json --imported-site ...` | Effective active route; Step 10 includes full command |

`--config-only` and `--running` are mutually exclusive. `--caddy-json` expects JSON on stdin. The check requires one route for the installed exact name to 127.0.0.1:18080; it does not certify every TLS, proxy header or network rule. Never dump the full JSON to a public log. The imported-site check compares bytes: merge reviewed customizations into the installed fragment and then install that same fragment. For a mismatch, use the explicit change/adoption procedure or correct the identified stale file with owner review, not broad allowed hosts. Running preflight tests relevant settings but not every application security property, accounting accuracy, migrations, backups, public certificate trust or automatic renewal.

## Review and pin images

**Where:** Ubuntu root and release owner. Before building, inspect the non-secret release settings:

```bash
grep -E '^(PYTHON_IMAGE|POSTGRES_IMAGE|NGINX_IMAGE|GUNICORN_VERSION|LEDGEROS_APP_IMAGE)=' \
  /srv/ledgeros/ops/runtime.env
```

For each approved external image, pull and record its digest. The baseline tags below are examples; select approved compatible images and architecture. Do not change PostgreSQL major version against an initialized data directory.

```bash
docker pull python:3.12-slim
docker image inspect python:3.12-slim --format '{{json .RepoDigests}}'
docker pull postgres:16
docker image inspect postgres:16 --format '{{json .RepoDigests}}'
docker pull nginx:stable-alpine
docker image inspect nginx:stable-alpine --format '{{json .RepoDigests}}'
```

Expect repository references containing `@sha256:` and a real digest. Record reviewed reference, selected platform, image ID and provenance; for multi-platform images distinguish the manifest reference and the selected platform. Set the three image fields in `runtime.env` to the actual approved digest references (for instance `PYTHON_IMAGE=python:3.12-slim@sha256:REPLACE_WITH_REVIEWED_DIGEST`; do not paste the placeholder as a real digest). Preserve permissions. Gunicorn is explicitly versioned; dependency ranges may still resolve differently on future builds. A moving tag or hash you computed yourself is not proof of trusted provenance.

```bash
python3 /srv/ledgeros/ops/preflight.py
```

Require `Preflight passed`. The image-tag notice is non-blocking during evaluation, but review/pin, rebuild and retest before acceptance. Resolve any nonzero exit or `Preflight stopped`. Never print unfiltered `dc config` because it can contain secrets.

After `dc build web`, retain the image's local ID, architecture and package inventory:

```bash
dc run --rm --no-deps web pip freeze
docker image inspect ledgeros-server:initial --format '{{.Id}} {{.Os}}/{{.Architecture}}'
```

Substitute the actual `LEDGEROS_APP_IMAGE` tag in the second command. Locally built images might not have a registry digest. Save a reviewed image archive/checksum or protected registry copy as in [upgrade and rollback](upgrade.md); use a unique release tag for each different build. Include the release commit and inventories in the recovery set.

## Security and application limitations

The installed files already configure the following protections. Review them before acceptance; you do not need to implement them again.

| Control | What it does |
|---|---|
| HTTPS and secure cookies | Caddy accepts encrypted client traffic; Django redirects insecure requests and restricts cookies to HTTPS |
| Exact hostname | Django accepts only the approved application hostname as generated from `ops/hostname` |
| Debugging disabled | Production responses do not expose Django debug pages |
| Private database network | Clients cannot connect directly to PostgreSQL through a published port |
| Restricted application user | Gunicorn runs as user ID 10001 inside its container |
| Restricted build contents | The production Dockerfile copies application files; runtime secrets and backups are excluded |

The initial upload/request limit is 2 MB, and an application worker times out after 60 seconds. Investigate slow reports or integrations before changing those limits. If an accounting request times out, determine whether it completed before retrying it. Preserve the original operation identity; do not enable automatic proxy retries for accounting writes.

Django also sends a short HTTP Strict Transport Security (HSTS) policy, telling browsers to use HTTPS for this host. Extending it to all subdomains or requesting browser preloading affects the domain more broadly and requires domain-owner approval.

**Database access limitation:** LedgerOS currently connects to PostgreSQL using an account with full database administrative privileges (a superuser). The same account handles everyday operations and migrations, which change the database structure during installation or upgrades. Everyday operations do not need this access. If the application or credentials are compromised, an attacker could change or delete tables, modify database users, or access other databases in the same PostgreSQL instance. A private container network reduces direct exposure but does not restrict the application's own database permissions.

A safer design uses a restricted application account and a separate migration account. The installer does not configure these; they require additional provisioning and testing. Record the limitation in the security review and decide whether remediation is required before production acceptance or may be deferred under an approved exception.

**Password changes:** Changing `runtime.env` alone does not change an existing PostgreSQL account password. Coordinate changes to both. Application date handling continues to use UTC.

**Connections to other applications (optional):** An integration lets other software send requests to LedgerOS through its application programming interface (API). For example, a separately implemented and authorized property management application could submit accounting transactions. A fresh installation has no authorized integration clients; generating an integration secret alone does not authorize one. Browser-based use does not require integration setup, which can be deferred. LedgerOS is not yet a complete standalone bookkeeping interface; see the [product overview](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/docs/PRD.md).

If needed, follow the [integration specification](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/docs/PRD.md#integration). Give each external application its own client identity and secret, and grant only the operations (scopes) and event types it needs. Store secrets in `runtime.env` and client definitions in `/srv/ledgeros/ops/api_clients.yml`; omit `api_key_env` as specified there. With owner approval edit the exact files using `nano /srv/ledgeros/ops/runtime.env` and `nano /srv/ledgeros/ops/api_clients.yml`; preserve secret permissions and follow the integration specification for actual client fields. This is optional, not a prerequisite for browser access. Recreate `web` after changing its environment, then recreate `gateway` so Nginx resolves the current web container. Have the application owner review permissions and retry behavior before enabling submissions. Other API authentication mechanisms, including Django user authentication, are separate from the integration-client registry; review their limitations in the specification.
