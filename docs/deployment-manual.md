# LedgerOS Ubuntu Server Deployment Manual

Docker Engine on Ubuntu Server with internal HTTPS access  
Packaged deployment edition 30 November 2026

Deploy LedgerOS on an Ubuntu Linux server, with users accessing **`https://ledgeros.forteresources.com/admin/`** from approved internal networks. Internal DNS resolves `ledgeros.forteresources.com` to the server. An Nginx container terminates HTTPS and forwards requests to Gunicorn; PostgreSQL stores the books in a persistent Docker volume. Only HTTPS is published to clients. Start with loopback-only access, complete the network controls, then explicitly enable internal client access on the server's private IPv4 address.

Application hostnames follow `[appname].forteresources.com`; this package serves the exact name `ledgeros.forteresources.com`. Other application subdomains are separate deployments with their own routing and configuration.

This manual is for the person administering Ubuntu, Docker, networking, certificates, and recovery. The reference platform is Ubuntu Server 24.04 LTS with rootful Docker Engine, the Compose plugin, and Docker's iptables firewall backend. Commands run on the Ubuntu host unless a container is specified. This runbook uses the repository deployment package; setup installs its configuration and scripts, and the target server still requires acceptance. The repository's default Dockerfile and Compose file remain development configurations.

Application accounting limitations remain those in the [product specification](PRD.md). Bookkeeping operations are described in the [user manual](user-manual.md). Deployment does not correct application authorization, accounting, reporting, or retry defects.

## Contents

