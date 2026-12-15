# Ubuntu Docker deployment behind shared Caddy

Replace `books.example.net` with your approved DNS name. For a fresh installation, check out the repository at `/srv/ledgeros/release` and run:

```bash
sudo python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --hostname books.example.net
```

Setup records one validated name in `ops/hostname` and renders Django, the Compose health check, Nginx and the production and staging Caddy files. The fresh-install default is `ledgeros.forteresources.com`. Reruns reuse the recorded name. Follow [Change or adopt a hostname](../../docs/deployment-manual.md#change-or-adopt-a-hostname) for existing installations, including those with manual corrections. Only the Caddy administrator installs the production fragment into the shared proxy.

Setup generates independent secrets, installs configuration and scripts in `/srv/ledgeros/ops`, and creates the backup directory. It preserves installed files on repeat runs. Follow the [deployment manual](../../docs/deployment-manual.md) to build and initialize the stack with Docker Engine 28 or newer, configure private access and verify backups and recovery.

The shared Ubuntu Caddy service owns HTTPS on `172.16.1.20:443`. The Caddy administrator imports the installed `ops/ledgeros.caddy` site, supplies the Google Cloud DNS module, delegated validation target and scoped credentials, and verifies automatic DNS-01 issuance and renewal. Approved LAN and VPN clients use `https://YOUR_HOSTNAME/admin/`. Docker publishes the LedgerOS gateway only at `127.0.0.1:18080`. The gateway serves static files and forwards application requests to Gunicorn on a container network. PostgreSQL has no published port.

| Repository location | Installed purpose |
|---|---|
| `setup.py` | Standard-library installer. Default root `/srv/ledgeros` |
| `runtime.env.example` | Key reference. Setup records one validated name in `ops/hostname` and renders Django, the Compose health check, Nginx and the production and staging Caddy files. The fresh-install default is `ledgeros.forteresources.com`. Reruns reuse the recorded name. Follow [Change or adopt a hostname](../../docs/deployment-manual.md#change-or-adopt-a-hostname) for existing installations, including those with manual corrections. Only the Caddy administrator installs the production fragment into the shared proxy.

Setup generates the protected runtime file |
| `templates/Dockerfile` and its ignore file | Production Gunicorn image, UID 10001 and explicit source-copy list |
| `templates/compose.server.yml` | Loopback HTTP gateway, web and PostgreSQL |
| `templates/ledgeros.caddy` | LedgerOS site for host Caddy with automatic TLS via a delegated Google Cloud DNS validation zone |
| `templates/compose.sh` | Explicit project/config wrapper that strips caller environment overrides |
| `templates/preflight.py` | Configuration, permissions, Docker version and Compose validation |
| `templates/backup.sh` | Logical database dump with archive and checksum verification |
| `templates/recovery_snapshot.py` | Read-only accounting fingerprints and balances |
| `templates/systemd/` | LedgerOS startup and nightly backup units |
| `tests/` | Temporary-install and failure-path tests |

Use `--root /another/path` only with the checkout at `/another/path/release`. Optional `--python-image`, `--postgres-image`, `--nginx-image` and `--gunicorn-version` select first-install defaults. Pin reviewed base-image digests and retain the built application image and package inventory for production.

`--install-systemd` copies missing LedgerOS unit files into `/etc/systemd/system`. Follow the [boot procedure](../../docs/deployment-manual.md#install-boot-services) to enable them. The shared Caddy administrator maintains the proxy service, its credentials and its certificate storage.

Run the package tests from the development checkout:

```bash
docker compose run --rm --no-deps web pytest deploy/ubuntu/tests
```
