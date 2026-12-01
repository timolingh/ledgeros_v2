# Ubuntu Docker deployment

Run the installer from the checkout at `/srv/ledgeros/release`:

```bash
sudo python3 /srv/ledgeros/release/deploy/ubuntu/setup.py \
  --lan-ip 192.168.50.20 --client-cidr 192.168.50.0/24
```

Replace both network values. Setup generates independent secrets and installs configuration/scripts into `/srv/ledgeros/ops`, plus TLS and backup directories. It preserves existing files on repeat runs, rejects conflicting site inputs and unsafe symlink destinations, and never starts Docker, changes firewall rules, runs migrations or enables services.

The administrator installs Docker Engine and supplies internal DNS, a trusted certificate for `ledgeros.forteresources.com`, network restrictions and an encrypted off-host backup destination. Follow the [deployment manual](../../docs/deployment-manual.md) for the complete sequence.

Client hostnames follow `[appname].forteresources.com`; LedgerOS uses `https://ledgeros.forteresources.com/admin/`. An existing installation using the bare domain needs the manual's [hostname update procedure](../../docs/deployment-manual.md#update-an-existing-installations-hostname), because setup preserves installed files.

| Repository location | Installed purpose |
|---|---|
| `setup.py` | Standard-library installer; default root `/srv/ledgeros` |
| `runtime.env.example` | Key reference without actual secrets; setup creates the real file |
| `templates/Dockerfile` and its ignore file | Production Gunicorn image, UID 10001, positive source-copy list |
| `templates/compose.server.yml` | Nginx, web, PostgreSQL; loopback HTTPS only by default |
| `templates/compose.sh` | Explicit project/config wrapper; prevents caller env overrides |
| `templates/preflight.py` | Configuration, permissions, TLS name/key/expiry and Docker validation |
| `templates/firewall.sh` | Single private client-CIDR restriction for the iptables backend |
| `templates/backup.sh` | Fail-on-error custom-format dump, archive check and checksum |
| `templates/recovery_snapshot.py` | Read-only Accounting fingerprints and balances |
| `templates/systemd/` | Boot, firewall and nightly backup units; copied but never enabled by setup |
| `tests/` | Temporary-install and failure-path tests |

Use `--root /another/path` only with the checkout at `/another/path/release`. Root paths must contain no spaces or shell/systemd metacharacters. Optional `--python-image`, `--postgres-image`, `--nginx-image` and `--gunicorn-version` select first-install defaults. Existing runtime values are always preserved; changing CLI defaults on a repeat run does not rotate secrets or upgrade images.

`--install-systemd` copies the installed unit templates into `/etc/systemd/system` but does not reload/enable/start them. Existing files are preserved, including custom schedules. Review template changes during upgrades and apply them deliberately; setup does not silently overwrite site configuration. `ops/installation.json` records installation paths without credentials.

Default image tags support initial testing. Pin reviewed base-image digests and retain the built application image/inventory for production; a rebuild can resolve changed application dependency ranges. The pinned Gunicorn dependency is recorded in the package; source release information is available on [PyPI](https://pypi.org/project/gunicorn/27.0.1/).

Tests run in the existing development container:

```bash
docker compose -f docker-compose.yml run --rm --no-deps web pytest deploy/ubuntu/tests
```

They do not install services, change real firewall rules or access accounting data. Actual Ubuntu startup, firewall denial, trusted client TLS, renewal and off-host restoration remain deployment acceptance work.