1. [Deployment decisions and responsibilities](#deployment-decisions-and-responsibilities)
2. [Prepare Ubuntu Server](#prepare-ubuntu-server)
3. [Prepare the deployment files](#prepare-the-deployment-files)
4. [Configure internal DNS and network access](#configure-internal-dns-and-network-access)
5. [Obtain and maintain a trusted certificate](#obtain-and-maintain-a-trusted-certificate)
6. [Build and initialize](#build-and-initialize)
7. [Validate before releasing access](#validate-before-releasing-access)
8. [Operate and monitor](#operate-and-monitor)
9. [Back up and restore](#back-up-and-restore)
10. [Upgrade and roll back](#upgrade-and-roll-back)
11. [Troubleshoot](#troubleshoot)
12. [Record the deployment handoff](#record-the-deployment-handoff)

## Deployment decisions and responsibilities

Follow this sequence: record site inputs; prepare Ubuntu and DNS; obtain the certificate; create the configuration; validate and start on loopback; enable controlled LAN access; demonstrate backup, restore and restart; then hand over the service. Stop at a failed check and resolve it before continuing.

| Term | Meaning in this installation |
|---|---|
| Docker Engine | Runs the application containers directly on the Ubuntu host |
| Nginx | Web server and reverse proxy; accepts HTTPS and serves static assets |
| Gunicorn | Application server; runs LedgerOS's Django code behind Nginx |
| PostgreSQL | Database holding accounting and application records |
| Compose project | Names a set of containers, networks and volumes; production uses `ledgeros-server` |
| RPO | Maximum acceptable loss of recent transactions, measured in time |
| RTO | Maximum acceptable time to restore service |

| Item | Required decision or value |
|---|---|
| Client URL | `https://ledgeros.forteresources.com`; application entry `/admin/` |
| Hosting | One maintained Ubuntu Server host running Docker Engine and Linux containers |
| Books | One accounting deployment and one agreed currency |
| Network | Approved internal client subnets; no public application exposure |
| Server address | Stable private IPv4 address on the approved internal network |
| Certificates | Publicly trusted certificate using DNS validation, or organizational CA trusted by every client |
| Recovery | Named primary and backup operator, approved backup frequency, retention, recovery point and recovery time targets |
| Startup | Docker and deployment systemd services enabled at boot; tested disk-unlock and recovery procedure |
| Integration | Named clients, scoped credentials, internal HTTPS URL, controlled retry behavior |

Before execution, record the named sudo administrators, deployment root, Ubuntu release/architecture, private IP, approved client/management subnets, firewall backend, internal resolver, DNS provider, certificate authority and renewal method, image digests, release ID, approved Gunicorn version, backup destination and encryption tool, RPO/RTO, and primary/backup operator. Values are site inputs, not facts inferred by this manual. Domain ownership, DNS changes, firewall changes and certificate issuance must be handled by their authorized administrators.

Assume the organization controls `forteresources.com` and can arrange internal DNS and certificate issuance for `ledgeros.forteresources.com`. Confirm that with the domain owner before making changes. Preserve the parent domain's existing public website, DNS records, email services and other application subdomains when designing internal DNS. No change to public web hosting is required for this internal installation.

```mermaid
flowchart LR
    C[Approved internal clients] -->|HTTPS 443 ledgeros.forteresources.com| N[Nginx container]
    N -->|HTTP on private container network| W[Gunicorn and Django]
    W -->|Private database network| D[PostgreSQL 16]
    D --> V[Persistent database volume]
```

The HTTP hop inside Docker is deliberate; client access remains HTTPS. The application and database have no published host ports. Restrict other local applications and users: Docker administration and access to its data root provide privileged access to the books.

## Prepare Ubuntu Server

1. Install Ubuntu Server 24.04 LTS on a supported amd64 or arm64 server, with reliable power, monitored storage and a console recovery path. For a VM, include hypervisor restart and storage availability in the plan. Confirm the selected release/architecture against [Docker's Ubuntu installation instructions](https://docs.docker.com/engine/install/ubuntu/).
2. Create named administrative accounts with sudo and SSH keys. Test a second session and console recovery before restricting SSH or enabling a default-deny host firewall. Permit SSH only from approved management networks. Keep application user accounts separate from host administrators. Review [Ubuntu's security guidance](https://ubuntu.com/server/docs/how-to/security/).
3. Assign a stable private IPv4 address, internal DNS resolvers and synchronized time. Check `ip -br address`, `ip route`, `timedatectl status`, `uname -m` and `/etc/os-release`. Record actual interfaces; examples use `192.168.50.20` and client subnet `192.168.50.0/24` and must be adapted.
4. Install Docker Engine from Docker's signed apt repository using the official procedure, including `docker-ce`, `docker-ce-cli`, `containerd.io`, `docker-buildx-plugin` and `docker-compose-plugin`. Do not install Docker Desktop or mix Ubuntu's `docker.io` package with the Docker CE instructions. Install host tools required here: `python3`, `git`, `curl`, `ca-certificates`, `openssl`, `dnsutils`, `iptables`, `util-linux` and GNU core utilities.
5. Enable boot startup with `sudo systemctl enable --now docker.service containerd.service`. Verify `sudo docker version`, `sudo docker compose version` and `sudo systemctl is-active docker`. Record versions and rootful daemon context. Docker-group membership is effectively root access; this runbook uses a controlled sudo/root shell rather than granting broad group membership. See [Docker Linux post-installation guidance](https://docs.docker.com/engine/install/linux-postinstall/).
6. Allocate and measure capacity. A small installation might start with 4 CPUs and 8 GB RAM, with sufficient disk for data, images, growth and backup staging. These are planning values, not a tested workload guarantee. Measure report times, memory and concurrent use before acceptance. Disable host sleep/suspend under the organization's server policy.

Use `sudo -i` for the root-owned deployment operations below. Keep that session limited to administration. System services start without a desktop login. Encrypted root/data disks may still require console or managed remote unlock at boot; document and rehearse that dependency rather than disabling encryption. Record the restart behavior after power loss and prove it meets RTO.

Monitor the filesystems holding `/srv/ledgeros`, Docker's actual data root from `docker info --format '{{.DockerRootDir}}'`, and backup staging. Named volumes are local persistent data, not backups. Preserve the Docker data root and accounting volumes during troubleshooting. Do not disable AppArmor globally to solve a bind-mount error.

## Prepare the deployment files

The repository now includes [deploy/ubuntu](../deploy/ubuntu/README.md). Setup creates the layout and installs the files; do not assemble them from documentation snippets.

```text
/srv/ledgeros/
    release/       Git checkout including deploy/ubuntu/
    ops/           Installed configuration, scripts, TLS and systemd templates
    backups/       Protected local staging before encrypted off-host transfer
```

As root, create the parent and clone the approved checkout. Substitute the actual Git URL and approved revision for the placeholders below; do not run them literally.

```bash
install -d -o root -g root -m 0750 /srv/ledgeros
git clone YOUR_REPOSITORY_URL /srv/ledgeros/release
git -C /srv/ledgeros/release checkout YOUR_APPROVED_REVISION
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py \
  --lan-ip 192.168.50.20 --client-cidr 192.168.50.0/24
```

Replace the example site IP/CIDR. Expected result: installed-file messages and Setup complete. Setup generates independent random Django, database and reserved integration secrets in mode-600 runtime.env, creates private directories, and installs the Dockerfile/ignore file, Compose/proxy/settings, empty integration registry, wrapper, validation/backup/firewall/recovery scripts and unit templates. It does not install Docker, obtain certificates, run migrations, change firewall rules or start services.

Rerunning setup preserves existing configuration, secrets, certificates and backups, rejects conflicting site inputs and unsafe symlink destinations, and only creates missing files. Do not delete runtime.env to repair an error: new environment credentials would not rotate an initialized database role. During upgrades, compare repository templates with installed files and apply reviewed changes explicitly; rerunning setup does not silently update customized configuration.

`--root` supports another absolute path without spaces/metacharacters when the checkout is at ROOT/release; rendered paths and units follow it. Use the standard path here unless needed. Setup requires root on Linux. Site ownership, DNS, trusted certificate, network ACL and off-host encrypted backup destination remain administrator inputs.

### Configuration and command convention

Use a root-only editor for ops/runtime.env, which is unquoted key/value data, never sourced shell code. The [example](../deploy/ubuntu/runtime.env.example) documents keys without real secrets. Generated secrets contain at least 64 hexadecimal characters. The installer keeps private directories mode 700, environment/private key mode 600, and mounted settings/registry/recovery code mode 644 for UID 10001. Preserve root ownership; do not broaden the entire directory when troubleshooting a mount.

Initial defaults are Python 3.12 slim, PostgreSQL 16, Nginx stable Alpine and the package's exact Gunicorn version. Review and record tested image digests before production acceptance. Application dependencies remain ranged; retain the actual image and pip inventory instead of assuming rebuilds reproduce releases. Choose a new immutable LEDGEROS_APP_IMAGE tag for upgrades. Do not assume an Apple-silicon image runs natively on an amd64 server. CLI image/version options apply only to first installation; existing runtime values are preserved.

```bash
dc() { /srv/ledgeros/ops/compose.sh "$@"; }
```

The wrapper selects the installed file/project ledgeros-server and clears conflicting caller exports for runtime.env keys. Restore isolation requires explicit --project. Do not merge with development Compose, change production project names, use make reset, or remove production volumes. Environment files are visible to Docker administrators; they are not a secret vault.

### Runtime controls

Nginx handles TLS/static files and replaces Host/scheme headers; Gunicorn runs Django as UID 10001. Settings enforce DEBUG false, exact host/origin, secure cookies and HTTPS redirect. Short HSTS applies to this exact host; subdomain/preload policy needs domain-owner approval. The database network is private and only edge publishes a host port. The positive COPY list and Dockerfile-specific ignore file exclude runtime credentials and backups from the build context/layers.

The initial Nginx request-body limit is 2 MB and Gunicorn worker timeout is 60 seconds. Review measured integration/report workloads before changing either. A timeout requires investigation of the original accounting outcome, not a new operation key or automatic proxy retry.

The minimal PostgreSQL initialization user is a database superuser used for app connections/migrations. Record that privilege in security review; separated runtime/migration roles require explicit provisioning/testing. Updating the environment password does not rotate an initialized role. The repository's UTC date semantics remain unchanged.

The registry starts with no configured integrations. Provision distinct clients with minimum scopes/events per the [PRD](PRD.md#integration), reference independent secrets from runtime.env, omit api_key_env, and recreate web after environment changes. The generated reserved integration secret does not enable a client by itself. Do not enable proxy retries of accounting writes to mask uncertain outcomes.

## Configure internal DNS and network access

### Resolve the required name internally

1. Reserve the server's private address. In examples, `192.168.50.20` is illustrative; replace it everywhere with the assigned address.
2. Configure the internal resolver to answer the exact name `ledgeros.forteresources.com` with that address. Have the DNS administrator choose a split-DNS/host-override implementation that preserves other required domain records. An authoritative internal zone containing only one A record can unintentionally hide public MX, TXT, and subdomain records.
3. Ensure approved clients use that resolver. Check browser secure-DNS settings, VPN DNS policies and resolver caches if browser results differ from Terminal.
4. Define IPv6 deliberately. This reference publishes IPv4 only. Do not return a conflicting internal/public AAAA answer that sends clients elsewhere; preserve unrelated DNS records as required.
5. Keep the public application address/routing unchanged unless the domain owner separately authorizes a change. Do not point public DNS at the server as a method of granting access.

From a second approved client, run:

```bash
dig +short A ledgeros.forteresources.com
dig +short AAAA ledgeros.forteresources.com
```

Verify the A answer is the assigned private address and the AAAA behavior agrees with the design. A temporary hosts-file entry can diagnose DNS, but it is not the managed DNS solution for the user population. The bare domain `forteresources.com` and other application subdomains are not LedgerOS aliases.

### Enforce the internal network boundary

| Destination | Allowed access |
|---|---|
| Server TCP 443 | Approved internal clients and integration hosts only |
| Server TCP 80 | Closed in this HTTPS-only reference; users enter the HTTPS URL explicitly |
| Server TCP 8000 and 5432 | No client access and no published container ports |
| Server administration | SSH from approved management hosts and operators only |
| Certificate/DNS services | Outbound access needed by the chosen renewal process |

Keep router port forwarding, UPnP mappings, public tunnels and remote-access publishing disabled for this application. Use managed network ACLs and server firewall policy to deny guest, untrusted, public and unintended VPN paths. Record the actual subnet rules and the network administrator responsible for them.

Docker-published bridge ports can bypass UFW's normal host-input rules. A UFW rule alone is not proof that a container port is restricted. This reference requires an upstream internal-network ACL that permits the approved subnet(s) and denies untrusted paths, supplemented by the Docker forwarding rule below. Keep that upstream protection active during boot and Docker restart. See [Docker packet filtering](https://docs.docker.com/engine/network/packet-filtering-firewalls/).

Start with `HTTPS_BIND_IP=127.0.0.1`; only the server can reach it. Later set the assigned private address, for example `192.168.50.20`, rather than `0.0.0.0`. Binding to a private interface reduces exposure but does not replace source restrictions. Test from an approved client, a denied guest/VPN segment and outside the organization. Retain loopback-only mode until restrictions are ready.

The installed `ops/firewall.sh` reads `LEDGEROS_LAN_IP` and one `LEDGEROS_CLIENT_CIDR` from runtime.env as data. It inserts an idempotent DOCKER-USER DROP rule for other sources, matching conntrack original destination/private IP, original direction and port 443. It does not flush unrelated rules. For multiple approved CIDRs, native Docker nftables, direct routing or host networking, obtain a reviewed equivalent policy before enabling access. Ubuntu's iptables-nft frontend differs from Docker's native nftables backend. See [Docker with iptables](https://docs.docker.com/engine/network/firewall-iptables/).

Install the packaged firewall boot service before LAN enablement. After Docker and host restarts, confirm the rule and actual denial behavior. Do not disable Docker firewall management to make access work. The mandatory upstream ACL remains protective while Docker recreates chains.

## Obtain and maintain a trusted certificate

The certificate must include the exact DNS name **`ledgeros.forteresources.com`** in its Subject Alternative Name and have a matching private key and valid chain. Browsers must trust its issuing CA. Access by raw IP will not satisfy this hostname requirement.

Choose one of these paths:

- **Public CA with DNS validation:** Use the domain owner's approved ACME client/provider plugin to automate DNS-01 validation. It proves domain control through public DNS TXT records and can issue for a web server that is not publicly reachable. Do not open inbound public 80/443 just for issuance. Coordinate split DNS with challenge lookup and use narrowly scoped DNS credentials. See [Let's Encrypt challenge types](https://letsencrypt.org/docs/challenge-types/).
- **Organizational CA:** Request a server certificate for the exact name, then distribute the organization's root/intermediate trust through managed client trust stores. Verify browser and integration-runtime trust separately. An untrusted self-signed leaf is not an accepted user access method.

Store the certificate chain as `ops/tls/fullchain.pem` and the unencrypted server key as `ops/tls/privkey.pem` in the directory layout below. Restrict the host directory to the deployment operator; the Nginx container mounts it read-only. Do not commit either key, DNS credentials, or ACME account credentials. Follow the CA's tooling for issuance; DNS-provider-specific commands cannot be supplied until that provider is identified.

Assign a renewal owner and an automated schedule, check expiry at least daily, and alert with enough lead time to act. Test the CA client's renewal rehearsal. After renewal, install the complete matching files into the mounted directory, test configuration, and reload Nginx:

```bash
dc exec -T edge nginx -t
dc exec -T edge nginx -s reload
```

The `dc` helper is defined below. Updating files alone does not make running workers serve the new certificate. Recheck expiry and chain from a client afterward. Mount the certificate directory rather than individual leaf files so replacement files are visible. Keep renewal writing to that directory; symlinks into unmounted ACME directories will not resolve inside the container. [Nginx HTTPS documentation](https://nginx.org/en/docs/http/configuring_https_servers.html) explains the certificate and key configuration.

## Build and initialize

Perform the first deployment with no real accounting data and no client access until the acceptance checks pass. Run setup first, install the certificate/key, and review the generated site configuration before these commands.

### Run preflight

After installing certificate/key files in ops/tls, run:

```bash
python3 /srv/ledgeros/ops/preflight.py
```

Require successful exit and Preflight passed. It checks root-owned permissions/configuration, exact SAN, matching key/certificate, a seven-day expiry margin, Linux Docker daemon and Compose syntax. It does not establish client CA trust, firewall denial, schema currency or accounting integrity. --config-only explicitly skips TLS/Docker checks and cannot substitute for full preflight before release. Review image pinning notices and retain tested digests.

### Initialize on loopback

Keep `HTTPS_BIND_IP=127.0.0.1` during this phase. Run each command in order and require exit status zero before the next command. A successful build alone is not readiness.

```bash
dc config --quiet
dc build web
dc up -d db
dc run --rm web python manage.py check
dc run --rm web python manage.py check --deploy
dc run --rm web python manage.py makemigrations --check --dry-run
dc run --rm web python manage.py migrate --plan
dc run --rm web python manage.py migrate
dc run --rm web python manage.py showmigrations
dc run --rm web python manage.py collectstatic --noinput
dc run --rm web python manage.py createsuperuser
dc up -d web
dc run --rm --no-deps edge nginx -t
dc up -d edge
dc ps
```

`dc ps` must show healthy db and web and a running edge. Inspect logs for startup failures. Confirm effective settings without printing secret values:

```bash
dc run --rm web python manage.py shell -c 'from django.conf import settings as s; assert not s.DEBUG; assert s.ALLOWED_HOSTS == ["ledgeros.forteresources.com"]; assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE; assert s.SECURE_SSL_REDIRECT; assert s.STATIC_ROOT == "/staticfiles"; print("Deployment settings verified")'
curl --fail --show-error --resolve ledgeros.forteresources.com:443:127.0.0.1 https://ledgeros.forteresources.com/api/v1/health/
```

Expected result: the settings verification message and a health response with status `ok`, using normal CA validation. Supply the approved CA bundle where organizational trust is not installed in the command-line client. The Nginx configuration test checks certificate/key compatibility; browser and integration trust remain separate acceptance checks.

Review all errors/warnings before continuing. `check --deploy` may flag intentionally disabled HSTS subdomain/preload options; document that policy rather than enabling domain-wide settings automatically. Migrations must be applied; a healthy DB does not prove that they are. Check that Admin CSS loads from `/static/` before handoff. Static files are generated into a volume and served by Nginx because Gunicorn does not provide Django's development static serving.

Create individual staff accounts with the required Admin model permissions. Reserve superuser use for administration. Current core API authorization is broader than Admin permission checks; limit application accounts to authorized accounting operators and review the PRD's access defect before granting nonstaff access. Do not treat internal networking as a substitute for user authentication.

Have the accountant approve chart, periods, currency and cutover plan before real postings. A technical deployment test must not create disposable journals in the live accounting database. Run application tests against an isolated staging database using the repository's development/test environment and `scripts/check.sh`, never against the production database by improvising test settings.

## Validate before releasing access

### Enable approved internal clients

1. Install and start the firewall unit under operations, record upstream ACLs and approved/denied segments, and confirm no public forwarding or tunnel exists. Verify `iptables -w -S DOCKER-USER` includes the reviewed restriction.
2. Change `HTTPS_BIND_IP` from `127.0.0.1` to the assigned private IPv4, for example `192.168.50.20`, in `runtime.env`. It must equal `LEDGEROS_LAN_IP` and be present on the server. The installed wrapper clears conflicting caller exports.
3. Run `dc config --quiet`, then `dc up -d --force-recreate edge` to apply the port mapping. A simple container restart does not update published-port configuration.
4. Perform both approved-client and denied-segment tests immediately. If an unintended path reaches 443, set `HTTPS_BIND_IP=127.0.0.1` and recreate edge again while investigating.

The configured mapping can be inspected with `dc port edge 443`. It must report the assigned private address, not `0.0.0.0` or `[::]`. Actual client eligibility is established by network/firewall tests, not by that listing. Record denial results again after a Docker restart and a full server reboot.

Run the following from a second approved internal client with normal DNS and normal certificate verification:

```bash
curl --fail --show-error https://ledgeros.forteresources.com/api/v1/health/
curl --head https://ledgeros.forteresources.com/admin/login/
curl --head https://ledgeros.forteresources.com/static/admin/css/base.css
```

Expect health `{"status":"ok"}`, a valid login response, and HTTP 200 for static CSS. An organizational CA may require installing its root in the CLI trust store or supplying the approved CA bundle with `--cacert`; do not accept `curl -k` as evidence. Where DNS diagnosis is needed, use `curl --resolve ledgeros.forteresources.com:443:192.168.50.20 https://ledgeros.forteresources.com/api/v1/health/` with the actual IP; this preserves hostname and certificate checks while bypassing DNS.

| Acceptance check | Required evidence |
|---|---|
| Internal DNS | Exact hostname resolves to intended private IPv4 from every supported client network |
| HTTPS trust | Browser and integration runtime validate exact name, chain and expiry without exceptions |
| HTTP policy | Port 80 is closed; no plaintext login or application access |
| Port isolation | A remote client cannot reach 8000 or 5432; no IPv6 bypass |
| Network boundary | Approved segment reaches 443; guest, denied VPN paths and public internet cannot |
| Proxy behavior | No redirect loop; client-provided forwarded scheme cannot create HTTP service access |
| Browser workflow | Login, CSRF-protected save in staging, logout, secure session cookies, readable Admin assets |
| Application settings | Active module is `server_settings`, DEBUG false, exact allowed host, secure cookies |
| Persistence | Staging records survive container recreation and Docker daemon restart |
| Reboot | Server returns to healthy service through systemd without interactive login, subject to the documented disk-unlock procedure |
| Recovery | A recent dump restores into an isolated database and reconciles to recorded control totals |
| Integration | In staging, authenticated submission and unchanged same-key/fresh-nonce retry produce one intended result |

Use safe port checks from the network team's approved tooling. Inspect host listeners with `ss -lntp` and Compose mappings; confirm that no unrelated development container exposes the database or port 8000. Resolve acceptance failures before entering real books. The public health endpoint tests database connectivity only; it is not a migration, authorization, backup, or accounting integrity test.

## Operate and monitor

Use the helper to inspect state and recent logs:

```bash
dc ps
dc logs --tail 100 edge web db
dc exec -T db pg_isready -U ledgeros -d ledgeros
```

Replace the readiness command's database/user if configured differently. Check daily: HTTPS health from another internal device, certificate expiry/renewal status, failed backups, available storage, unexpected container exits, and authentication/application errors. Monitor from another host so an unreachable or powered-off server is detected. A healthcheck alone does not restart an unhealthy process.

| Check | Suggested initial schedule | Operator action on failure |
|---|---|---|
| Remote internal HTTPS health | Every five minutes during required availability | Check server, Docker and stack state; notify primary then backup operator |
| Backup completion and off-device receipt | After every scheduled backup | Treat a missing/failed run as a missed recovery point; fix and rerun |
| Certificate expiry and renewal job | Daily; alert with at least 14 days remaining | Investigate the renewal process and deploy a renewed certificate |
| Server and Docker data-root free disk space | Daily; site-specific alert threshold | Free approved disposable storage or increase capacity; preserve accounting volumes |
| Isolated restore rehearsal | Before first use, after recovery changes, then at least quarterly | Record failure, repair the procedure and repeat before relying on it |

These intervals are starting policies to approve against RPO/RTO. Use the systemd timer below for local dumps and the organization's monitored tooling for encryption/off-host transfer and independent alerts. Detect missed runs as well as failed exits. Record job identifiers, schedule/time zone and escalation contact in the handoff.

Review Ubuntu security updates, kernel reboots, Docker upgrades and container releases in maintenance windows. Define a deliberate reboot policy rather than enabling uncoordinated automatic restarts of the accounting service. Verify independent health, firewall denial and backup scheduling after maintenance. Do not automatically pull/deploy new application image tags during daily operation.

For planned shutdown, pause integrations/users and the backup timer, wait for in-flight operations, take a verified backup, then stop the deployment through systemd. After startup, verify health, login and network denial and re-enable the timer. Never unplug power as the normal shutdown method. During migration or a recovery write freeze, stop the backup timer too so its persistent catch-up run cannot race the checkpoint.

### Install boot services

Setup already installs the unit templates under ops/systemd. Copy them to the host using setup, after loopback initialization succeeds:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --install-systemd
systemd-analyze verify /etc/systemd/system/ledgeros*.service /etc/systemd/system/ledgeros*.timer
systemctl daemon-reload
systemctl enable --now ledgeros-firewall.service ledgeros.service
systemctl status ledgeros-firewall.service ledgeros.service --no-pager
journalctl -u ledgeros.service -u ledgeros-firewall.service -n 100 --no-pager
```

Setup copies units but never reloads/enables/starts them, and preserves existing units. The app service starts existing images without build, pull or migration, waits for readiness and requires Docker/firewall. Configure wait-online and separately mounted data dependencies for the actual server. Docker policies restart exited containers; active (exited) oneshot status is not continuous app health. The upstream ACL covers Docker chain-recreation intervals. Use systemctl stop/start ledgeros.service for planned stop/resume; restart it if manual Compose stops left the unit active.

### Schedule local backups

Test the packaged backup before enabling its nightly UTC timer:

```bash
systemctl start ledgeros-backup.service
systemctl status ledgeros-backup.service --no-pager
journalctl -u ledgeros-backup.service -n 50 --no-pager
systemctl enable --now ledgeros-backup.timer
systemctl list-timers ledgeros-backup.timer --all
```

A successful backup oneshot returns to inactive with exit zero. It uses a lock, private umask and initial 30-minute timeout. The timer runs around 02:00 UTC with up to five minutes of randomized delay, catching up missed calendar runs on startup. Approve timeout/frequency against RPO and data volume. Persistent timers cannot run while powered off. Monitor failures and missing off-host receipts independently. Local success does not prove encryption/transfer; configure that separate stage with approved tools. Pause the timer and wait for an active job before checkpoints/maintenance. See [systemd timers](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html).

## Back up and restore

### Backup scope and schedule

Back up the PostgreSQL database, protected deployment configuration, secret recovery material, certificates/renewal configuration, source revision, exact application image and dependency inventory. Include application request/idempotency records with the books; restoring only journals destroys evidence needed to prevent duplicate submissions. Static files can be regenerated from the matching release.

Agree backup frequency with the owner of the books. A nightly backup can lose up to approximately a day's work; if that is unacceptable, increase frequency or implement a separately designed database recovery strategy. Retain encrypted off-host copies with tested decryption access. A backup on the same server, a Docker volume, or an untested VM snapshot is insufficient recovery evidence.

### Create a logical database backup

Run the installed script:

```bash
/srv/ledgeros/ops/backup.sh
```

Require exit zero, a completed .dump file, checksum and completion message. The script stops on error, validates the archive and computes its digest before assigning a completed dump extension. Failed staging files are not completed backups. Archive readability is not restorability. Select the exact completed file with `export LEDGEROS_BACKUP_FILE=/absolute/path/to/selected.dump`; do not pick merely by newest filename.

Record timestamp, release/image, migration state, digest, exit and restore evidence. Encrypt/transfer dump, checksum and recovery configuration off-host; confirm transfer/decryption and retention. The script does not implement encryption or transfer. The checksum file contains the original path; compare its digest value after moving a file. Preserve nonzero exits and missed-run alerts in monitoring. Protect staging files like completed dumps. A pre-upgrade checkpoint requires a write freeze even though ordinary pg_dump snapshots are database-consistent online. See [PostgreSQL dump guidance](https://www.postgresql.org/docs/16/backup-dump.html).

### Capture a recovery checkpoint

Setup installs the read-only recovery_snapshot.py (mode 644 for UID 10001). It fingerprints every Accounting table, including request/audit records, and all account balances including inactive accounts under a repeatable-read read-only transaction. Output is confidential accounting evidence, not payloads/secrets or proof of source accounting correctness.

For the initial restore rehearsal or a pre-upgrade checkpoint, pause integrations and user access, stop edge and web, and ensure no other jobs write to the database. Leave db running. Run:

```bash
dc stop edge web
dc run --rm -T -v "$LEDGEROS_ROOT/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro" web python /tmp/recovery_snapshot.py > "$LEDGEROS_ROOT/backups/checkpoint-before.json"
bash "$LEDGEROS_ROOT/ops/backup.sh"
dc run --rm -T -v "$LEDGEROS_ROOT/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro" web python /tmp/recovery_snapshot.py > "$LEDGEROS_ROOT/backups/checkpoint-after.json"
diff -u "$LEDGEROS_ROOT/backups/checkpoint-before.json" "$LEDGEROS_ROOT/backups/checkpoint-after.json"
```

Require successful script exits and no diff output with diff exit status zero. If snapshots differ, a writer was active or another condition changed; resolve it and take a new matched checkpoint. Preserve snapshots beside the selected dump under a unique checkpoint directory rather than overwriting evidence from previous runs. Resume service with `dc up -d` only when the planned checkpoint/maintenance procedure permits it. Ordinary online backups need not freeze writers, but a snapshot taken at another time cannot prove they contain exactly the same database state.

### Restore drill into an isolated project

Use matching release files/images and PostgreSQL 16. Define a helper with a different project name; it creates separate named volumes and networks:

```bash
dr() { /srv/ledgeros/ops/compose.sh --project ledgeros-restore "$@"; }
dr up -d db
dr ps
```

Proceed only when this restore database is healthy and freshly initialized with no prior application schema. If `ledgeros-restore` already has a volume, stop and have the operator select a new unused drill project; do not delete volumes by guessing their identity. Do not start edge or integrations in the drill: its normal published port would conflict with live service.

```bash
dr exec -T db sh -c 'exec pg_restore --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$LEDGEROS_BACKUP_FILE"
dr run --rm web python manage.py check
dr run --rm web python manage.py showmigrations
dr run --rm -T -v "$LEDGEROS_ROOT/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro" web python /tmp/recovery_snapshot.py > "$LEDGEROS_ROOT/backups/restore-snapshot.json"
diff -u "$LEDGEROS_ROOT/backups/checkpoint-before.json" "$LEDGEROS_ROOT/backups/restore-snapshot.json"
```

For a frozen checkpoint, require identical fingerprints and balances with diff exit status zero, matching migration state, and no restore errors. Use the snapshots belonging to the selected dump, not an unrelated date. The restore uses `--no-owner --no-privileges`, so database role/grant recovery is provided by the fresh deployment's provisioning rather than by restoring the dump's ownership. If separate runtime/migration roles were introduced, reproduce and verify those grants before application access. See [pg_restore options](https://www.postgresql.org/docs/16/app-pgrestore.html).

Before claiming success, have the accountant/operator also compare recent source references, period states and control balances with the checkpoint workpapers. Fingerprints do not verify authentication behavior, sequence next-values, or accounting correctness. Test a new transaction and identity allocation only in an isolated acceptance environment, and verify staff login separately; never post trial corrections into the live books. A routine online backup without a matching frozen snapshot requires a separately recorded reconciliation to its snapshot time. Stop the drill with `dr stop` and retain exit statuses, snapshot comparison and acceptance evidence. Treat the restored database as confidential live data.

### Recover the actual service

1. Declare an incident, stop external submissions and user writes, and preserve the failing database/volumes and logs for investigation.
2. Select a verified backup and matching application image/configuration. Identify the exact restore timestamp and potential lost transactions.
3. Restore into a fresh recovery environment using the isolated procedure, then verify accounting totals, application state and credentials. If replacing the server, transfer certificate/secret recovery material securely and reserve the intended internal address. Reinstall and validate boot, firewall and timer units.
4. Authorize the cutover only after verification. Change DNS/address routing if needed, start the recovered edge, and validate normal HTTPS access.
5. Reconcile source systems' submissions after the restore checkpoint. Restoring old request records can lose knowledge of later successful operations; do not blindly replay everything. Accounting operators must decide which operations are missing and retain original identities where appropriate.
6. Reopen client access and document recovery duration, data loss, reconciliation and follow-up actions.

Do not restore over the only live database copy, reinitialize Docker's data root, or remove a volume as an exploratory recovery step. If moving existing books from the previous macOS deployment, use the same verified PostgreSQL 16 logical backup/restore and reconciliation process; do not perform a second opening-balance load or copy Docker Desktop's VM files onto Ubuntu.

## Upgrade and roll back

### Update an existing installation's hostname

Setup preserves installed configuration. Pulling this revision and rerunning setup will not change an installation that previously used `forteresources.com`.

1. Arrange internal DNS and a trusted certificate with the exact SAN `ledgeros.forteresources.com`, including its renewal configuration. Retain the existing protected configuration/recovery set and schedule a maintenance window; pause integrations, user access and the backup timer, then run `dc stop edge web`. Keep the database running.
2. Review the four matching templates under `release/deploy/ubuntu/templates/` against installed `ops/nginx.conf`, `ops/server_settings.py`, `ops/compose.server.yml` and `ops/preflight.py`. Change hostname references in those installed files to `ledgeros.forteresources.com`, including Nginx's server/Host checks, Django's allowed host and CSRF origin, the web healthcheck Host, and preflight's required certificate SAN. Preserve site edits and rendered paths. Install the new certificate/key in `ops/tls` with the documented permissions. Keep runtime.env, secrets and database volumes intact.
3. Validate and recreate the services using the existing `dc` helper:

   ```bash
   python3 /srv/ledgeros/ops/preflight.py
   dc run --rm web python manage.py check
   dc up -d --no-build --pull never --force-recreate --wait web
   dc run --rm --no-deps edge nginx -t
   dc up -d --no-build --pull never --force-recreate edge
   dc ps
   ```

4. Require healthy db/web and a running edge. Repeat the effective-settings, trusted HTTPS, Admin/static and allowed/denied-network checks above using the new name. Update integration base URLs, bookmarks and monitoring endpoints to `https://ledgeros.forteresources.com`; expect users to log in again. The old name is no longer served as an application alias. Resume integrations and the backup timer after validation, and capture the updated configuration in the protected recovery set.

This hostname change needs no database migration or application image rebuild. Container recreation applies the changed healthcheck and reloads Django/Nginx configuration.

### Upgrade application releases

1. Test the new source revision, dependencies, images, migrations, HTTPS/static behavior and relevant integrations in isolation. Review application defects and run the repository's container test suite.
2. Retain the old application image and config. Build/tag the new immutable application image and record `pip freeze` from it, for example `dc run --rm --no-deps web pip freeze`. Do not publish its environment values.
3. Schedule downtime, pause all writers and the backup timer, let active backup/request operations finish, and take a verified backup/checkpoint. Stop edge and web before applying migrations; keep db running.
4. Fetch/check out the approved release and choose a new image tag. Review/apply changed templates explicitly; setup preserves existing installed files. Review `dc run --rm web python manage.py migrate --plan`, apply reviewed migrations, run checks and collectstatic, then start web and edge.
5. Restart edge after recreating web so Nginx resolves the current container address. Validate HTTPS, Admin assets, settings, migration state, existing books and monitoring before allowing writes. Reapply the deployment service state and resume the backup timer when maintenance is complete.
6. Retain upgrade logs, actual release identifiers and recovery checkpoint.

Retain the old and new application image archives or an access-controlled registry copy, not just tags in the server's image cache. For a selected concrete release tag, use `docker image save --output /protected/path/release-image.tar ledgeros-server:APPROVED_RELEASE_ID` and record its checksum; restore with `docker image load --input /protected/path/release-image.tar`. Replace both placeholders before execution and encrypt/store archives with the recovery set. A saved image does not include named-volume data or runtime configuration. See [Docker image save](https://docs.docker.com/reference/cli/docker/image/save/).

Code-only rollback is acceptable only when the old version remains compatible with the current schema and data. If a schema/data migration is incompatible, restore the verified pre-upgrade database into a fresh environment with the matching old image/configuration and reconcile subsequent operations. Do not run reverse migrations on the live books without a reviewed recovery plan. Do not downgrade the PostgreSQL data directory by selecting an older image; major PostgreSQL upgrades require a separate migration and restore rehearsal.

## Troubleshoot

| Symptom | Investigation and resolution |
|---|---|
| Browser opens the public website or another host | Compare internal A/AAAA responses, browser secure DNS, VPN resolver policy and caches. Confirm the server's private address. |
| Certificate warning | Verify exact SAN, full chain, client trust store, expiry, clock and the certificate actually served after reload. Do not bypass trust for acceptance. |
| Connection refused or timeout | Check server/network availability, `systemctl status docker ledgeros`, `dc ps`, private-IP binding, port 443 conflict and firewall rules. Compare approved versus denied clients. |
| Nginx 502 | Check web logs, Gunicorn process/settings and DB health. After web recreation restart edge to refresh upstream resolution. |
| Repeating HTTPS redirects | Confirm Nginx replaces `X-Forwarded-Proto` with `https`, production settings are active and there is no direct backend publication. |
| Admin CSRF rejection | Check exact origin, secure cookies, normal HTTPS URL, valid CSRF token and proxy scheme. Do not disable CSRF middleware. |
| Missing Admin CSS | Check successful collectstatic, shared volume contents/permissions and `/static/` alias. |
| Database authentication failure after password change | Existing PostgreSQL role retains its initialized password. Coordinate actual role password and application env change, then recreate web. |
| Empty books after a restart | Verify project name, Compose file, Docker context and attached volume before any initialization/import. Do not run a second opening-balance load. |
| Disk full or recurring crashes | Check server filesystems, Docker data root, rotated logs, backup staging and resource limits. Preserve accounting volumes; do not prune all Docker volumes. |
| LAN access fails after a reboot | Verify private IP is present, network wait-online configuration, firewall unit and upstream ACLs; inspect Docker and deployment journals. Do not remove filtering to restore access. |
| Timer ran but no off-host backup exists | Check local script exit, completed dump/checksum and transfer/encryption stage separately; alert on missing receipts. |
| HMAC rejection after deployment | Check HTTPS URL/path/trailing slash, clock skew, registry, scopes and secret injection. Logs must exclude signatures/secrets. |
| Submission timed out | Inspect original operation/result before retry. Keep unchanged operation key/payload with a fresh nonce. Never turn on proxy retries to conceal accounting uncertainty. |

## Record the deployment handoff

Record server architecture, Ubuntu/kernel/Docker versions and firewall backend; source revision, image digests and dependency inventory; exact Compose project, storage paths and root ownership; private IP, internal resolver and approved subnets; upstream ACL and host firewall evidence; systemd unit names and boot test; CA, SAN, expiry and renewal owner; secret recovery location; backup/timer schedule, off-host destination and last successful restore; recovery targets and disk-unlock dependencies; named administrators; and signed acceptance results.

Keep credentials in the approved secret store rather than this record. Mark unexecuted acceptance checks as pending. This draft supplies a reference configuration and runbook; production serving, certificate renewal, network denial across daemon/server restarts, timer operation and restore must be demonstrated on the actual Ubuntu host before this deployment is accepted.
