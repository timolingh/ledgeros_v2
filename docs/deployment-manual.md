# LedgerOS installation guide

**Ubuntu Server 24.04 LTS | Private HTTPS | Issue #53 revision | December 14, 2026**

This is the recommended procedure for a new LedgerOS installation on a Linux host using Docker Engine and host Caddy. It incorporates the hostname-aware installer on `prod_readiness` (Issue #52). The application is accessible only from approved LAN and VPN networks; public DNS is used for certificate validation, not public application access.

Existing installation? Use [Change or adopt a hostname](#change-or-adopt-a-hostname) or [Upgrade and rollback](deployment/upgrade.md). Do not run fresh database initialization over existing books.

**Status:** documentation revision for review, not an independently tested release. Source baseline: [current branch manual](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/docs/deployment-manual.md), blob `f7dc335a05d8e26a30f266486d5057376eb2d78e`. This guide assumes the hostname-aware installer and preflight from that branch. Select an approved commit containing those changes; do not deploy an unreviewed moving branch.

## Start here

Follow Steps 1–14 in order. The installation path is deliberately short; the linked task guides contain the necessary detailed instructions for administrator consoles, infrastructure, security and recovery. The checkpoints tell you when to return here. Use the [deployment record](deployment/production-acceptance.md) to record evidence and resume at the first incomplete step.

| Step | Action | Complete when |
|---|---|---|
| [1](#1-plan-the-installation) | Record site parameters and approvals | Worksheet complete |
| [2](#2-prepare-ubuntu-and-docker) | Prepare server | Docker 28+, Compose and network readiness |
| [3](#3-install-ledgeros-files) | Run hostname-aware setup | Generated configuration passes preflight |
| [4](#4-restrict-network-access) | Internal DNS and firewall | Restrictions approved and applied |
| [5](#5-delegate-public-dns-validation) | Google Cloud, public delegation, credential | Alias, zone and identity verified |
| [6](#6-prepare-caddy) | Caddy binary, environment and site | Complete candidate config validated |
| [7](#7-initialize-the-application) | Build, migrate, create Admin | Local backend healthy |
| [8](#install-boot-services) | Enable LedgerOS unit | Boot unit enabled |
| [9](#9-test-certificate-issuance) | Isolated staging certificate | Exact name issued; TXT cleaned |
| [10](#10-activate-trusted-https) | Activate production Caddy | Trusted HTTPS healthy |
| [11](#11-test-approved-clients) | LAN/VPN and browser | Normal DNS, TLS and Admin tested |
| [12](#12-test-security-and-restarts) | Denied paths, Docker and Ubuntu restart | Security and recovery demonstrated |
| [13](#13-prove-backup-and-recovery) | Off-host backup, restore and timer | Reconciled isolated restore |
| [14](#14-sign-off-before-live-books) | Production acceptance | Required evidence and owner approval |

### How to run commands

All shell blocks in this main guide run **on Ubuntu as root**, unless marked **Client**. Connect with your named administrator account and run `sudo -i`. Run commands one at a time and stop if an unexpected error occurs. A block beginning with `cat <<`, a shell function or a loop is one complete action; paste it intact. A command that normally returns no text is described as such. Use `echo $?` immediately after a command if an exit code is unclear. For Nano, use Ctrl+O, Enter, Ctrl+X to save and exit. Configuration examples are file contents, not shell commands.

Examples use `ledgeros.example.net` and `192.168.50.20`; replace them with approved values. The reserved example domain cannot be used for real issuance. Only the installed hostname is authoritative. The private IP, Google project ID, challenge target and monitored ACME email are independent settings. Never expose keys or passwords, print unfiltered Compose configuration, or run `source` on `runtime.env` or `cloud-dns.env`.

## 1. Plan the installation

**Where:** planning worksheet; application, DNS, network, Caddy and accounting owners.

Complete the [site worksheet and architecture review](deployment/prerequisites.md#phase-1-record-deployment-decisions-and-responsibilities). Identify a stable private address, approved LAN/VPN and SSH sources, domain control, cloud billing/identity owners, existing workloads, approved release, recovery destination, recovery time/data-loss objectives and accounting approver. Arrange console/disk-unlock access and two independent SSH sessions before firewall changes.

The system has three containers: `db` (PostgreSQL), `web` (Django/Gunicorn) and `gateway` (Nginx). Only the gateway publishes a host port: `127.0.0.1:18080`. Host Caddy serves trusted HTTPS on the assigned private IP, port 443. No public forwarding or direct database/application access is needed.

**Checkpoint 1:** Worksheet complete; cloud-generated fields may be pending. Next: Step 2.

## 2. Prepare Ubuntu and Docker

**Where:** Ubuntu root. **Before:** server and network plan approved.

```bash
ip -br address
ip route
resolvectl status
timedatectl status
uname -m
cat /etc/os-release
df -h
```

Expect the assigned private IPv4, correct route/resolver, synchronized time, Ubuntu 24.04 LTS, supported amd64/arm64 architecture and sufficient disk. Install required tools:

```bash
apt-get update
apt-get install python3 git curl ca-certificates openssl dnsutils \
  util-linux coreutils nano gnupg
```

Choose the relevant path in [Ubuntu and Docker preparation](deployment/prerequisites.md#phase-2-prepare-ubuntu-server-and-docker): fresh Docker installation, already-supported existing Docker, or approved upgrade. Do not stop unrelated containers or switch package sources without owner approval. Then run:

```bash
docker version --format '{{.Server.Version}}'
docker compose version
systemctl is-active docker.service
```

Expect Linux Engine **28.0.0 or newer**, Compose plugin and `active`. Earlier releases have a localhost port isolation issue. See [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/). Version alone does not prove network isolation.

**Checkpoint 2:** prerequisites, SSH/console and existing workload evidence recorded. Next: Step 3.

## 3. Install LedgerOS files

**Where:** Ubuntu root. **Before:** approved source revision and hostname. Fresh deployment only.

```bash
install -d -o root -g root -m 0750 /srv/ledgeros
git clone https://github.com/timolingh/ledgeros_v2.git /srv/ledgeros/release
```

If the repository is private, use approved Git authentication (not a token in the URL). If the checkout already exists, follow the upgrade guide. Select the approved commit containing Issue #52:

```bash
git -C /srv/ledgeros/release checkout APPROVED_COMMIT_OR_TAG
git -C /srv/ledgeros/release rev-parse HEAD
```

Record the commit. Define your real hostname and run setup:

```bash
APP_HOST=ledgeros.example.net
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --hostname "$APP_HOST"
cat /srv/ledgeros/ops/hostname
```

Expect `Setup complete. Application hostname: ...` and the intended lowercase DNS name. The installer generates secrets, installed scripts and Django, Compose, Nginx, production and staging Caddy configuration using that one hostname. It does not start services or configure the shared host proxy. **Do not edit the generated hostname in each file.** For an existing hostname or adoption, use the explicit change procedure. The installer preserves existing files on reruns; it does not automatically update them from new release templates.

Set up your [small operator shell helper](deployment/configuration-reference.md#shell-conventions) (non-secret variables and `dc`). This makes reconnecting consistent without re-entering the hostname; the helper reads `ops/hostname`. Keep the real project ID pending until Step 5.

```bash
. /root/ledgeros-site.sh
python3 /srv/ledgeros/ops/preflight.py
```

Expect `Preflight passed`. A digest-pinning notice is not an installation error; follow [review and pin images](deployment/configuration-reference.md#review-and-pin-images) before production. Any `Preflight stopped` or nonzero exit is a blocker. Read the [security and application limitations](deployment/configuration-reference.md#security-and-application-limitations), including the database superuser and API authorization limitations, before accepting live data.

**Checkpoint 3:** approved commit, generated hostname, preflight and owner-reviewed settings recorded. No accounting data or services yet. Next: Step 4.

## 4. Restrict network access

**Where:** network/DNS administrators; approved client and Ubuntu. **Before:** console access and network plan.

Use [internal DNS and firewall](deployment/prerequisites.md#phase-4-configure-internal-dns-and-network-access) to apply the approved rules. Ask the resolver owner to make the application hostname resolve to the server's private IPv4 on LAN and VPN. Restrict TCP 443 to approved client sources; preserve SSH from approved management devices. Block remote 80, 18080, 2019, 18443, 8000 and 5432 for LedgerOS. No public NAT or tunnels. Permit required outbound DNS and HTTPS for issuance.

**Client:** verify normal DNS on LAN and VPN (set actual hostname):

```bash
APP_HOST=ledgeros.example.net
dig +short A "$APP_HOST"
dig +short AAAA "$APP_HOST"
```

Expect the private IPv4 and no unintended IPv6 answer. If using a temporary Mac `/etc/hosts` entry, follow the linked procedure; actual LAN/VPN DNS remains pending until normal resolution works. Ask network owner to record applied controls before installing Caddy.

**Checkpoint 4:** approved rules applied, SSH still works, no public access. Real DNS verified or approved temporary local testing recorded. Next: Step 5.

## 5. Delegate public DNS validation

**Where:** Google Cloud and public DNS administrator workstations; Ubuntu for DNS checks.

If the organization does not already have a dedicated, approved validation zone, complete [the cloud and DNS walkthrough](deployment/dns-and-certificates.md#phase-5-establish-public-certificate-validation-and-authorize-caddy). It starts from zero projects and covers billing, API enablement, NS/SOA, CNAME, IAM and key-policy restrictions. If reusing an existing arrangement, verify each required checkpoint rather than creating duplicates.

The DNS owner delegates an unused child zone via permanent NS records, and adds the permanent CNAME from `_acme-challenge.<application-hostname>` to the delegated target. Cloud DNS permits Caddy to create/remove short-lived TXT records there. Preserve the public website, mail, parent nameservers and parent DNSSEC policy. Do not create a manual production TXT or a public app A record. Record the exact Cloud **project ID**, not its number.

After updating the operator shell helper with actual project ID and assigned NS, reload it and verify:

```bash
. /root/ledgeros-site.sh
dig @8.8.8.8 NS "$DNS_ZONE"
dig @8.8.8.8 SOA "$DNS_ZONE"
dig @8.8.8.8 +short CNAME "$CHALLENGE_NAME"
```

Expect the assigned NS/SOA and exact challenge target. No TXT outside an active challenge is normal. The cloud owner must confirm billing/API, reviewed IAM scope and approved service credential. DNS API authorization is still pending the staging test.

**Checkpoint 5:** delegation, alias, identity and credential approval recorded. Next: Step 6.

## 6. Prepare Caddy

**Where:** Ubuntu root and shared Caddy administrator. **Before:** network controls applied and approved DNS identity available.

Complete [Caddy preparation](deployment/dns-and-certificates.md#phase-6-prepare-the-shared-host-caddy-service), selecting the existing approved module-enabled proxy or the fresh package/custom-build path. Keep unrelated sites intact. The detailed guide installs the DNS credential securely, sets the systemd environment (including `ACME_EMAIL` for the generated staging file), configures the host's private bind IP, and prepares a separate candidate tree outside the live imports. It distinguishes a fresh stock `:80` site from a shared proxy. Do not activate the LedgerOS production site yet.

Verify module and candidate configuration:

```bash
/usr/bin/caddy list-modules | grep -Fx dns.providers.googleclouddns
python3 /srv/ledgeros/ops/preflight.py --config-only \
  --imported-site /etc/ledgeros-candidate/sites/ledgeros.caddy
check_ledgeros_site candidate
```

Expect the exact module name and configuration checks passed. The shell helper's `check_ledgeros_site candidate` function adapts the complete candidate Caddyfile with the actual service environment and checks the route without starting it. See [shell conventions](deployment/configuration-reference.md#shell-conventions). A parsed config alone does not prove DNS API access or successful TLS.

**Checkpoint 6:** binary/module, credential access, environment, candidate site and effective candidate route verified. Next: Step 7.

## 7. Initialize the application

**Where:** Ubuntu root, `dc` defined. **Before:** fresh empty database; approved image references; client access closed.

```bash
python3 /srv/ledgeros/ops/preflight.py
dc config --quiet
dc build web
dc up -d db
dc ps
```

Expect preflight passed, quiet Compose syntax check, successful build and healthy `db`. If not healthy, inspect `dc logs --tail 100 db`; do not delete volumes. Retain the build inventory as described in [review and pin images](deployment/configuration-reference.md#review-and-pin-images).

Review the schema changes before applying:

```bash
dc run --rm web python manage.py check
dc run --rm web python manage.py check --deploy
dc run --rm web python manage.py makemigrations --check --dry-run
dc run --rm web python manage.py migrate --plan
```

Expect no application errors or missing migrations. HSTS warnings `security.W005` and `security.W021` can be expected for the approved host-only policy; review their actual text and all other findings. Do not disable protections or enable domain-wide HSTS merely to silence warnings. With plan approved:

```bash
dc run --rm web python manage.py migrate
dc run --rm web python manage.py showmigrations
dc run --rm web python manage.py collectstatic --noinput
dc run --rm web python manage.py createsuperuser
```

Expect migrations marked `[X]`, collected assets and an interactive Admin account prompt. Retain credentials in the approved password manager; reserve superuser for administration. Do not create a duplicate if already created. No real accounting entries before Step 14.

```bash
dc up -d --wait web
dc run --rm --no-deps gateway nginx -t
dc up -d gateway
dc ps
dc port gateway 8080
python3 /srv/ledgeros/ops/preflight.py --running \
  --imported-site /etc/ledgeros-candidate/sites/ledgeros.caddy
```

Expect healthy `db`/`web`, running `gateway`, `127.0.0.1:18080`, and `Preflight passed`. The running check verifies relevant Django settings, container health check, mounted Nginx config, correct-host backend health and wrong-host rejection. It does not certify the shared proxy or network policy.

```bash
curl --fail --show-error -H "Host: ${APP_HOST:?}" \
  -H 'X-Forwarded-Proto: https' http://127.0.0.1:18080/api/v1/health/
```

Expected output:

```json
{"status":"ok"}
```

If any test fails, use the [troubleshooting guide](deployment/troubleshooting.md); a curl 52/empty response may be intentional Nginx host rejection. Do not weaken host checks or expose the backend to solve it.

**Checkpoint 7:** initialized schema, Admin, assets and healthy loopback backend with running preflight. Next: Step 8.

## 8. Install boot services

**Where:** Ubuntu root. **Before:** local health and preflight passed.

### Install boot services

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --install-systemd
systemd-analyze verify /etc/systemd/system/ledgeros*.service \
  /etc/systemd/system/ledgeros*.timer
systemctl daemon-reload
systemctl enable --now ledgeros.service
systemctl is-enabled ledgeros.service
systemctl status ledgeros.service --no-pager
dc ps
```

Expect `enabled`, `active (exited)`, healthy `db`/`web`, running gateway. The unit runs configuration preflight and starts existing images; it does not build, pull or migrate at boot. Backup units are installed but scheduling is enabled in Step 13. If status or readiness fails, inspect `journalctl -u ledgeros.service -n 100 --no-pager`.

**Checkpoint 8:** boot service enabled and backend healthy. Next: Step 9.

## 9. Test certificate issuance

**Where:** Ubuntu root/Caddy owner. **Before:** public delegation, IAM and candidate config ready.

Complete [isolated staging issuance](deployment/dns-and-certificates.md#phase-9-test-dns-authorization-in-isolated-caddy-staging). The generated `/srv/ledgeros/ops/staging.caddy` uses the recorded hostname and service environment; no hand-written site substitution is needed. Start it on a separate loopback port/storage with the Let's Encrypt staging CA. Obtain the exact-name untrusted staging certificate, record serial/expiry and verify TXT cleanup. Never install the staging root into client trust.

The existing acceptance procedure requires real automatic renewal evidence. Choose the staging-renewal route or obtain explicit owner approval to observe the first production automatic renewal instead. Do not run concurrent challenge writers for the same target. Document renewal pending until observed; production activation may proceed with that item pending only with owner agreement.

**Checkpoint 9:** staging issuance and cleanup verified; renewal route and responsible owner recorded. Next: Step 10.

## 10. Activate trusted HTTPS

**Where:** Ubuntu root, Caddy owner. **Before:** Steps 4, 6–9 passed; maintenance approved if shared.

Complete [Phase 10.1](deployment/dns-and-certificates.md#101-recheck-exact-hostname-env-binary-and-service-config) now. It rechecks the candidate, promotes the reviewed LedgerOS fragment and validates the complete production configuration on disk. Stop on any mismatch. Return here before starting or reloading Caddy.

```bash
systemctl enable caddy.service
```

Require successful candidate and syntax validation, then choose **one**:

| Current state | Command |
|---|---|
| Fresh/stopped | `systemctl start caddy.service` |
| Running; only site changed | `systemctl reload caddy.service` |
| Running; binary, environment or unit changed | `systemctl restart caddy.service` |

```bash
systemctl is-active caddy.service
PID=$(systemctl show caddy.service -p MainPID --value)
printf '%s\n' "$PID"
```

Expect `active` and nonzero numeric PID. Then:

```bash
readlink -f "/proc/$PID/exe"
readlink -f /usr/bin/caddy
journalctl -u caddy.service --since '10 minutes ago' --no-pager
```

The running executable must be the approved module-enabled binary (normally `/usr/bin/caddy.custom` when using package alternatives). The current log should identify the correct hostname, successful issuance or use of an already valid certificate. See [production activation diagnostics and cleanup](deployment/dns-and-certificates.md#phase-10-activate-production-https-in-shared-caddy) if not. A running service may still be acquiring its certificate.

```bash
set -o pipefail
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
    --imported-site /etc/caddy/sites/ledgeros.caddy
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

Expect `Configuration checks passed` and `{"status":"ok"}`. No `-k`: the client must trust the certificate. If admin API is configured differently, the shared Caddy owner must provide equivalent approved effective-config evidence. Record certificate identity, expiration and cleanup using the linked diagnostics. Leave the permanent DNS, API credential and production storage intact.

**Checkpoint 10:** trusted exact-name HTTPS works from Ubuntu, active route verified, certificate and cleanup evidence recorded. Next: Step 11.

## 11. Test approved clients

**Where:** approved LAN device, then approved VPN device. **Before:** trusted Ubuntu test passed.

**Client** — set actual hostname in each terminal. Use normal DNS, not `--resolve` or temporary hosts entries for final acceptance:

```bash
APP_HOST=ledgeros.example.net
dig +short A "$APP_HOST"
dig +short AAAA "$APP_HOST"
curl --fail --show-error "https://$APP_HOST/api/v1/health/"
curl --head "https://$APP_HOST/admin/login/"
curl --head "https://$APP_HOST/static/admin/css/base.css"
```

Expect private IPv4, no unintended IPv6, health `ok` and HTTP 200 for login and CSS. In your browser open `https://YOUR_HOSTNAME/admin/` with the actual host. Verify no trust warning, styled login, successful login/logout. If integration clients will be used, verify their resolver and trust stores too. No real entries yet. If Ubuntu passes and client fails, check normal DNS, VPN route and TCP 443 with network owner.

**Checkpoint 11:** LAN/VPN and browser tests recorded; only temporary hosts testing means normal DNS remains pending. Installation is functionally accessible, not yet accepted. Next: Step 12.

## 12. Test security and restarts

**Where:** Ubuntu, authorized and denied client networks, network owner. **Before:** notify owners and arrange console recovery.

Follow [denied paths and restart recovery](deployment/production-acceptance.md#phase-12-test-denied-paths-and-restart-recovery). Test host listeners, approved and denied clients (including unintended IPv6/direct paths), forwarded headers, Docker restart and full server reboot. Do not restart unrelated workloads without a maintenance window. Keep all restrictions in place. Confirm trusted HTTPS and actual container health after each restart; the transient staging service needs manual restart if retained for renewal.

**Checkpoint 12:** access restrictions demonstrated before/after restarts, measured recovery time, persistence evidence and any pending isolated tests recorded. Next: Step 13.

## 13. Prove backup and recovery

**Where:** Ubuntu root, backup/storage and accounting owners. **Before:** approved encrypted off-host destination, writes closed.

Complete [backup and restore](deployment/backup-and-recovery.md). Capture a frozen recovery checkpoint, generate a verified logical dump, protect the recovery set, transfer encrypted copies off-host, retrieve and decrypt the actual stored copy, restore into a separate Compose project, compare accounting fingerprints/balances and schedule local backups. Verify off-host job receipts and alerts; the local backup timer does not transfer or encrypt a dump by itself.

**Checkpoint 13:** restore reconciliation and timer/remote receipt evidence recorded, with recovery responsibilities and timing. Do not mark recovery passed merely because a dump exists. Next: Step 14.

## 14. Sign off before live books

**Where:** deployment owner, accountant, application/network/security and backup owners.

Complete the [production acceptance and handoff](deployment/production-acceptance.md#phase-14-complete-production-acceptance-and-handoff). Confirm accounting configuration, known limitations, approved access, TLS, automatic renewal, backup and recovery, and application/integration tests as applicable. Each criterion needs dated evidence; unobserved checks stay pending. Do not enter real accounting data until required gates pass and the responsible owner authorizes cutover. Any explicitly approved alternative acceptance policy must be documented; pending automatic renewal is not passed renewal.

**Checkpoint 14:** signed acceptance, handoff and operational monitoring in place. Proceed to [operations](deployment/operations.md).

## Change or adopt a hostname

Existing installations, including ones manually corrected before Issue #52, must use the [explicit adoption/change and rollback procedure](deployment/upgrade.md#change-or-adopt-a-hostname). Do not rerun setup with a different `--hostname` or replace each generated file by hand.

## Reference library

| Need | Read |
|---|---|
| Site worksheet, Ubuntu/Docker, internal DNS, firewall | [Prerequisites](deployment/prerequisites.md) |
| File paths, shell helper, image inventory, limits | [Configuration reference](deployment/configuration-reference.md) |
| Public DNS, Google Cloud, Caddy and certificate lifecycle | [DNS and certificates](deployment/dns-and-certificates.md) |
| Network, restart and final acceptance evidence | [Production acceptance](deployment/production-acceptance.md) |
| Backup, off-host transfer, restore and incident recovery | [Backup and recovery](deployment/backup-and-recovery.md) |
| Routine monitoring and maintenance | [Operations](deployment/operations.md) |
| Hostname adoption, release upgrade and rollback | [Upgrade and rollback](deployment/upgrade.md) |
| Failures, diagnostics and next actions | [Troubleshooting](deployment/troubleshooting.md) |
| Review record, test limitations and publication | [Maintainer notes](deployment/maintainer-notes.md) |
