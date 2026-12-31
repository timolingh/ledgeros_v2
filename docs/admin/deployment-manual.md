# LedgerOS production runbook

**Ubuntu Server 24.04 LTS | Private HTTPS | Release-specific application tooling**

This runbook covers LedgerOS installation, upgrade, deliberate reinstall and recovery on a Linux host using Docker Engine and host Caddy. It incorporates the hostname-aware installer. The application is accessible only from approved LAN and VPN networks; public DNS is used for certificate validation, not public application access.

Choose the task before executing commands:

- [Fresh installation](#1-plan-the-installation): follow steps 1–14.
- [Upgrade, including the older Caddy package](#upgrade-an-existing-installation): preserve books and check compatibility before downtime.
- [Reinstall and discard books](#reinstall-the-application-and-discard-its-books): reset the application while retaining working DNS and certificates.
- [Change the hostname](#change-the-application-hostname), [roll back](#roll-back-an-application-release), or [recover a service](#recover-the-actual-service).
- [Development through Nginx or Django](../../archived_docs/2026-12-30/docs/development.md): separate local testing workflow.

This document contains the complete production application procedures. DNS/Caddy provisioning and changes use the separate [infrastructure module](dns-and-certificates.md). Source selection, installed scripts and running images are separate states. The upgrade candidate tool is new in this revision and is **not in `v0.2.0-alpha`**; select a target release that includes it before following the new upgrade path.

**Validation status** — Independent installation and production acceptance remain pending. Use an approved release tag or commit and record its full commit ID. See the [remaining validation steps](maintainer-notes.md#validation-and-limitations).

## Start here

Follow Steps 1–14 in order. Required host, application, network acceptance and recovery commands are included below. Only DNS/Caddy infrastructure has a separate execution module. The checkpoints tell you when to return here. Use the [deployment record](#deployment-progress-record) to record evidence and resume at the first incomplete step.

| Step | Action | Complete when |
|---|---|---|
| [1](#1-plan-the-installation) | Record site parameters and approvals | Worksheet complete |
| [2](#2-prepare-ubuntu-and-docker) | Prepare server | Docker 28+, Compose and network readiness |
| [3](#3-install-ledgeros-files) | Run hostname-aware setup | Generated configuration passes preflight |
| [4](#4-restrict-network-access) | Internal DNS and firewall | Restrictions approved and applied |
| [5](#5-establish-or-reuse-dns-and-certificate-infrastructure) | Google Cloud, public delegation, credential | Alias, zone and identity verified |
| [6](#6-validate-the-applicationinfrastructure-boundary) | Caddy binary, environment and site | Complete candidate config validated |
| [7](#7-initialize-the-application) | Build, migrate, create Admin | Local backend healthy |
| [8](#install-boot-services) | Enable LedgerOS unit | Boot unit enabled |
| [9](#9-complete-infrastructure-issuance-evidence) | Isolated staging certificate | Exact name issued; TXT cleaned |
| [10](#10-activate-trusted-https) | Activate production Caddy | Trusted HTTPS healthy |
| [11](#11-test-approved-clients) | LAN/VPN and browser | Normal DNS, TLS and Admin tested |
| [12](#12-test-security-and-restarts) | Denied paths, Docker and Ubuntu restart | Security and recovery demonstrated |
| [13](#13-prove-backup-and-recovery) | Off-host backup, restore and timer | Reconciled isolated restore |
| [14](#14-sign-off-before-live-books) | Production acceptance | Required evidence and owner approval |

### How to run commands

All shell blocks in this main guide run **on Ubuntu as root**, unless marked **Client**. Connect with your named administrator account and run `sudo -i`. Run commands one at a time and stop if an unexpected error occurs. A block beginning with `cat <<`, a shell function or a loop is one complete action; paste it intact. A command that normally returns no text is described as such. Use `echo $?` immediately after a command if an exit code is unclear. For Nano, use Ctrl+O, Enter, Ctrl+X to save and exit. Configuration examples are file contents, not shell commands.

Examples use `ledgeros.example.net` and `192.168.50.20`; replace them with approved values. The reserved example domain cannot be used for real issuance. Only the installed hostname is authoritative. The private IP, Google project ID, challenge target and monitored ACME email are independent settings. Never expose keys or passwords, print unfiltered Compose configuration, or run `source` on `runtime.env` or `cloud-dns.env`.

## 1. Plan the installation

## Phase 1. Record deployment decisions and responsibilities

**Location:** Planning worksheet and administrator workstations. **Owner:** Primary operator, network/DNS/cloud administrators, accountant and shared Caddy owner. **Before starting:** approval to install a private application, ownership of a real domain, and access to the target server. **Objective:** settle names, responsibilities and acceptance criteria before editing infrastructure.

### 1.1 Complete the worksheet

Record actual values in a protected copy of this table. The examples are consistent but not provisioned resources. Use a stable private IPv4 address and exact fully qualified hostname. The example assumes a single-label application host under the parent and an unused `acme` child zone. Other naming arrangements require the DNS owner to calculate and verify the corresponding relative record names.

| Item | Worked example or required decision | Actual value / owner |
|---|---|---|
| Application hostname (`APP_HOST`) | `ledgeros.example.net` | |
| Stable server private IPv4 (`SERVER_IP`) | `192.168.50.20` | |
| Public parent (`PARENT_DOMAIN`) | `example.net` | |
| Delegated public DNS zone (`DNS_ZONE`) | `acme.example.net` | |
| Parent NS relative host | `acme` | |
| Challenge CNAME relative host | `_acme-challenge.ledgeros` | |
| Challenge FQDN (`CHALLENGE_NAME`) | `_acme-challenge.ledgeros.example.net` | |
| CNAME target (`ACME_DNS_TARGET`) | `ledgeros.acme.example.net` | |
| Google Cloud project display name | Example ACME Validation | |
| Actual globally unique project ID (`GCP_PROJECT`) | Record after creation, not project number | |
| Cloud managed zone resource name | `example-acme-validation` | |
| Assigned authoritative NS and SOA | Record after creation; do not invent values | |
| DNS API service account | `ledgeros-caddy-dns`, actual email after creation | |
| ACME contact (`ACME_EMAIL`) | Monitored organization address | |
| Application root | `/srv/ledgeros` | |
| Backend | `127.0.0.1:18080` (container gateway port 8080) | |
| Imported Caddy site and local admin endpoint | Normally `/etc/caddy/sites/ledgeros.caddy` and `http://localhost:2019` | |
| Infrastructure status | New preparation complete / existing checks passed / blocked; date and evidence | |
| Approved LAN and VPN source CIDRs | Confirm actual source addresses at server, not guessed | |
| Approved SSH management sources | Preserve access and test second session | |
| Internal resolver, public DNS editor, firewall owner | Names, addresses/console and contacts | |
| Primary and backup operators, Caddy owner, cloud billing/IAM/security owners | Named contacts and escalation | |
| Ubuntu release/architecture and console | Ubuntu 24.04 LTS, amd64 or arm64 | |
| Release | Approved Git commit/tag, images, Gunicorn version | |
| Backup destination, encryption and recovery-key owner | Protected separate device; retention and alert owner | |
| Recovery point objective (RPO) | Maximum acceptable data loss | |
| Recovery time objective (RTO) | Maximum tolerable downtime | |
| Accounting owner | Currency, chart, periods, cutover and security exceptions | |
| Boot dependencies | Storage mounts, disk unlock, VM host, console, power recovery | |
| Renewal acceptance route | Phase 9: staging or approved production observation | |

CIDR notation describes a network range (for example `192.168.50.0/24`). The network administrator must approve the actual ranges and distinguish approved users from guests even if they share a network. Record the firewall mechanism and any upstream controls.

### 1.2 Understand the architecture

| Service | Purpose |
|---|---|
| Shared host Caddy | HTTPS on the assigned private IPv4 port 443; routes by hostname and manages certificates |
| `gateway` | Nginx serves collected static files and forwards requests; Docker publishes only `127.0.0.1:18080` |
| `web` | Gunicorn/Django on private Docker networks |
| `db` | PostgreSQL 16 on a separate private network; persistent volume; no published port |

```mermaid
flowchart LR
  U[Approved LAN or VPN client] -->|HTTPS 443| C[Host Caddy]
  C -->|127.0.0.1:18080| N[Nginx gateway]
  N --> W[Django / Gunicorn]
  W --> D[PostgreSQL]
  C -->|Authenticated DNS API| G[Dedicated Cloud DNS zone]
  I[Public certificate issuer] -->|Public TXT query| G
```

Internal DNS maps the application name to the private address. Public DNS only validates control of the name. The public website, email, existing parent nameservers and other applications stay intact. Caddy is operated separately from LedgerOS; coordinate any shared-proxy change with its owner.

Reference: [packaged Ubuntu deployment](../../deploy/ubuntu/README.md), [user manual](../user/user-manual.md), [application specification](../PRD.md). The repository's default Dockerfile and `docker-compose.yml` are for development, not this server.

### 1.3 Record progress

Use the [single deployment progress record](#deployment-progress-record) to record dated evidence and the next incomplete step. No checks are pre-certified.

**Gate 1:** owners, approved release and site values recorded; unknown cloud-generated values explicitly pending. Return to [Step 2](#2-prepare-ubuntu-and-docker).

## 2. Prepare Ubuntu and Docker

## Phase 2. Prepare Ubuntu Server and Docker

### 2.1 Check the server and administrative access

**Location:** Ubuntu / named sudo administrator. **Prerequisite:** stable server address, approved management access, console recovery. **Objective:** confirm the platform and make sure maintenance cannot strand the operator.

Install Ubuntu Server 24.04 LTS using the organization's approved image. Provide reliable power, monitored storage, and console access. Four CPUs and 8 GB RAM are a planning example, not a tested guarantee. Allow disk space for Docker, logs, database and backup staging. Assign the stable address, route and resolver through the network administrator. Disable unattended sleep/suspend under server policy; document disk-unlock and VM/storage dependencies.

Open an SSH connection from an approved management device using its authorized key, and open a second independent connection. Test `sudo -i` and confirm the recovery console works before firewall changes. In the root shell run:

```bash
id -u
ip -br address
ip route
resolvectl status
timedatectl status
uname -m
cat /etc/os-release
df -h
```

Expected: UID 0; assigned IPv4 on the intended interface; approved route and DNS resolver; synchronized clock; Ubuntu 24.04; `x86_64` (amd64) or `aarch64` (arm64); adequate space. These inspect rather than configure networking. Stop if address, resolver, time, capacity, SSH or console differs from the worksheet; ask the owner to correct it. Do not guess the interface or replace netplan remotely.

### 2.2 Install host tools and inspect Docker before setup

**Location:** Ubuntu / root. Run:

```bash
apt-get update
apt-get install python3 git curl ca-certificates openssl dnsutils \
  util-linux coreutils nano gnupg
command -v docker
```

If Docker is absent, proceed to 2.3. If it exists, inspect **before** changing anything:

```bash
docker version --format '{{.Server.Version}}'
docker compose version
systemctl is-active docker
dpkg -l | grep -E 'docker-ce|docker.io|containerd|docker-compose'
apt-cache policy docker-ce docker.io
docker ps -a
docker volume ls
```

A grep with no matching packages may indicate another installation mechanism. Inspect `command -v docker`, service definition and package ownership; do not mix mechanisms. A daemon connection failure is not proof Docker is absent. Expected: Linux server Engine **28.0.0 or newer**, Compose v2 plugin, active service. Older Docker releases can expose localhost-published ports to other hosts on the same L2 segment; this deployment requires Engine 28+, default bridge behavior, no unexpected direct routing, plus independent remote tests. See [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/).

For an existing host, inventory running and stopped workloads and volume mounts before upgrading. For each relevant container, replace `CONTAINER_NAME` with its name; these commands avoid printing environment secrets:

```bash
docker inspect --format '{{.HostConfig.RestartPolicy.Name}}' CONTAINER_NAME
docker inspect --format '{{json .Mounts}}' CONTAINER_NAME
```

Record restart policy, owners, dependencies, backup and recovery plan, and approved interruption window. Do not stop unrelated workloads without approval. Do not use `docker system prune --volumes`, delete volumes, or uninstall packages blindly to fix a version error.

### 2.3 Fresh Docker installation or approved upgrade

**Location:** Ubuntu / root. **Prerequisite:** signed package source and maintenance approval if existing host. Choose one path; do not run both.

**Fresh host (no conflicting Docker/containerd packages):** follow the current [official Docker Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/) and verify the supported Ubuntu release. The following is the apt-repository procedure; compare it to the official instructions before executing. Do not overwrite an existing repository/key without review.

```bash
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
```

Create the signed package source (this block is one command):

```bash
cat > /etc/apt/sources.list.d/docker.sources <<EOF_DOCKER
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF_DOCKER
```

```bash
apt-get update
apt-cache policy docker-ce
apt-get install docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
```

Review candidate/version and package changes first; reject an unsuitable candidate. Expect installation of Engine and plugins with no unrelated package removal. For controlled production releases select approved available package versions per Docker's guide, rather than implicitly choosing a moving latest release.

**Existing official `docker-ce` installation:** if already supported, no upgrade is needed just for this manual. If below minimum, after approved backup and maintenance planning, run:

```bash
apt-get update
apt-cache policy docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
apt-get -s install docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
```

Inspect simulated changes and confirm the approved candidate meets the minimum and is compatible with other workloads. If acceptable, run the actual upgrade:

```bash
apt-get install docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
```

**Existing Ubuntu `docker.io` or other packaging:** inspect `apt-cache policy docker.io docker-compose-v2`. If the distribution's approved packages supply Engine >=28 and the Compose v2 plugin, plan and simulate that distribution's upgrade (`apt-get -s install docker.io docker-compose-v2`), verify candidate and package names on this Ubuntu release, then run the same install without `-s` if approved. If not, stop; arrange a backed-up, supported migration to Docker's official packages using its conflict-removal instructions, retaining volumes and verified workload recovery. Do not install `docker-ce` alongside `docker.io`, substitute incompatible containerd packages or perform an unreviewed downgrade. The rollback plan must cover data compatibility and unrelated applications.

### 2.4 Confirm prerequisites and recovery after package changes

```bash
systemctl enable --now docker.service containerd.service
docker version --format '{{.Server.Os}} {{.Server.Version}}'
docker compose version
systemctl is-active docker.service
docker info --format '{{.DockerRootDir}}'
docker ps -a
df -h
```

Expect `linux` and server version >=28, Compose plugin, `active`, known storage path and healthy expected existing workloads. Inspect errors with `journalctl -u docker.service -n 100 --no-pager`. Check any unrelated workloads with their owners and restore their approved restart policies. A Docker package upgrade may restart services; it does not inherently require a machine reboot. Review `/var/run/reboot-required` if present and schedule a reboot if required by host maintenance policy. Docker access effectively grants host administration; do not broadly add users to the docker group. Do not disable AppArmor globally to fix a file-access problem.

**Gate 2:** record versions, architecture, capacity, storage location, SSH/console access and existing workload state. Return to [Step 3](#3-install-ledgeros-files).

## 3. Install LedgerOS files

**Where:** Ubuntu root. **Before:** approved source revision and hostname. Fresh application storage only. For an existing disposable application use [Reinstall](#reinstall-the-application-and-discard-its-books) first; do not initialize over an existing database.

The clone command below is for an absent checkout only. If a clean checkout already exists but application storage/configuration is fresh, skip cloning, inspect `git -C /srv/ledgeros/release status --short`, and reuse it. An existing installed application belongs in the upgrade or reinstall task. Use approved Git authentication for a private repository, never a token in the URL.

```bash
install -d -o root -g root -m 0750 /srv/ledgeros
git clone https://github.com/timolingh/ledgeros_v2.git /srv/ledgeros/release
```

Select the approved release containing the hostname-aware installer:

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

Expect `Setup complete. Application hostname: ...` and the intended lowercase DNS name. The installer generates secrets, installed scripts and Django, Compose, Nginx, production and staging Caddy configuration using that one hostname. It does not start services or configure the shared host proxy. **Do not edit the generated hostname in each file.** Use the upgrade task for legacy adoption and the hostname-change task for an intentional rename. The installer preserves existing files on reruns; it does not automatically update them from new release templates.

### Create the application shell helper

Setup installs the application and infrastructure helpers separately in `ops/`. Set the approved private IPv4 address in the non-secret `operator-site.env`; leave DNS values as `PENDING` until their provisioning steps. This is a literal key/value file, not shell code: do not source it. The hostname is read from `ops/hostname`; do not add another hostname setting.

```bash
ip -br address
nano /srv/ledgeros/ops/operator-site.env
. /srv/ledgeros/ops/operator-application.sh
ledgeros_require SERVER_IP
printf '%s\n' "$APP_HOST" "$SERVER_IP"
python3 /srv/ledgeros/ops/preflight.py
```

Stop on any failed command. Require the actual hostname/address and `Preflight passed`. After each SSH reconnect, enter `sudo -i` and source `/srv/ledgeros/ops/operator-application.sh` again, then run `ledgeros_require SERVER_IP`. The infrastructure helper is loaded separately when needed. If helper files are absent, use [operator helper adoption](#adopt-packaged-operator-helpers); updating the checkout alone does not update installed code. Never source runtime.env or the Caddy environment file. Keep users/integrations closed until acceptance; after containers start, the network/proxy owner must maintain access limited to designated maintenance testers. LedgerOS has no automatic read-only maintenance switch.

### Review release images and application limits

#### Review and pin images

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

Build the application image, then save its identity and installed Python package list. Run each command below separately in the same root shell. Stop if any command fails. The first command loads the installed `dc` helper for this terminal; it does not start services.

```bash
. /srv/ledgeros/ops/operator-application.sh
dc build web
```

Expect the build to finish successfully. Then create a protected directory for the deployment record and read the configured application image name without loading the secrets file as shell code:

```bash
umask 077
BUILD_RECORD=$(mktemp -d /root/ledgeros-build-XXXXXXXX)
APP_IMAGE=$(sed -n 's/^LEDGEROS_APP_IMAGE=//p' /srv/ledgeros/ops/runtime.env)
test -n "$APP_IMAGE"
printf 'Image: %s\nRecord directory: %s\n' "$APP_IMAGE" "$BUILD_RECORD"
```

Save and display the release commit, package list, image ID and operating system/architecture:

```bash
set -o pipefail
git -C /srv/ledgeros/release rev-parse HEAD | tee "$BUILD_RECORD/release-commit.txt"
dc run --rm --no-deps web pip freeze | tee "$BUILD_RECORD/python-packages.txt"
docker image inspect "$APP_IMAGE" --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  | tee "$BUILD_RECORD/image-identity.txt"
```

Expect a Git commit, Python package/version lines, and an image identity such as `sha256:… linux/amd64` (the architecture may differ). The outputs are now saved in the printed record directory; add that directory's path to your deployment worksheet and include its contents in the recovery set. The package command runs a temporary container and removes it afterward. These commands do not start the application service.

Locally built images might not have a registry digest. The text records above do not back up the image itself. Save a reviewed image archive/checksum or protected registry copy as in [upgrade and rollback](#upgrade-an-existing-installation); use a unique release tag for each different build.

#### Security and application limitations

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

**Connections to other applications (optional):** An integration lets other software send requests to LedgerOS through its application programming interface (API). For example, a separately implemented and authorized property management application could submit accounting transactions. A fresh installation has no authorized integration clients; generating an integration secret alone does not authorize one. Browser-based use does not require integration setup, which can be deferred. LedgerOS is not yet a complete standalone bookkeeping interface; see the [product overview](../PRD.md).

For ordinary human accounting access, a superuser uses Django Admin **Users** to activate the individual account, enable **Staff status**, and add it to **Accounting Operator**. The standard migration step creates this group; it does not enroll existing users. Staff flags or model permissions alone are insufficient. Operators can read audit history but cannot edit it or manage users/groups unless separately granted Django auth-administration permissions. Verify one operator can open accounts and one unassigned staff account cannot, using both Admin and the core API.

If needed, follow the [integration specification](../PRD.md#integration). Give each external application its own client identity and secret, and grant only the operations (scopes) and event types it needs. Store secrets in `runtime.env` and client definitions in `/srv/ledgeros/ops/api_clients.yml`; omit `api_key_env` as specified there. With owner approval edit the exact files using `nano /srv/ledgeros/ops/runtime.env` and `nano /srv/ledgeros/ops/api_clients.yml`; preserve secret permissions and follow the integration specification for actual client fields. Before enabling submissions, validate the configured registry with the intended runtime environment:

```bash
dc run --rm web python manage.py validate_api_clients
```

Require a successful client count and no validation errors. A deliberately empty packaged registry remains unused until integrations are configured; validation rejects an empty registry. HMAC is required for integration reads and writes. API-key-only clients must migrate before upgrading. This is optional, not a prerequisite for browser access. Recreate `web` after changing its environment, then recreate `gateway` so Nginx resolves the current web container. Have the application owner review permissions and retry behavior before enabling submissions. Other API authentication mechanisms, including Django user authentication, are separate from the integration-client registry; review their limitations in the specification.

**Checkpoint 3:** approved commit, generated hostname, preflight and owner-reviewed settings recorded. No accounting data or services yet. Next: Step 4.

## 4. Restrict network access

## Phase 4. Configure internal DNS and network access

**Location:** Internal DNS and network administrator consoles, Ubuntu root and approved client. **Prerequisite:** stable IP and hostname, Phase 3 complete. **Objective:** provide private name resolution and restrict access before package installation or starting Caddy.

### 4.1 Internal name resolution

Ask the office/VPN DNS administrator to add an internal A record for `APP_HOST` at `SERVER_IP`, preserve the remaining public/internal records, and confirm the LAN and VPN resolvers and source networks. Do not add a public application A record. This IPv4-only deployment should have no unintended AAAA record. Specific server-side DNS console steps depend on the organization's resolver; the DNS owner must supply and record the actual configuration and evidence rather than guessing its software.

**Location:** approved LAN client then approved VPN client / regular user. In each terminal, set `APP_HOST` and `SERVER_IP` to actual worksheet values (not the examples). On Ubuntu these are already supplied by the helper.

```bash
APP_HOST='ledgeros.example.net'
SERVER_IP='192.168.50.20'
dig +short A "$APP_HOST"
dig +short AAAA "$APP_HOST"
```

Expected: the first returns the assigned private IPv4, the second no unintended IPv6 answer. If different, ask the resolver owner to check its internal zone, VPN split DNS and secure-DNS settings. `dig` queries DNS; it does not verify OS hosts-file overrides. Test the normal system resolver as well.

**Temporary Mac testing (optional, not production DNS acceptance):** if DNS work is pending and the network owner approves local testing, inspect and edit only the dedicated entry:

```bash
grep -nF "$APP_HOST" /etc/hosts
sudo nano /etc/hosts
```

If there is no existing conflicting entry, append one line with the actual IP and hostname, e.g. `192.168.50.20 ledgeros.example.net`. Do not delete unrelated lines. Save and test:

```bash
dscacheutil -q host -a name "$APP_HOST"
```

Expected: `ip_address` shows the assigned private IP. If stale, flush the macOS DNS cache using the approved local procedure (`sudo dscacheutil -flushcache`; `sudo killall -HUP mDNSResponder`) and retry. A host override does not create a route, bypass a firewall, create a DNS challenge, or prove internal DNS. Once real DNS is ready, remove only the test line with `sudo nano /etc/hosts`, repeat the cache and normal resolver checks, then run Phase 11 from LAN and VPN. A single test without changing DNS is `curl --resolve` in Phase 10; it retains certificate name/chain validation.

### 4.2 Approve and apply network policy before Caddy installation

**Location:** firewall/router or network administrator console; Ubuntu / root for inspection. **Prerequisite:** two tested management sessions and console recovery. Keep management traffic allowed. The network owner must identify the actual firewall (UFW, nftables or upstream policy), interface and seen source CIDRs and apply the approved rules in their supported tool. There is no safe universal firewall command for a shared host.

| Traffic | Required policy |
|---|---|
| TCP 443 to assigned private address | Approved LAN and VPN sources only; deny guests, unauthorized internal and outside clients |
| TCP 22 or actual SSH port | Existing approved management access only; never remove working SSH rule prematurely |
| TCP 80, 18080, 2019, 18443, 8000, 5432 | Unavailable remotely for LedgerOS; coordinate any unrelated services |
| Outbound TCP 443 | Certificate issuer, Google Cloud DNS API and approved package registries |
| DNS UDP/TCP 53 | Approved internal DNS plus public resolvers used by Caddy (example 8.8.8.8 and 8.8.4.4) |
| IPv6 / direct routing | No alternate unapproved path to app or containers; no public NAT/tunnel to LedgerOS |

Inspect the actual mechanism (run commands only for installed tools):

```bash
ip -br address
ip route
ss -lntup
command -v ufw && ufw status verbose
command -v nft && nft list ruleset
command -v iptables && iptables -S
```

A missing optional command is not a failed acceptance test. Record the approved host/upstream rules and how they enforce source restrictions; raw firewall dumps alone are not proof. Docker can bypass ordinary UFW handling of published ports; the loopback mapping and default bridge/no unexpected direct routing are essential. Have the network owner verify Docker daemon/network configuration and source visibility rather than weakening rules to get a connection. Preserve SSH by testing a new authorized management connection after any change and retaining console fallback. If port 443 is already used, coordinate shared Caddy ownership before continuing. Check the stock Caddy package may briefly start port 80; keep it inaccessible from remote devices and stop the fresh default service in Phase 6.

**Gate 4:** firewall owner confirms policy, management access remains intact, no public port forwarding; internal DNS either verified or explicitly pending while a local-only test is approved. Phase 12 independently verifies actual remote restrictions. Return to [Step 5](#5-establish-or-reuse-dns-and-certificate-infrastructure).

## 5. Establish or reuse DNS and certificate infrastructure

This step prepares DNS and Caddy. The application does not need to be running yet. Choose the path that matches this hostname and server:

| Your situation | Do this now | Where to resume |
|---|---|---|
| DNS, Caddy or certificates have not been configured for this site | In the infrastructure module, create the [shell helper](dns-and-certificates.md#infrastructure-shell-inputs), then complete **Phase 5 and Phase 6 through section 6.6**. Stop there; do not run Phases 9 or 10 yet. | Return to **Step 6 below**. |
| This same hostname and server already have working DNS, Caddy and a trusted certificate, including when reinstalling only LedgerOS | Complete the module's [existing-site checks](dns-and-certificates.md#reuse-an-existing-site). Keep the existing DNS records, credentials, Caddy configuration and certificate storage. | Return to **Step 6 below**, using its existing-site commands. |
| The existing setup is incomplete, has failed checks, or needs a hostname, proxy or credential change | Resolve the specific issue using the relevant infrastructure-module section. Do not rerun all provisioning commands over an existing setup. | Continue to **Step 6** only after the preparation or reuse checks pass. |

Record the actual hostname (`APP_HOST`), server IP (`SERVER_IP`), backend (`127.0.0.1:18080`), imported Caddy site path, local Caddy admin endpoint, and check results in the [installation worksheet](#11-complete-the-worksheet). “Imported site” means the site file loaded by the main Caddyfile; “admin endpoint” means Caddy's local configuration API, normally `http://localhost:2019`.

Keep the network restrictions from Step 4 in place and retain SSH access. Application initialization happens in Step 7; certificate issuance evidence and final HTTPS checks happen in Steps 9 and 10.

**Checkpoint 5:** either infrastructure-module section 6.6 passed for the prepared candidate, or the existing-site checks passed. The worksheet records which path you used and the actual configuration paths. Continue to Step 6.

## 6. Validate the application/infrastructure boundary

For a new or changed Caddy site, the infrastructure module prepares and validates a candidate. Source its helper only after creating it there:

```bash
. /srv/ledgeros/ops/operator-infrastructure.sh
python3 /srv/ledgeros/ops/preflight.py --config-only --imported-site /etc/ledgeros-candidate/sites/ledgeros.caddy
check_ledgeros_site candidate
```

For an existing unchanged site, use the live fragment instead:

```bash
python3 /srv/ledgeros/ops/preflight.py --config-only --imported-site /etc/caddy/sites/ledgeros.caddy
```

Require configuration checks passed. The generated and imported fragments must agree; review differences with the proxy owner, preserving approved customizations. Record whether the current check target is **candidate** or **live** for step 7.

## 7. Initialize the application

**Where:** Ubuntu root, `dc` defined. **Before:** fresh empty database; approved image references; client access closed.

```bash
python3 /srv/ledgeros/ops/preflight.py
dc config --quiet
dc build web
dc up -d db
dc ps
```

Expect preflight passed, quiet Compose syntax check, successful build and healthy `db`. If not healthy, inspect `dc logs --tail 100 db`; do not delete volumes. Retain the build inventory as described in [review and pin images](#review-and-pin-images).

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

If any test fails, use the [troubleshooting guide](#troubleshoot); a curl 52/empty response may be intentional Nginx host rejection. Do not weaken host checks or expose the backend to solve it.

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

## 9. Complete infrastructure issuance evidence

For new or changed DNS credentials/certificate configuration, return to the infrastructure module for [isolated staging issuance](dns-and-certificates.md#phase-9-test-dns-authorization-in-isolated-caddy-staging). For existing unchanged infrastructure, verify and reuse its recorded evidence rather than requesting certificates again.

Record the renewal owner, monitoring and actual evidence. The current acceptance baseline requires observed automatic renewal, which may take weeks; initial issuance is not renewal. A responsible owner's documented alternative policy is an explicit decision, not an automatic consequence of finishing installation.

**Checkpoint 9:** required issuance/cleanup evidence and renewal status recorded. Return here for application acceptance.

## 10. Activate trusted HTTPS

**Where:** Ubuntu root. **Before:** local backend healthy; infrastructure prerequisites recorded.

For a new or changed site, the infrastructure owner completes [production activation](dns-and-certificates.md#phase-10-activate-production-https-in-shared-caddy), including full configuration validation and the appropriate start/reload/restart. Return here after that handoff. For existing unchanged infrastructure, proceed directly to these verification commands; no Caddy activation is needed.

```bash
. /srv/ledgeros/ops/operator-application.sh
systemctl is-active caddy.service
set -o pipefail
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
    --imported-site /etc/caddy/sites/ledgeros.caddy
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

Expect `active`, `Configuration checks passed` and `{"status":"ok"}`. No `-k`: the client must trust the certificate. For a nonstandard admin API or imported site path, use the actual infrastructure handoff values. Inspect the served certificate and host bindings:

```bash
openssl s_client -connect "$SERVER_IP:443" -servername "$APP_HOST" </dev/null 2>/dev/null |
  openssl x509 -noout -subject -issuer -serial -dates -ext subjectAltName
ss -lntup
dc port gateway 8080
```

Require the exact hostname/SAN, valid production certificate, the assigned private HTTPS address and `127.0.0.1:18080` for the gateway. Certificate inspection alone is not chain validation; the trusted curl above must pass. Record certificate and renewal status from the infrastructure owner; preserve permanent DNS, credentials and certificate storage.

**Checkpoint 10:** trusted HTTPS and active application route verified. Next: approved clients.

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

## Phase 12. Test denied paths and restart recovery

**Location:** Ubuntu root, network team at independent approved and denied clients, Caddy/other workload owners. **Prerequisites:** approved client tests passed or specifically recorded evaluation limitation; planned downtime, users/integrations paused, console and disk-unlock access, approved backups/checkpoint or no real data. **Objective:** demonstrate remote security and service survival after Docker and Ubuntu restarts. This is not inferred from a local listener alone.

### 12.1 Test host listeners and independent network paths

```bash
ss -lntup
dc ps
dc port gateway 8080
docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

| Port / service | Dedicated reference host expectation |
|---|---|
| 443 Caddy | Assigned private IPv4 only, network ACL restricts approved sources |
| 18080 gateway | `127.0.0.1:18080` only |
| 2019 Caddy admin | Localhost only (may show IPv6 loopback) |
| 18443 staging | Loopback only when retained; otherwise absent |
| 80 HTTP | No dedicated reference listener; not reachable for LedgerOS |
| 8000 Gunicorn / 5432 PostgreSQL | No host-published app/database port |

Investigate other development workloads and published ports; do not shut down unrelated services without approval. Inspect IPv6 listeners and direct routing with network owner. From a Mac on an approved client network (set actual server IP), run:

```bash
SERVER_IP='192.168.50.20'  # Replace with actual address.
for port in 80 443 18080 2019 18443 8000 5432; do
  nc -G 3 -zv "$SERVER_IP" "$port"
done
```

On Linux with netcat installed use `nc -w 3 -zv` instead of Mac `-G`. The loop intentionally continues on connection failures. Expect only 443 success on a dedicated host; all other listed ports fail remotely. On a shared host document any authorized unrelated-service exception without exposing LedgerOS. From **guest, unapproved same-LAN devices, denied VPN and outside network**, network owner repeats TCP 443 and other forbidden path checks using the actual relevant destination, routing and perimeter configuration; all LedgerOS access must fail. An outside client's inability to route to a private IP alone does not rule out public NAT, public IPv6 or tunnel access; inspect those independently. IPv6 checks must cover any actual AAAA or network-facing IPv6 address, using `nc -6` where supported; do not test a made-up address. Record source network/IP scope, target, expected/actual and date. A timeout/refusal is acceptable for denied path; a TCP success from denied source is a blocker. Keep SSH management tests separate. Do not loosen firewall to make a denied test pass.

### 12.2 Pause activity and test Docker restart

**Location:** Ubuntu / root. Notify all Docker and shared-proxy owners; restarting Docker affects unrelated containers. Pause users and integrations and wait for requests, pause backup scheduling as in [Pause backups for maintenance](#pause-backups-for-maintenance), confirm no backup job is running. If the timer has not yet been enabled (normal initial install), record that fact; do not enable/resume it until Phase 13. If real data exists, take approved recovery checkpoint and use maintenance/recovery procedure, not an improvised restart.

```bash
systemctl restart docker.service
systemctl status ledgeros.service caddy.service --no-pager
dc ps
```

Expect healthy db/web and running gateway; wait for documented readiness and investigate failures. `ledgeros.service` active(exited) is normal for the one-shot unit but is not proof of container health. Repeat [Step 7 running preflight and backend test](#7-initialize-the-application) (verification commands only, not initialization), [Step 10 trusted HTTPS and active route](#10-activate-trusted-https) (verification only, do not restart Caddy just to test), [Step 11 LAN/VPN client checks](#11-test-approved-clients) and independent denied-network checks in 12.1. Check unrelated workload recovery with owners.

### 12.3 Verify forwarded-header behavior

**Location:** approved client / regular user (actual `APP_HOST` set). Test a client-supplied misleading header:

```bash
curl --fail --show-error -H 'X-Forwarded-Proto: http' \
  "https://$APP_HOST/api/v1/health/"
```

Expected health `ok`, no redirect/failure. This is end-to-end evidence that the chain handles the header as expected; it does not alone isolate which proxy replaced it. Review Caddy's default forwarded-header behavior and Nginx scheme enforcement/forwarding with proxy owner, especially if upstream trusted-proxy settings change. Preserve local-only backend and Django's secure proxy header. Test secure cookie/protected save in separate acceptance staging, not live books. Stop for unexpected behavior.

### 12.4 Reboot the Ubuntu host and resume without desktop login

Before reboot, verify console/disk unlock, service enablement, backup paused and owners notified. From Ubuntu root:

```bash
systemctl is-enabled ledgeros.service caddy.service docker.service
systemctl reboot
```

Expect enabled units. SSH disconnects after reboot. Record UTC start and recovery time from another device; complete required disk unlock via approved console. Reconnect as named user; run:

```bash
sudo -i
. /srv/ledgeros/ops/operator-application.sh
ip -br address
systemctl status ledgeros.service caddy.service docker.service --no-pager
dc ps
dc port gateway 8080
python3 /srv/ledgeros/ops/preflight.py --running \
  --imported-site /etc/caddy/sites/ledgeros.caddy
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

Require correct stable address, healthy containers, active services, loopback mapping, trusted health. Recheck Caddy PID/executable ([10.2](dns-and-certificates.md#102-enable-and-apply-the-correct-service-action)), normal client and denied path tests, unrelated workloads, and persistence of staged records with the accounting owner in an isolated acceptance environment. Do not put trial entries in production. If using route A for renewal, verify `systemctl is-active ledgeros-acme-staging.service`; it is transient and will normally be absent/inactive after reboot. Restart using the exact [Phase 9.2 start command](dns-and-certificates.md#92-validate-and-start-the-transient-service) with existing XDG directories (after validation and coordination), then inspect same certificate/expiry and loopback listener. Route B does not restart staging.

If service fails, keep restrictions and users paused; inspect journals `journalctl -b -u ledgeros.service -u caddy.service -u docker.service --no-pager`, mount/network timing and disk unlock; fix and repeat. Do not expose port 18080 or change firewall to bypass failed recovery. Record elapsed downtime and compare with RTO. If backup timer was previously enabled, resume and confirm next run after validation per maintenance procedure. Otherwise leave scheduling to Phase 13. Keep users/integrations closed until Phase 14.

**Gate 12:** approved and denied evidence before/after both restarts, header behavior, healthy recovery, recorded time and persistence evidence (or separately pending isolated test). Return to [Step 13](#13-prove-backup-and-recovery).

## 13. Prove backup and recovery

## Phase 13. Configure backups and rehearse an isolated restore

**Location:** Ubuntu / root, backup-storage and accounting owners. **Prerequisites:** Phase 12 checks recorded, users/integrations closed, protected off-host destination and encryption/recovery procedure approved. **Objective:** show that the database and configuration can be restored independently and reconciled, then enable scheduled backups and alerts. Do not accept production based only on a local dump or VM snapshot.

### 13.1 Decide what to retain

**Location:** operator, backup and accounting owners. Agree the recovery set, frequency and protected destination before taking a dump.

The local backup script captures the whole PostgreSQL database, including accounting, request and audit records. Request records are needed to prevent duplicate submissions after recovery; retaining only journal entries is insufficient.

Also retain a protected recovery set containing:

- `/srv/ledgeros/ops`, including `hostname`, settings, secrets and installed service templates; include the protected operator helper, actual imported Caddy fragment and release-specific configuration checks.
- Shared Caddy configuration, persistent certificate storage, delegated zone and Google Cloud DNS credential recovery details from the proxy administrator.
- The source commit, exact application image, base-image identifiers and installed Python package list.
- Site-specific systemd overrides, network rules, DNS details and disk-unlock instructions.
- Backup checksums, checkpoint comparisons and reconciliation records.

Static files can be regenerated using the matching application image. Agree retention and frequency with the owner of the books. Nightly backups can lose approximately a day's work; choose a more frequent schedule or a separately designed database recovery strategy if that is unacceptable.

Store encrypted copies on another device and test access to the decryption keys. A copy on this server, a Docker volume or an untested virtual-machine snapshot is insufficient. Provider-specific encryption and transfer commands must be recorded and tested in the site's handoff.

### 13.2 Create and select a database backup

In the Ubuntu root shell, verify no backup is running with `systemctl is-active ledgeros-backup.service` and the maintenance coordination in [Operations](#pause-backups-for-maintenance). An inactive/unstarted unit is normal before scheduling. This command is the manual online backup procedure; for the initial acceptance rehearsal use the frozen checkpoint in 13.3 instead of taking an unrelated dump. Run only when no other backup is running:

```bash
/srv/ledgeros/ops/backup.sh
```

Expect `Local backup complete:` followed by an exact `.dump` path. A matching `.dump.sha256` checksum file must exist. The script stops on errors and checks archive readability before naming a completed dump. Files without the completed extension are staging files, not completed backups. Readability alone does not prove the database can be restored.

Select the exact path printed by the successful run. Replace the example filename here; do not guess from the newest filename:

```bash
export LEDGEROS_BACKUP_FILE=/srv/ledgeros/backups/REPLACE_WITH_COMPLETED_FILENAME.dump
sha256sum --check "$LEDGEROS_BACKUP_FILE.sha256"
```

Expect `OK`. This variable exists only in the current shell; set it again after reconnecting. Record the backup time, source commit, application image, migration state, checksum and job result. Encrypt and transfer the dump, checksum and recovery set to the approved destination (13.4); verify receipt, decryption and retention there. After moving a dump, the checksum file still names its original path, so compare the recorded digest with `sha256sum` of the moved file.

### 13.3 Capture a recovery checkpoint

A checkpoint pairs a backup with before/after snapshots of table contents and account balances. Matching snapshots show that the books did not change during the backup. They do not prove the original accounting was correct.

Use this procedure for the initial restore rehearsal and before an upgrade. First pause users and integrations, pause the backup timer using [Pause backups for maintenance](#pause-backups-for-maintenance) and wait for any job to finish. Confirm that no other process can write to the database; stop external writers with their owners. Record whether the timer was enabled; on an initial install it should not yet be enabled. Leave `db` running.

Create a new private directory for this checkpoint. Run this once per checkpoint; retain the path it prints:

```bash
umask 077
LEDGEROS_CHECKPOINT_DIR="$(mktemp -d /srv/ledgeros/backups/checkpoint-XXXXXXXX)"
export LEDGEROS_CHECKPOINT_DIR
printf '%s\n' "$LEDGEROS_CHECKPOINT_DIR"
dc stop gateway web
```

Take a snapshot, make the backup, and take a second snapshot. Run each command separately and stop if it fails:

```bash
dc run --rm -T \
  -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro \
  web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/before.json"
/srv/ledgeros/ops/backup.sh
dc run --rm -T \
  -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro \
  web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/after.json"
diff -u "$LEDGEROS_CHECKPOINT_DIR/before.json" "$LEDGEROS_CHECKPOINT_DIR/after.json"
```

Expect no output from `diff`. To inspect the result, run `echo $?` immediately after `diff`: `0` means identical, `1` means differences, and another value means an error. If there are differences or errors, investigate and repeat with a new checkpoint directory. Do not accept the checkpoint as matched.

Set `LEDGEROS_BACKUP_FILE` to the exact completed filename printed by this backup, as described above. Substitute that real filename, verify checksum `OK`, then record its association with this checkpoint:

```bash
export LEDGEROS_BACKUP_FILE=/srv/ledgeros/backups/REPLACE_WITH_COMPLETED_FILENAME.dump
sha256sum --check "$LEDGEROS_BACKUP_FILE.sha256"
printf '%s\n' "$LEDGEROS_BACKUP_FILE" > "$LEDGEROS_CHECKPOINT_DIR/backup-path.txt"
```

Retain the snapshots, selected dump/checksum, source commit, image and migration state together in the recovery set. Snapshot output is confidential accounting data. The snapshot script reads Accounting tables and balances, including inactive accounts and request/audit records; it does not change them.

Keep writes paused during the isolated restore and any upgrade/recovery. In the initial deployment, transfer and verify the exact checkpoint-associated dump in 13.4, then perform 13.5. For a later rehearsal that is ready to end, use `systemctl restart ledgeros.service` to resume containers and synchronize service state; check the application, then resume a previously enabled timer and users only when authorized. Ordinary online backups do not require a write freeze, but they cannot be compared to an unrelated frozen snapshot as proof of identical contents.


### 13.4 Prove encrypted off-host storage and access

**Location:** Ubuntu root, backup host and designated key custodian. **Prerequisites:** exact completed backup/checksum selected, approved destination and key recovery method. The repository's timer does not encrypt or transfer backups. Configure and document the separate approved transfer, retention and alert job; until it is implemented and tested, off-host backup is pending. Never place a plaintext dump or key in shared/cloud-synced folders.

An illustrative manual transfer uses public-key GnuPG encryption and SSH to a protected backup account. This is not a shipped LedgerOS script. The owner must provision the recipient public key, verify its full fingerprint independently, keep private decryption material off the production host where practical, provision a private backup directory and verify the SSH host key. Substitute actual approved values. Run `gpg --list-keys --with-fingerprint` to compare the public key fingerprint, not merely its display name. Do not add an unverified key or use an unreviewed trust override.

On Ubuntu root, after checksum verification of the selected dump, set `BACKUP_RECIPIENT` and `BACKUP_SSH_TARGET` to the approved real values:

```bash
umask 077
BACKUP_RECIPIENT='REPLACE_WITH_VERIFIED_FULL_GPG_FINGERPRINT'
BACKUP_SSH_TARGET='BACKUP_USER@BACKUP_HOST'
# Use a unique staging directory and retain its recorded location.
ENCRYPTED_DIR=$(mktemp -d /srv/ledgeros/backups/transfer-XXXXXXXX)
gpg --recipient "$BACKUP_RECIPIENT" --encrypt \
  --output "$ENCRYPTED_DIR/database.dump.gpg" "$LEDGEROS_BACKUP_FILE"
gpg --recipient "$BACKUP_RECIPIENT" --encrypt \
  --output "$ENCRYPTED_DIR/database.dump.sha256.gpg" "$LEDGEROS_BACKUP_FILE.sha256"
sha256sum "$ENCRYPTED_DIR"/*.gpg
```

Require successful encryption and ciphertext hashes. The backup owner creates a unique protected destination for this run (replace `APPROVED_RUN_DIRECTORY` with the recorded relative path, no spaces or shell metacharacters), then transfer encrypted files only:

```bash
scp "$ENCRYPTED_DIR/database.dump.gpg" \
  "$ENCRYPTED_DIR/database.dump.sha256.gpg" \
  "$BACKUP_SSH_TARGET:APPROVED_RUN_DIRECTORY/"
```

On the backup host verify ciphertext digests against source, timestamp and receipt. The receiving owner must confirm destination access restrictions, retention, and documented decrypt/restore procedure. Protect the matching recovery set, including configurations/secrets and checkpoint snapshots, with the approved encrypted archive method as well. Do not use the sample transfer alone as a complete automated backup system. Do not keep the only recovery key on the server being protected.

For the rehearsal, use a protected recovery environment with authorized decryption access. Retrieve **the encrypted off-host copy**, decrypt it to a new restricted directory (not over the original), and decrypt its matching checksum. Example, after authorized retrieval and `cd` into the protected recovery directory:

```bash
umask 077
gpg --output restored-source.dump --decrypt database.dump.gpg
gpg --output restored-source.dump.sha256 --decrypt database.dump.sha256.gpg
sha256sum restored-source.dump
```

Compare the computed digest with the digest in `restored-source.dump.sha256` (its path may refer to the original server, so do not blindly use `sha256sum -c` on a relocated file). Require exact match. Select that verified recovered dump as `LEDGEROS_BACKUP_FILE` for the isolated drill, preserving the corresponding checkpoint. If checkpoint files/recovery-set encryption is handled by a different approved mechanism, record and test that too. Never move decrypted data into a public location; apply retention-aware cleanup of the drill and plaintext staging only after acceptance. An off-host receipt without successful decrypt and restore is not sufficient.

### 13.5 Restore drill into an isolated project

This rehearsal uses separate containers, networks and database storage. It must not overwrite production. Use the source release, application image, settings and PostgreSQL 16 version matching the selected backup. Never start `gateway` or integrations in the drill; the loopback port is reserved for the real service.

In the Ubuntu root shell on the approved recovery environment, set `LEDGEROS_BACKUP_FILE` to the verified decrypted off-host copy from 13.4. Use the matching release/configuration and protected checkpoint. The recovery environment may be the same host for a logical isolated drill, but must also demonstrate recovery of the off-host backup and the ability to recover on a replacement host; record remaining replacement-host tests as pending. Also set `LEDGEROS_CHECKPOINT_DIR` to its matching checkpoint directory if resuming in a new shell. For example, replace the directory name below with the recorded one:

```bash
export LEDGEROS_BACKUP_FILE=/protected/recovery/REPLACE_WITH_VERIFIED_DECRYPTED_DUMP
export LEDGEROS_CHECKPOINT_DIR=/srv/ledgeros/backups/checkpoint-REPLACE_WITH_RECORDED_NAME
test -r "$LEDGEROS_BACKUP_FILE"
test -r "$LEDGEROS_CHECKPOINT_DIR/before.json"
```

Use the actual verified paths (which may differ from the examples); both readability tests must succeed. The decrypted checksum must already match as in 13.4.

Choose a drill name that has never been used. Check before creating it:

```bash
docker ps -a --filter label=com.docker.compose.project=ledgeros-restore
docker volume ls --filter label=com.docker.compose.project=ledgeros-restore
```

Both lists should contain no entries below their headings. If either has entries, choose a different name, such as `ledgeros-restore-20261201`, and substitute it in both checks and the helper below. Do not delete existing volumes by guessing their purpose.

Define the drill helper and start only its database:

```bash
dr() { /srv/ledgeros/ops/compose.sh --project ledgeros-restore "$@"; }
dr up -d db
dr ps
```

Wait until `dr ps` shows its database healthy. It must be freshly initialized with no existing application schema. Check the exact project name and that its volumes differ from production using `docker volume ls --filter label=com.docker.compose.project=ledgeros-restore` (substitute chosen drill name). The `dr` helper lasts only for this shell; redefine it with the same selected drill name after reconnecting.

Restore the dump and check the application:

```bash
dr exec -T db sh -c \
  'exec pg_restore --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < "$LEDGEROS_BACKUP_FILE"
dr run --rm web python manage.py check
dr run --rm web python manage.py showmigrations
```

Run each separately. The restore must exit successfully without restore errors; application checks must pass and migration status must match the backed-up release. The restore uses the database account provisioned by this fresh environment instead of restoring original ownership/grants. If you introduced separate runtime/migration accounts, reproduce and verify those grants too.

For a frozen checkpoint, compare the restored data with its matching snapshot:

```bash
dr run --rm -T \
  -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro \
  web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/restored.json"
diff -u "$LEDGEROS_CHECKPOINT_DIR/before.json" "$LEDGEROS_CHECKPOINT_DIR/restored.json"
```

Expect no differences and `diff` exit status `0`. Have the accountant also compare recent source references, period states and control balances with the checkpoint records. A routine online backup without matching frozen snapshots needs a separately documented reconciliation to the backup's snapshot time.

The comparisons do not verify login, future sequence-number allocation or accounting correctness. Check login and a new transaction/identity allocation in a separately isolated acceptance environment; do not post trial corrections into live books. Treat all restored data as confidential. When finished:

```bash
dr stop
```

Retain restore logs, exit results, comparisons and accountant acceptance. Stopping the drill preserves its storage; removal requires a separate, deliberate cleanup identifying only that drill's resources.

### 13.6 Schedule local backups and verify the next run

After isolated restore and reconciliation succeed, restart LedgerOS (if stopped for the checkpoint), verify its health and keep real writes disabled until Phase 14:

```bash
systemctl restart ledgeros.service
dc ps
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

Require healthy db/web and trusted health. Test one backup before enabling its schedule:

```bash
systemctl start ledgeros-backup.service
systemctl show ledgeros-backup.service -p Result -p ExecMainStatus
journalctl -u ledgeros-backup.service -n 50 --no-pager
```

Expect `Result=success`, `ExecMainStatus=0`, and `Local backup complete:` followed by a dump filename in the log. The service becomes inactive after finishing; that is normal. If any check fails, resolve it before enabling the timer.

```bash
systemctl enable --now ledgeros-backup.timer
systemctl list-timers ledgeros-backup.timer --all
```

Confirm a next scheduled run is listed. It runs around **02:00 UTC**, with up to five minutes of random delay. Convert this to the site's local time when recording the schedule. If a scheduled run was missed while powered off, the persistent timer runs a catch-up job after startup.

The job prevents overlapping scheduled backups, restricts new file access to root, and has an initial 30-minute timeout. Approve the timeout and frequency for the actual database size and recovery target. The timer creates local dumps only. Configure and monitor encryption and transfer to another device separately; local success does not prove either happened.


Test the approved encrypted transfer job and verify an actual off-host receipt and alert on failure/missed run. Record the responsible operator, expected run frequency/time zone, last verified recovery point and reconciliation evidence.

**Gate 13:** verified checkpoint, encrypted off-host copy and recovered dump, isolated restore/reconciliation, timer and receipt/alert evidence. Return to [Step 14](#14-sign-off-before-live-books).

## Recover the actual service

An actual incident needs the operator and accountant to agree the recovery point and cutover. Use this sequence:

1. Stop integrations and user writes. Pause backup scheduling. Preserve the failing database, volumes and logs for investigation.
2. Select a verified backup and matching image/configuration. Record its timestamp and the transactions that may be missing.
3. Restore into a fresh recovery environment using Phase 13.5. Verify data, migration state, account access and accounting totals before replacing service.
4. On a replacement server, securely recover secrets, certificate and renewal configuration. Restore the shared Caddy configuration and certificates, then configure the host firewall, boot services and backup schedule. Confirm private addressing and DNS. The drill procedure starts only its isolated database and one-off Web checks; a replacement service must complete the normal HTTPS and network validation before cutover.
5. Obtain the designated operator/accountant's cutover approval. Switch the intended DNS/address routing if necessary and verify the recovered service from approved and denied networks.
6. Reconcile source-system submissions after the restored checkpoint. Older request records may omit operations that succeeded later. The accountant must identify missing operations and preserve original identities where appropriate; do not replay all submissions blindly.
7. Reopen access, resume integrations and backup scheduling, and record actual downtime, data loss, reconciliation and follow-up work.

Never restore over the only live database copy or remove volumes as an exploratory fix. For migration from the previous macOS installation, use a verified PostgreSQL 16 logical backup/restore and reconciliation. Do not copy Docker Desktop's virtual-machine files to Ubuntu or load opening balances a second time.

## 14. Sign off before live books

## Phase 14. Complete production acceptance and handoff

**Location:** operator, accountant, network/DNS/cloud and Caddy owners. **Prerequisites:** previous gates reviewed. **Objective:** record actual evidence and obtain approval before accepting real books or production integrations.

### 14.1 Distinguish milestones

| Milestone | Definition |
|---|---|
| Installed | Approved application/configuration, database initialization and local backend running; boot service configured |
| Functionally accessible | Trusted exact-name HTTPS and approved client health/login/logout work |
| Production accepted | Required security, DNS, recovery, accounting, operational and automatic renewal evidence observed or explicitly resolved under documented acceptance policy |

Mark each acceptance row `pending`, `passed`, `blocked`, or `approved exception` with date, operator, evidence and owner. Pending is not passed. The health endpoint checks database connectivity; it does not prove migration correctness, authorization, backups or accounting accuracy. Staging issuance is not renewal, and local health is not production TLS.

| Check | Evidence required | Status / record |
|---|---|---|
| Release and images | Approved commit, base digests, local image/archive/checksum, package list | Pending |
| DNS and access | Actual LAN/VPN resolver returns assigned private IPv4, no unintended IPv6, no hosts override for final DNS evidence | Pending |
| Public delegation and IAM | Correct NS/SOA/CNAME; approved project/role/credential scope and recovery | Pending |
| Staging issuance/cleanup | Exact SAN, staging issuer, serial/dates, logs, cleanup | Pending |
| Production HTTPS | Normal client trust, exact SAN, production issuer and expiry, no exceptions | Pending |
| Automatic renewal | Route A or B from 9.4; observed old/new serial/validity, renewal log and cleanup | Pending |
| Network security | 443 reachable only approved sources; denied paths and blocked ports; no unintended IPv6/NAT/tunnel/direct route before and after restart | Pending |
| Runtime configuration | Named Django settings checks; effective host/healthcheck/Nginx/Caddy configuration; preflight | Pending |
| Browser workflow | Login, Admin CSS, logout, authorized protected save and secure cookies in separate staging | Pending |
| Proxy headers | No redirect loop; header handling end-to-end and configuration reviewed | Pending |
| Persistence | Isolated staging records survive container recreation and Docker restart | Pending |
| Reboot | Restore services and restrictions within RTO, disk unlock documented | Pending |
| Backup scheduling | Successful local timer, encrypted off-host receipts and missing-run alerts | Pending |
| Restore/reconciliation | Actual separately restored off-host backup, matching checkpoint and accountant reconciliation; RPO/RTO confirmed | Pending |
| Integration (if used) | In staging, authorized client, permitted operations and same-operation-key retry with unchanged payload/fresh nonce produces intended single result | Pending / N/A |
| Accounting/application limitations | Chart, periods, currency, cutover and reconciliation; PRD limitations and DB privilege/API authorization review | Pending |

For a pending test, record owner, next action and required evidence. Do not use an exception to relabel a missing test as passed. In particular, the baseline requires observed automatic renewal before production acceptance; alternative timing/policy requires explicit owner decision, documented risk and follow-up. Resolve all blocking items before entering real books. Only the authorized owner can approve an exception.

### 14.2 Sign off and retain handoff record


Complete this record and store it with protected operational documentation. Keep credentials in the approved secret store; record where authorized operators can recover them, not the secret values themselves.

| Record | Required details |
|---|---|
| Ownership | Primary/backup operators, server administrators, accounting approver and escalation contacts |
| Server | Ubuntu/kernel/Docker/Caddy versions, DNS module version, architecture and storage paths |
| Release | Source commit, application image/tag and checksum, base-image digests, package inventory |
| Configuration | `/srv/ledgeros` layout, `ledgeros-server` project, ownership and protected recovery-set location |
| Network | Private address, DNS resolver, approved/denied networks, VPN paths, upstream and host restrictions, test evidence |
| Certificate | Issuer, exact hostname/SAN, expiry, public CNAME and delegated zone/project, zone and Caddy owners, and tested renewal/trust procedure |
| Startup | Service names, mount/network dependencies, disk-unlock procedure and timed reboot results |
| Backups | Local timer/time zone, encryption/transfer jobs, remote destination, retention, alerts and latest receipts |
| Recovery | Acceptable loss/downtime, selected backup/checkpoint, last restore comparison and accountant approval |
| Acceptance | Each validation check, date, result, evidence, operator and unresolved items |

The readable runbook and repository checks do not certify an actual Ubuntu installation. Record outstanding application limitations from the PRD and the owner's decision about them.

**Gate 14:** owner and accountant sign/date the actual acceptance record or explicitly document blockers/approved exceptions. Release to real accounting only when the owner authorizes it. Store the handoff and evidence securely; transition to Operations.

## Deployment progress record

Use this record as the resumable checkpoint log. Save actual evidence privately, not credentials. An initial installation is not a pass until observed. The installation guide tells you the next step after each checkpoint.

| Step | Status | Date/operator/evidence/blocker |
|---|---|---|
| 1 Plan | Pending | |
| 2 Ubuntu/Docker | Pending | |
| 3 Generated configuration | Pending | |
| 4 Internal DNS and network | Pending | |
| 5 Public delegation and IAM | Pending | |
| 6 Caddy preparation | Pending | |
| 7 Local backend | Pending | |
| 8 Boot services | Pending | |
| 9 Staging issuance | Pending | |
| 10 Production HTTPS | Pending | |
| 11 Approved clients | Pending | |
| 12 Denied paths and restart | Pending | |
| 13 Backup/restore | Pending | |
| 14 Acceptance/handoff | Pending | |


## Upgrade an existing installation

**Source-event upgrade (#34):** Stop integration traffic and all old application workers before applying `0014_sync_event_identity`; do not mix old and new workers. The migration preserves shared source identity and infers the original client owner and journal link only where successful request history is consistent. Historical journals, audit logs and request responses remain unchanged. Unambiguous event responses receive the correct processing status; missing history, conflicting clients/content/results, or multiple journals leave the event marked for review. In Admin, inspect **Sync event records** with **Requires review: Yes** before resuming affected integrations. These events reject retries (including their original key) and historical payment linking. Review source evidence, every linked request and journal, and any reversals; resolution requires a separately reviewed service-backed correction. Do not clear the flag, change ownership, delete journals, or resubmit under a new source identity merely to bypass the review. This release does not provide automatic repair or a review-resolution write action. Downgrading after new traffic requires a reviewed recovery plan because the old source-level operation-key uniqueness constraint may no longer hold across different clients.

**Nonce-protection upgrade (#32):** Migration `0013_api_request_nonce` introduces independent 15-minute reservations, preserves recent successful-request nonces, and removes permanent nonce uniqueness from request history. For an existing integration deployment, stop all old application workers and prevent integration traffic, then allow more than 10 minutes after the last old-worker request before resuming traffic on the migrated version. This expires potentially future-dated signed reads and failed requests that older versions never recorded. Run the normal backup/migration/verification procedure; do not run old and new workers together. Clients must generate a fresh nonce for every attempt, including retries. Accounting transactions must not enclose request authentication (`ATOMIC_REQUESTS` remains disabled).

Schedule expired-reservation cleanup with the existing operations scheduler, for example hourly, using the approved deployment directory and environment:

```bash
dc run --rm web python manage.py purge_api_nonces
```

Cleanup removes only expired reservations and reports a count; it does not remove successful request records or accounting history. Without cleanup, expired rows remain until reused and storage can grow. Schema rollback after new traffic needs a reviewed recovery plan: restoring the old permanent nonce constraint can fail when a nonce was legitimately reused after expiration. Never delete accounting/request history merely to make a downgrade succeed.


This task retains books and the existing hostname. Use the target release containing `deploy/ubuntu/prepare_upgrade.py`. That tool is introduced with this runbook revision and is **not in `v0.2.0-alpha`**. Do not substitute these commands into an older checkout. Keep published tags immutable. A documentation update does not update installed files.

Supported starting point: the packaged PostgreSQL 16 / Nginx loopback gateway / host Caddy deployment, including the older package without `ops/hostname`. An old Nginx installation that itself terminates TLS requires a separately rehearsed migration; it is not silently converted by this task. PostgreSQL major-version upgrades are also separate migrations.

### Inspect before taking downtime

On Ubuntu root in an interactive Bash shell, use this temporary alias for the installed Compose executable. It works before legacy helper adoption; no copied function implementation is required:

```bash
alias dc='/srv/ledgeros/ops/compose.sh'
git -C /srv/ledgeros/release status --short
git -C /srv/ledgeros/release log -1 --format='%H %D'
dc ps
dc images
systemctl cat ledgeros.service ledgeros-backup.service ledgeros-backup.timer
systemctl show ledgeros.service -p FragmentPath -p DropInPaths
grep -E '^(LEDGEROS_APP_IMAGE|POSTGRES_IMAGE|PYTHON_IMAGE|NGINX_IMAGE|GUNICORN_VERSION)=' /srv/ledgeros/ops/runtime.env
python3 /srv/ledgeros/ops/preflight.py --help
```

Record the source commit, actual running image IDs, installed-script capabilities, unit locations and overrides. The checkout commit alone does not identify the running image or installed files. Stop on a dirty checkout. Do not discard changes. Read the first line of `/etc/caddy/sites/ledgeros.caddy` and compare the actual site with your records. If `ops/hostname` exists, its value must agree. Missing hostname or older preflight flags identify the legacy branch below, not permission to create a marker file by hand.

If an upgrade has already begun, record which migrations ran and which image/configuration is active before continuing. A checkpoint taken now is not a pre-upgrade checkpoint. Recover the original saved state and tested migration plan; if those cannot be identified, stop in the current maintenance state and choose a reviewed recovery plan. Do not reverse migrations or call fresh initialization to resolve uncertainty.

Test the target release and its migrations in an isolated copy first. Set the actual target revision, current application image tag and current hostname. Replace all examples with recorded values:

```bash
TARGET_REVISION='REPLACE_WITH_APPROVED_TARGET'
OLD_IMAGE='REPLACE_WITH_CURRENT_IMAGE_TAG'
APP_HOST='ledgeros.example.net'
SERVER_IP='192.168.50.20'
```

Keep the rollback image in protected storage, not just the daemon cache. Create a protected maintenance directory and record its path:

```bash
umask 077
UPGRADE_SAVED=$(mktemp -d /srv/ledgeros/backups/upgrade-XXXXXXXX)
printf '%s\n' "$UPGRADE_SAVED"
git -C /srv/ledgeros/release rev-parse HEAD > "$UPGRADE_SAVED/source-before.txt"
docker image save --output "$UPGRADE_SAVED/application-before.tar" "$OLD_IMAGE"
sha256sum "$UPGRADE_SAVED/application-before.tar" > "$UPGRADE_SAVED/application-before.tar.sha256"
cp -a /srv/ledgeros/ops "$UPGRADE_SAVED/ops"
systemctl cat ledgeros.service ledgeros-backup.service ledgeros-backup.timer > "$UPGRADE_SAVED/units-effective.txt"
```

Copy the actual unit files and drop-in directories reported above into the protected recovery set, retaining their original paths. Do not treat `systemctl cat` output as a unit file that can be installed. Include source, image, settings, integration registry and units in off-host recovery material. See the backup procedure within this runbook for encrypted transfer.

### Freeze writes and capture the checkpoint

Arrange downtime. Suspend integrations and other database writers with their owners. Use an owner-controlled access restriction that allows only the maintenance operator to reach LedgerOS while verification runs; keep that restriction after containers restart. The application has no built-in maintenance/read-only switch. On a shared proxy, apply any temporary site restriction through the infrastructure owner without affecting other sites. Do not rely on a notice to users as a technical write lock.

Record the prior timer and application service state:

```bash
systemctl is-enabled ledgeros-backup.timer
systemctl is-enabled ledgeros.service
systemctl stop ledgeros-backup.timer
systemctl is-active ledgeros-backup.service
```

`inactive` is expected for an idle backup service (nonzero exit is normal here). Wait if active/activating; investigate if failed. After it finishes:

```bash
systemctl stop ledgeros.service
dc stop gateway web
dc up -d --wait db
```

Complete [Capture a recovery checkpoint](#133-capture-a-recovery-checkpoint) below, including before/after snapshots, verified backup and its recorded path. Keep db running and gateway/web stopped. Do not restart Docker or reboot during this phase; existing container restart policies can otherwise reopen the app. Retain the selected checkpoint path as `LEDGEROS_CHECKPOINT_DIR` and the dump as `LEDGEROS_BACKUP_FILE` in the maintenance record.

### Prepare the target files without replacing live configuration

```bash
git -C /srv/ledgeros/release fetch --tags origin
git -C /srv/ledgeros/release checkout "$TARGET_REVISION"
git -C /srv/ledgeros/release rev-parse HEAD
test -f /srv/ledgeros/release/deploy/ubuntu/prepare_upgrade.py
```

Require the approved target commit and a successful file check. For an installation with a canonical hostname:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/prepare_upgrade.py
```

For a legacy installation **without** `ops/hostname`, use this instead, with the verified existing hostname:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/prepare_upgrade.py --hostname "$APP_HOST"
```

The tool copies the existing credentials, integration registry and `operator-site.env` (when present) into a private candidate and renders the target release's scripts, templates and units. It does not change live files, database, services or Caddy. It rejects unsupported old TLS configuration and a hostname change. Local edits to generated settings/scripts are **not automatically merged**. Operator settings are preserved byte-for-byte; a legacy installation receives a template with pending values and must complete [helper adoption](#adopt-packaged-operator-helpers) in the candidate before promotion.

Set `CANDIDATE` to the exact printed directory, then review differences locally:

```bash
CANDIDATE='/srv/ledgeros/upgrade-candidate-REPLACE_WITH_PRINTED_NAME'
diff -qr /srv/ledgeros/ops "$CANDIDATE/ops"
cmp /srv/ledgeros/ops/runtime.env "$CANDIDATE/ops/runtime.env"
cmp /srv/ledgeros/ops/api_clients.yml "$CANDIDATE/ops/api_clients.yml"
```

`diff` exit 1 means differences for review; read errors are blockers. `cmp` must be silent with exit 0. Inspect changed non-secret files individually with `diff -u`. Compare old release templates to installed files to distinguish local edits from release changes. Merge required local settings into the candidate, including proxy customizations, resource limits and unit settings; retain the target release's required hostname directives and compatible validator pair. If the old source cannot explain a customization, resolve it before promotion. Do not paste runtime secrets into a diff or issue.

Set a new unique `LEDGEROS_APP_IMAGE` tag in `CANDIDATE/ops/runtime.env`, leaving database credentials and other secrets unchanged. Do not change PostgreSQL major version. Use the image review/pinning instructions in this runbook for approved base changes.

```bash
nano "$CANDIDATE/ops/runtime.env"
python3 "$CANDIDATE/ops/preflight.py" --config-only
diff -u /etc/caddy/sites/ledgeros.caddy "$CANDIDATE/ops/ledgeros.caddy"
```

Require configuration checks passed. An unchanged Caddy fragment needs no activation. If there are intended infrastructure changes, coordinate the candidate/activation procedure in the infrastructure module. Never overwrite an unrelated or customized live proxy configuration to make a byte comparison pass.

### Adopt packaged operator helpers

Use a reviewed release containing the operator helpers. Earlier releases, including `v0.2.0-alpha`, do not supply them. A checkout update alone changes neither installed helpers nor files under `/root`.

For a current installation with `ops/hostname` that is missing only these helper files, run the reviewed release's setup:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py
HELPER_OPS=/srv/ledgeros/ops
```

Setup installs absent files and preserves existing files. If installed helper code already exists, use the upgrade candidate process to update it. For legacy installations missing `ops/hostname`, use the upgrade preparation command with the verified existing hostname. Do not use setup reruns to replace customized scripts.

For upgrade candidates only, before promotion select the exact candidate path printed by upgrade preparation. Skip this assignment when adding missing helpers with setup:

```bash
HELPER_OPS="$CANDIDATE/ops"
```

For either path, edit the selected settings file:

```bash
nano "$HELPER_OPS/operator-site.env"
```

Review `/root/ledgeros-site.sh` and `/root/ledgeros-infrastructure.sh` as text in a local editor. Do not execute/source them to extract values. Transfer only approved literal settings into `operator-site.env`: `SERVER_IP`, `PARENT_DOMAIN`, `DNS_ZONE`, `ACME_DNS_TARGET`, `ACME_EMAIL`, `GCP_PROJECT`, and `ASSIGNED_NS`. Keep unknown custom functions in the original files for separate review; do not discard them or copy executable code into the settings file. Preserve any existing configured settings, and resolve disagreements explicitly. Never copy credentials. Do not copy `APP_HOST` or `CHALLENGE_NAME`; compare the old hostname with the candidate's `hostname` file and stop on a mismatch. Review the `CADDY_*` paths/user for custom proxy layouts.

```bash
python3 "$HELPER_OPS/operator_config.py" --require SERVER_IP
bash -n "$HELPER_OPS/operator-application.sh"
bash -n "$HELPER_OPS/operator-infrastructure.sh"
```

Require the expected non-secret values and zero exit status. Pending project/nameserver settings are permitted until the infrastructure step requires them. Preserve the original `/root` files unchanged through verification and rollback; do not source them in the new shell. **Candidate path:** return to [Promote, build and migrate](#promote-build-and-migrate) now; do not load the live helpers before promotion. **Setup-only path:** start a new root shell and load the following now. These are also the reconnect commands after promotion:

```bash
. /srv/ledgeros/ops/operator-application.sh
ledgeros_require SERVER_IP
. /srv/ledgeros/ops/operator-infrastructure.sh
```

Then follow the applicable candidate/live infrastructure validation step. Adoption does not create a Caddy candidate tree or activate Caddy. Keep the old files as rollback references until acceptance; update any local automation that sources them after reviewing its custom behavior. Rollback restores the prior `ops` directory and requires a new shell loading that release's helpers (or the retained legacy helper for a legacy release).

### Promote, build and migrate

Check gateway/web remain stopped. The saved recovery set and candidate must exist. Move the old directory aside and the candidate into place; neither move deletes the saved settings:

```bash
cd /root
mv /srv/ledgeros/ops "$UPGRADE_SAVED/ops-at-promotion"
mv "$CANDIDATE/ops" /srv/ledgeros/ops
unalias dc 2>/dev/null || true
. /srv/ledgeros/ops/operator-application.sh
ledgeros_require SERVER_IP
dc config --quiet
python3 /srv/ledgeros/ops/preflight.py
dc build web
dc run --rm --no-deps web pip freeze
```

If interrupted between the moves, restore `ops-at-promotion` to `/srv/ledgeros/ops` before doing anything else. If interrupted after promotion, inspect actual paths and resume from the recorded checkpoint; do not run the moves twice. Configuration files contain absolute production paths; never start the candidate Compose stack before promotion.

Update the actual installed application/backup units from the reviewed candidate versions. For the standard `/etc/systemd/system` layout:

```bash
install -m 0644 /srv/ledgeros/ops/systemd/ledgeros.service /etc/systemd/system/ledgeros.service
install -m 0644 /srv/ledgeros/ops/systemd/ledgeros-backup.service /etc/systemd/system/ledgeros-backup.service
install -m 0644 /srv/ledgeros/ops/systemd/ledgeros-backup.timer /etc/systemd/system/ledgeros-backup.timer
systemd-analyze verify /etc/systemd/system/ledgeros.service /etc/systemd/system/ledgeros-backup.service /etc/systemd/system/ledgeros-backup.timer
systemctl daemon-reload
```

Review retained drop-ins because they may override the new files. For nonstandard unit locations, use the inspected actual paths with the owner; do not create competing unit definitions. Stop on a failed build or unit/configuration check.

```bash
dc run --rm web python manage.py check
dc run --rm web python manage.py check --deploy
dc run --rm web python manage.py makemigrations --check --dry-run
dc run --rm web python manage.py migrate --plan
```

The migration plan must match the tested release. Review security warnings; the baseline host-only HSTS policy can produce `security.W005`/`security.W021`. When the reviewed plan is approved:

```bash
dc run --rm web python manage.py migrate
dc run --rm web python manage.py showmigrations
dc run --rm web python manage.py collectstatic --noinput
dc up -d --no-build --pull never --force-recreate --wait web
dc run --rm --no-deps gateway nginx -t
dc up -d --no-build --pull never --force-recreate gateway
```

Expect successful migration/collection, healthy web and a successful Nginx configuration test. The entrypoint notice about a read-only default.conf is informational when `nginx -t` succeeds. Do not create a new superuser during an upgrade. Archive the new built image/package inventory and record its association with the source commit.

### Verify the upgraded service and reconcile

Keep the maintenance access restriction and integrations paused. Set `APP_HOST` and `SERVER_IP` again from recorded values if reconnected. Run:

```bash
dc ps
dc port gateway 8080
python3 /srv/ledgeros/ops/preflight.py --running --imported-site /etc/caddy/sites/ledgeros.caddy
set -o pipefail
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json --imported-site /etc/caddy/sites/ledgeros.caddy
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" "https://$APP_HOST/api/v1/health/"
```

Expect healthy db/web, running gateway, `127.0.0.1:18080`, successful preflight/configuration checks and health `ok` with certificate validation. A customized Caddy admin endpoint requires the recorded equivalent address. These are verification commands; they do not reload Caddy.

From an authorized maintenance client, use normal DNS:

```bash
APP_HOST='ledgeros.example.net'
dig +short A "$APP_HOST"
dig +short AAAA "$APP_HOST"
curl --fail --show-error "https://$APP_HOST/api/v1/health/"
curl --fail --head "https://$APP_HOST/admin/login/"
curl --fail --head "https://$APP_HOST/static/admin/css/base.css"
curl --fail --show-error -H 'X-Forwarded-Proto: http' "https://$APP_HOST/api/v1/health/"
```

Expect approved private address, no unintended IPv6, both health responses `ok`, and HTTP 200 for login/CSS. Verify browser trust, styled login and logout using the existing admin. Do not post trial accounting entries into production. Perform the [host-listener and independent-network checks](#121-test-host-listeners-and-independent-network-paths) in this document before releasing maintenance access.

On the server, set the recorded checkpoint directory and capture the post-upgrade state:

```bash
test -r "$LEDGEROS_CHECKPOINT_DIR/after.json"
umask 077
dc run --rm -T -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro \
  web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/post-upgrade.json"
diff -u "$LEDGEROS_CHECKPOINT_DIR/after.json" "$LEDGEROS_CHECKPOINT_DIR/post-upgrade.json"
```

For a release with no intended data/model changes, require identical snapshots (exit 0). For reviewed migrations that change the snapshot representation or data, use the release-specific reconciliation tested in staging: explain every difference and compare control balances, period state and source references with the accounting owner. Do not discard or overwrite the original checkpoint. Any unexplained difference blocks resumption.

| Change | Additional restart evidence |
|---|---|
| Application-only, unchanged host/runtime/startup | App recreation and service-state synchronization below; no routine Docker restart or host reboot |
| Application unit, mounts or startup dependencies | Exercise affected unit and its recovery; reboot rehearsal when boot behavior changes |
| Docker, kernel, host networking or restart policy | Planned Docker/host restart tests with shared-workload owners and console recovery |
| Caddy binary, environment, credentials, name or route | Infrastructure change procedure and relevant TLS/renewal checks |

The restart tests and prerequisites are [in this runbook](#phase-12-test-denied-paths-and-restart-recovery). After checks and reconciliation pass, synchronize the service while maintenance access remains restricted:

```bash
systemctl start ledgeros.service
dc ps
python3 /srv/ledgeros/ops/preflight.py --running --imported-site /etc/caddy/sites/ledgeros.caddy
curl --fail --show-error "https://$APP_HOST/api/v1/health/"
```

The service was stopped earlier; `start` now registers the running stack with systemd. Reopen normal approved access only with owner approval, then verify approved LAN/VPN and denied paths again. Resume integrations and a previously enabled backup timer with `systemctl start ledgeros-backup.timer`; confirm its next run with `systemctl list-timers ledgeros-backup.timer --all`. Do not enable a timer that was previously disabled. Retain evidence and the recovery set.

### Roll back an application release

Keep access restricted and writers paused. First identify whether any migration ran. A failed migration may have partially applied changes; failure does not prove the database is unchanged.

**Before migrations, or tested schema-compatible rollback:** stop the service/gateway/web, load the retained old image, restore the saved old source and installed ops as a complete set, and restore the saved actual unit files/drop-ins. Set the following variables from the maintenance record, not examples:

```bash
systemctl stop ledgeros.service
dc stop gateway web
docker image load --input "$UPGRADE_SAVED/application-before.tar"
git -C /srv/ledgeros/release checkout "$(cat "$UPGRADE_SAVED/source-before.txt")"
mv /srv/ledgeros/ops "$UPGRADE_SAVED/failed-ops"
cp -a "$UPGRADE_SAVED/ops" /srv/ledgeros/ops
```

Use a fresh `failed-ops` destination if an earlier attempt exists. Restore the actual units and overrides from their recorded paths, verify them and run `systemctl daemon-reload`. Restore only any LedgerOS proxy changes through the infrastructure owner, preserving unrelated sites. The saved ops contains the old image tag/credentials; verify that image is loaded. Do not run new migrations:

```bash
dc up -d --no-build --pull never --force-recreate --wait web
dc run --rm --no-deps gateway nginx -t
dc up -d --no-build --pull never --force-recreate gateway
dc ps
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" "https://$APP_HOST/api/v1/health/"
```

Run checks supported by the restored tooling (older preflight may not support `--running`), repeat client/network checks and checkpoint reconciliation, then start the restored application unit and verify service/HTTPS before resuming. A source checkout that already differed from the old image at the start is not a reproducible rollback source; resolve that discrepancy during inspection.

**Schema-incompatible or uncertain rollback:** preserve the failed database. Follow [Recover the actual service](#recover-the-actual-service) in this document, restoring the verified pre-upgrade dump into separate storage with matching old image/configuration. Do not reverse live migrations or mount an older PostgreSQL major version over the current volume. Reconcile activity since the backup before cutover. If a concrete release-specific cutover cannot be rehearsed, the upgrade is blocked before it begins.

## Reinstall the application and discard its books

Use this task only when the owner explicitly chooses to discard the current LedgerOS database. This is not upgrade or recovery. Keep DNS, Caddy, its service environment, credentials, account/certificate storage and unrelated workloads. Keep the hostname and loopback backend address. The application will be unavailable during replacement.

### Inventory and stop the old installation

On Ubuntu root, inspect the actual resources before deleting anything:

```bash
. /srv/ledgeros/ops/operator-application.sh
dc ps -a
docker volume ls --filter label=com.docker.compose.project=ledgeros-server
docker inspect ledgeros-server-db-1 --format '{{json .Mounts}}'
docker inspect ledgeros-server-web-1 --format '{{json .Mounts}}'
docker inspect ledgeros-server-gateway-1 --format '{{json .Mounts}}'
systemctl list-unit-files 'ledgeros*'
systemctl show ledgeros.service ledgeros-backup.service ledgeros-backup.timer -p FragmentPath -p DropInPaths
systemctl cat ledgeros.service ledgeros-backup.service ledgeros-backup.timer
git -C /srv/ledgeros/release status --short
head -n 1 /etc/caddy/sites/ledgeros.caddy
```

This reset covers the standard project and its two volumes, `ledgeros-server_postgres_data` and `ledgeros-server_staticfiles`, with application units under `/etc/systemd/system`. If names, mounts, unit locations or additional volume dependencies differ, identify them and adapt the ownership list before proceeding. Do not delete a host database bind mount or an unrelated volume by guessing. No pending source changes may be discarded. Inspect service drop-ins and save their original paths; retire only identified LedgerOS application/backup overrides and reapply necessary host-specific settings to the new units after review. A `ledgeros-acme-staging` unit belongs to infrastructure, not this reset.

Pause integrations and restrict site access to maintenance operators until the new installation passes acceptance. Record the existing hostname/private IP and functioning infrastructure details. Disable the backup timer and check for an in-progress backup:

```bash
systemctl disable --now ledgeros-backup.timer
systemctl is-active ledgeros-backup.service
```

Expect `inactive`; wait for active/activating to finish. Investigate a failed backup separately. Stop the application, then delete **this project's volumes**:

```bash
cd /root
systemctl disable --now ledgeros.service
/srv/ledgeros/ops/compose.sh down --volumes
docker volume ls --filter label=com.docker.compose.project=ledgeros-server
```

Require no remaining volume entries below the headings. Do not proceed with a reused database volume: freshly generated credentials will not change its PostgreSQL account password. Do not use Docker-wide prune commands.

### Retire old files and generate a fresh installation

Create a protected record; save application unit files and any identified overrides there before moving them out of their active paths. These files can contain secrets. For the standard layout with no drop-ins:

```bash
umask 077
RETIRED=$(mktemp -d /root/ledgeros-retired-XXXXXXXX)
printf '%s\n' "$RETIRED"
mv /srv/ledgeros/ops "$RETIRED/ops"
mv /etc/systemd/system/ledgeros.service "$RETIRED/ledgeros.service"
mv /etc/systemd/system/ledgeros-backup.service "$RETIRED/ledgeros-backup.service"
mv /etc/systemd/system/ledgeros-backup.timer "$RETIRED/ledgeros-backup.timer"
if [ -f /root/ledgeros-site.sh ]; then
  mv /root/ledgeros-site.sh "$RETIRED/ledgeros-site.sh"
fi
systemctl daemon-reload
```

Do not run these moves twice. If interrupted, inspect the recorded retired directory and active paths before resuming. Preserve existing backups as historical data; do not automatically restore them. Preserve the retired `ops/operator-site.env` for review and copy its approved settings into the fresh installation before reusing infrastructure; the shared Caddy files and credentials remain separate. Retire stale application candidate directories outside live Caddy imports only after identifying them; an existing `/etc/ledgeros-candidate` must not be blindly overwritten or activated.

Use the existing clean checkout instead of cloning over it. Select the approved fresh-install release and actual existing hostname:

```bash
git -C /srv/ledgeros/release fetch --tags origin
git -C /srv/ledgeros/release checkout APPROVED_COMMIT_OR_TAG
git -C /srv/ledgeros/release rev-parse HEAD
APP_HOST='ledgeros.example.net'
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --hostname "$APP_HOST"
cat /srv/ledgeros/ops/hostname
diff -u /etc/caddy/sites/ledgeros.caddy /srv/ledgeros/ops/ledgeros.caddy
python3 /srv/ledgeros/ops/preflight.py --imported-site /etc/caddy/sites/ledgeros.caddy
```

Require the intended hostname, no unexpected proxy differences and preflight passed. A proxy difference needs review and preservation of required site customizations; do not overwrite working infrastructure just to silence the check. Fresh setup creates new database/application/integration secrets. Existing integrations must be deliberately reconfigured before resumption.

Continue in this same runbook at [Create the application shell helper](#create-the-application-shell-helper), then review image settings and use the **existing infrastructure** branch. Complete empty-database initialization, new admin creation, boot units, client/network checks, backup/restore and acceptance. The old disabled timer is not evidence that the new backup schedule is ready. Reuse verified DNS/TLS evidence where applicable; do not reissue certificates simply because the database was reset.

## Change the application hostname

**Where:** Ubuntu root, Caddy/DNS and accounting owners. Use this task only to change the DNS name of an otherwise current installation. For an older installation missing `ops/hostname`, use the legacy branch of [Upgrade](#upgrade-an-existing-installation) first, retaining the current name. It is not a fresh setup. A pre-Caddy installation terminating TLS in Nginx needs a separate migration. The current repository procedure is the basis; confirm your selected release implements these options. Keep the same database project and volumes.

### Prepare the recovery point

Record old name, release, DNS, proxy and client URLs. Arrange a maintenance window and pause users, integrations and scheduled backups. Load `. /srv/ledgeros/ops/operator-application.sh` first. If it is absent, complete [helper adoption](#adopt-packaged-operator-helpers) before this hostname-change task. [Capture a frozen recovery checkpoint](#133-capture-a-recovery-checkpoint). Keep `db` running, `web` and `gateway` stopped. Select the approved release containing the Issue #52 installer. Save the current files before adoption:

```bash
SAVED=$(mktemp -d /srv/ledgeros/backups/hostname-XXXXXXXX)
printf '%s\n' "${SAVED:?}"
cp -a /srv/ledgeros/ops "$SAVED/ops"
cp -a /etc/caddy/sites/ledgeros.caddy "$SAVED/imported.caddy"
```

Keep the printed path private and record it. If no imported file exists, omit that copy and record absence; for a different shared import path substitute the real path throughout. Confirm the saved files/directories exist. Preserve the old service unit and shared Caddy config, DNS/environment changes and current image/release for rollback in the protected recovery set.

### Adopt the current verification tools and name

Setup preserves installed scripts. Here, **stock scripts** are the unmodified Python program files supplied by a release. Site-specific values such as the hostname and IP address are configuration, not edits to those scripts. Compare the installed scripts with the selected release and review the changes. A difference from the new release may be a normal release change; it does not by itself prove local customization. If available, compare installed scripts with the currently installed release to identify local code edits. If a script is missing, compare against the selected source; merge any local code edits before installing. `diff` exit 1 means differences; an unreadable file is not a successful review.

```bash
TEMPLATES=/srv/ledgeros/release/deploy/ubuntu/templates
diff -u /srv/ledgeros/ops/deployment_config.py "$TEMPLATES/deployment_config.py"
diff -u /srv/ledgeros/ops/preflight.py "$TEMPLATES/preflight.py"
```

Once you have reviewed the release files and merged any needed local code edits, install the pair together:

```bash
install -m 0644 "$TEMPLATES/deployment_config.py" /srv/ledgeros/ops/deployment_config.py
install -m 0700 "$TEMPLATES/preflight.py" /srv/ledgeros/ops/preflight.py
```

For an existing boot unit, inspect `systemctl cat ledgeros.service` and find the installed ops copy with `find /srv/ledgeros/ops -name ledgeros.service -print`. Review both against the approved template. In the `[Service]` section of each real installed unit, merge `ExecStartPre=/usr/bin/python3 /srv/ledgeros/ops/preflight.py --config-only` if not already present; preserve local settings. Edit each actual path with Nano, verify `systemd-analyze verify /etc/systemd/system/ledgeros.service` and `systemctl daemon-reload`. Docker restart policies and Caddy may start independently; maintain the coordinated maintenance window.

Verify the proposed DNS name **before** changing the installation. For adoption enter the working, manually corrected name. For a rename keep the old records available for rollback. Use the [internal DNS](#phase-4-configure-internal-dns-and-network-access) and [public delegation](dns-and-certificates.md#phase-5-establish-public-certificate-validation-and-authorize-caddy) procedures to prepare the approved records. The normal helper reads the old name or fails on a legacy installation. Use the following independent variables for these checks, substituting your actual worksheet values.

```bash
PROPOSED_HOST=ledgeros.example.net
PROPOSED_TARGET=ledgeros.acme.example.net
dig @8.8.8.8 +short CNAME "_acme-challenge.${PROPOSED_HOST:?}"
```

Require the exact proposed target with its final dot. From approved LAN and VPN clients set the same proposed name in each terminal and check internal resolution.

```bash
PROPOSED_HOST=ledgeros.example.net
dig +short A "${PROPOSED_HOST:?}"
dig +short AAAA "${PROPOSED_HOST:?}"
```

Require the approved private IPv4 and no unintended IPv6 answer. Stop on any mismatch. Back in the original Ubuntu root shell, confirm the selected name and target, then run the installer once.

```bash
printf '%s\n' "${PROPOSED_HOST:?}" "${PROPOSED_TARGET:?}"
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --change-hostname "${PROPOSED_HOST:?}"
APP_HOST=$(cat /srv/ledgeros/ops/hostname)
printf '%s\n' "$APP_HOST"
cmp "$SAVED/ops/runtime.env" /srv/ledgeros/ops/runtime.env
python3 /srv/ledgeros/ops/preflight.py
```

Require the selected name, silent `cmp` and `Preflight passed`. The installer reports changed directives, backs up hostname files, and preserves unrelated settings. If interrupted, rerun with the same intended name before starting services. For ambiguous local edits, compare the named file with the reviewed release template and resolve the specific directive; do not manually substitute the hostname across all files. Preserve the original recovery copy. If the existing environment lacks new files such as the staging fragment, review the new installer output and preflight rather than assuming the old config is complete.

### Activate and verify the reviewed change

Review the approved DNS parameters in `ops/operator-site.env`, then load the installed [infrastructure helper](dns-and-certificates.md#infrastructure-shell-inputs). The hostname and challenge owner are derived from `ops/hostname`. Confirm the newly derived challenge owner and target before proceeding.

```bash
. /srv/ledgeros/ops/operator-infrastructure.sh
test "$APP_HOST" = "${PROPOSED_HOST,,}"
test "$ACME_DNS_TARGET" = "${PROPOSED_TARGET:?}"
dig @8.8.8.8 +short CNAME "$CHALLENGE_NAME"
```

Require both tests to exit zero and the same CNAME as above. Follow [Caddy preparation](dns-and-certificates.md#phase-6-prepare-the-shared-host-caddy-service) to review the project, target and `ACME_EMAIL` and validate the separate candidate tree. Preserve the live site until Step 10. Recreate web before gateway:

```bash
dc up -d --no-deps --no-build --pull never --force-recreate --wait web
dc run --rm --no-deps gateway nginx -t
dc up -d --no-deps --no-build --pull never --force-recreate --wait gateway
python3 /srv/ledgeros/ops/preflight.py --running \
  --imported-site /etc/ledgeros-candidate/sites/ledgeros.caddy
```

Require healthy web, successful Nginx test and `Preflight passed`. If changing the name or credential, coordinate the isolated [staging issuance test](dns-and-certificates.md#phase-9-test-dns-authorization-in-isolated-caddy-staging) with fresh isolated test storage, preserving old evidence and avoiding concurrent challenge writers. Follow [production activation](#10-activate-trusted-https) for the reviewed reload/restart. Verify trusted HTTPS, browser login, assets, actual DNS, approved/denied access and accounting checkpoint. Update integration URLs, bookmarks and monitoring; retire old DNS only with owner approval after cutover. Resume writes and backups only when the operator/accounting owner approves.

### Roll back a hostname change

Keep writes paused. Restore the prior release and the saved ops directory as a complete set (move failed directory aside rather than overwriting the only copy); restore saved imported fragment or withdraw the newly created site if previously absent. Restore changed units, DNS/environment, operator helper and client URLs. Recreate web then gateway with prior reviewed configuration and image. Have the shared Caddy owner validate and reload/restart as appropriate; check old trusted URL, approved/denied paths and original books/checkpoint before reopening. The hostname change itself does not alter database data, so a database restore is not normally needed; investigate independently if reconciliation fails.

## Operate and monitor

### Inspect the service

After reconnecting, enter the root shell, load `. /srv/ledgeros/ops/operator-application.sh` (which defines `dc`) as in [shell conventions](#create-the-application-shell-helper). Run:

```bash
dc ps
dc logs --tail 100 gateway web db
dc exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Expect healthy `db` and `web`, a running `gateway`, and PostgreSQL accepting connections. Investigate repeated errors or container exits. A container healthcheck alone does not restart an unhealthy process.

### Assign monitoring and response

| Check | Initial schedule | Action if it fails |
|---|---|---|
| HTTPS health from another internal device | Every five minutes during required availability | Inspect server, Docker and containers; notify primary then backup operator |
| Local backup and receipt on another device | After every scheduled backup | Treat a missing or failed run as a missed recovery point; repair and rerun |
| Certificate expiry and renewal | Daily; warn at least 14 days before expiry | Investigate renewal and install/reload a renewed certificate |
| Disk space: server, Docker storage and backup staging | Daily, using an agreed alert threshold | Increase capacity or remove approved disposable files; preserve accounting volumes |
| Restore rehearsal | Before first use, after recovery changes, then at least quarterly | Repair failed procedures and repeat before relying on the backup |

Complete the [chosen automatic-renewal test](dns-and-certificates.md#phase-9-test-dns-authorization-in-isolated-caddy-staging) and record actual renewal evidence under Phase 14. For production, from an approved client use the [Step 11 trusted health check](#11-test-approved-clients) and inspect the served certificate with the [Phase 10.3 OpenSSL command](dns-and-certificates.md#103-verify-production-issuance-and-trusted-https) using the actual hostname/address. Record serial/expiry, inspect Caddy logs for renewal attempts, confirm TXT cleanup and alert before expiry (at least 14 days, earlier if needed). Monitor from another device; on expiry risk investigate promptly with DNS/Caddy owners rather than deleting production storage or bypassing trust. Monitor the certificate served to clients. Keep Caddy's configuration, DNS credential and persistent certificate data in its protected recovery set. Record zone ownership, project ID, target, CNAME and secure credential recovery location. Recheck production renewal and alerts after credential rotation. Use monitoring on another host so that a powered-off server is detected. Record the monitoring jobs, time zone, recipients and escalation contacts. Detect missing runs as well as explicit failures. Approve the schedules against the acceptable data loss and downtime in the worksheet.

Plan Ubuntu, kernel, Docker and container upgrades in maintenance windows. Do not automatically pull or deploy application image tags. After maintenance, check HTTPS, denied-network behavior and backup scheduling.

### Pause backups for maintenance

**Location:** Ubuntu / root. Before a recovery checkpoint, upgrade or planned shutdown, record whether the timer was enabled (`systemctl is-enabled ledgeros-backup.timer`), stop new scheduled backups and wait for any running job:

```bash
systemctl stop ledgeros-backup.timer
systemctl is-active ledgeros-backup.service
```

If the service reports `activating` or `active`, wait for it to finish and check its result. Do not terminate a working backup merely to proceed. If it is failed, investigate before taking the maintenance checkpoint. Continue when no backup is running.

After maintenance and validation, resume only a timer that was previously enabled. If it has not yet been enabled, leave scheduling to [13.6](#136-schedule-local-backups-and-verify-the-next-run):

```bash
systemctl start ledgeros-backup.timer
systemctl list-timers ledgeros-backup.timer --all
```

A catch-up run may start immediately. Resume the timer only after the maintenance checkpoint is complete and the service is ready.

### Stop and resume the application

**Location:** Ubuntu / root, owners informed. For planned shutdown, pause user activity and integrations, pause backups as above, wait for requests to finish, and take a verified checkpoint using [Phase 13.3](#133-capture-a-recovery-checkpoint). Then:

```bash
systemctl stop ledgeros.service
```

To resume after validation permits it:

```bash
systemctl start ledgeros.service
dc ps
```

Check HTTPS and denied-network behavior, then resume users/integrations and the backup timer. If you manually stopped containers with Compose while the unit still reports active, use `systemctl restart ledgeros.service` to bring its state back into agreement. Never unplug power as the normal shutdown method.

## Troubleshoot

Start with inspection. Preserve the books and logs; do not reset or reinitialize storage to see whether it helps. Run server commands in the Ubuntu root shell with [operator helper](#create-the-application-shell-helper) loaded.

| Symptom | First check | Next action |
|---|---|---|
| Browser opens another website | On the client: `dig +short A "$APP_HOST"` and the corresponding AAAA query | Compare with the assigned address. Ask the DNS administrator to check browser secure DNS, VPN policies and caches. |
| Certificate warning | On Ubuntu: `journalctl -u caddy.service -n 100 --no-pager` | Check the served certificate name, expiry and chain. Review the public CNAME and target delegation, Cloud DNS project access, TXT propagation and ACME issuance with the Caddy administrator. Do not bypass the warning for acceptance. |
| Connection refused or timed out | `systemctl status docker ledgeros caddy --no-pager` and `dc ps` | Check server reachability, address binding, port conflicts and firewall/network rules. Compare approved and denied clients. |
| Local curl (52) empty reply | `python3 /srv/ledgeros/ops/preflight.py --running`; `dc exec -T gateway nginx -T` | Compare request host and Nginx exact-host restriction (intentional 444); use the generated configuration and explicit hostname adoption/change if needed; recreate web then gateway. |
| Caddy runs default executable | `readlink -f /usr/bin/caddy`; [10.2 actual PID](dns-and-certificates.md#102-enable-and-apply-the-correct-service-action) | Select approved custom alternative and restart during maintenance; verify running binary. |
| Cloud DNS 403 / CONSUMER_INVALID | Compare project ID and safe key metadata ([6.3–6.4](dns-and-certificates.md#63-securely-install-the-dns-credential)) | Check selected project, billing, API, IAM and exact credential identity; do not grant wider permissions for wrong ID. |
| ACME NXDOMAIN | Compare current log identifier to `APP_HOST`, verify CNAME/NS/SOA ([5.6–5.7](dns-and-certificates.md#56-add-child-ns-records-at-the-actual-public-parent)) | Wrong suffix means config drift; missing TXT outside a challenge can be normal. Never create a manual production challenge. |
| Preflight reports stale imported site | `python3 /srv/ledgeros/ops/preflight.py --config-only --imported-site /etc/caddy/sites/ledgeros.caddy` | Compare the generated and imported copy, merge approved customizations into the source, reinstall into the candidate directory through Step 9 or the live directory after promotion, and validate before reload; do not widen host checks. |
| HTTPS returns 502 | `dc logs --tail 100 gateway web db` | Check web/database health. Check the loopback gateway and shared Caddy logs. If web was replaced, recreate the gateway to refresh its upstream address. |
| Repeated HTTPS redirects | Inspect `/srv/ledgeros/ops/nginx.conf` and repeat the settings verification | Confirm Caddy sets `X-Forwarded-Proto` from the HTTPS connection and only the loopback gateway accepts that header. |
| Admin rejects a save with CSRF error | Confirm the browser uses the exact HTTPS URL; inspect web logs | Review trusted origin, secure cookies and proxy scheme. Do not disable CSRF protection. |
| Admin has missing styles | Run the stylesheet `curl --head` check from validation | Check the earlier collectstatic result, shared static volume and Nginx `/static/` configuration. |
| Database login fails after editing a password | `dc logs --tail 100 db web` | The existing database account retains its old password. Coordinate the database-role change and environment update, then recreate web. |
| Books appear empty after restart | `dc ps` and `docker volume ls --filter label=com.docker.compose.project=ledgeros-server` | Verify project, configuration, Docker context and attached volume before any import. Do not load opening balances again. |
| Disk full or repeated crashes | `df -h`, `docker system df`, and recent container logs | Review Docker storage, logs, backup staging and resource use. Preserve accounting volumes; do not prune all volumes. |
| LAN access fails after reboot | `systemctl status caddy ledgeros --no-pager` and `ip -br address` | Inspect service journals, address availability and network dependencies. Ask the network team to verify restrictions; do not remove them to restore access. |
| Timer ran but remote backup is missing | Inspect backup service result and logs using the backup-scheduling commands | Verify local dump/checksum, then investigate encryption/transfer separately. Alert on missing receipts. |
| Integration signature (HMAC) rejected | Have the integration owner compare URL, path, trailing slash and clock | Review client registry, permitted scopes and secret injection without logging secrets or signatures. |
| Accounting submission timed out | Have the application/accounting operator inspect the original operation result | If retry is appropriate, keep the same operation key and payload and use a fresh nonce. Do not enable automatic proxy retries. |

For DNS diagnosis only, an approved client can bypass DNS while retaining certificate verification. Set actual APP_HOST and SERVER_IP on the client as in [Phase 4](#phase-4-configure-internal-dns-and-network-access), then run:

```bash
curl --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

If this works but the normal URL does not, investigate DNS. A successful response still does not prove denied networks are blocked.

## Safe service diagnostics

Run on Ubuntu root with the shell helper loaded. These commands report selected state without dumping environment secrets:

```bash
cat /srv/ledgeros/ops/hostname
python3 /srv/ledgeros/ops/preflight.py
python3 /srv/ledgeros/ops/preflight.py --running \
  --imported-site /etc/caddy/sites/ledgeros.caddy
dc ps
dc port gateway 8080
systemctl status ledgeros.service caddy.service --no-pager
```

The running check requires the application to be running. If it fails, start with the named setting or component. See [preflight scope](#what-preflight-verifies). For a new site before promotion, use the candidate fragment; an existing unchanged site uses the live fragment. The `check_ledgeros_site` function is loaded from `/srv/ledgeros/ops/operator-infrastructure.sh`. If it is missing, source that file and stop on a loading error. Missing package files require [operator helper adoption](#adopt-packaged-operator-helpers). A missing Caddy candidate tree requires the infrastructure preparation steps; loading helpers does not create it. For Caddy failure isolate the current invocation; see [certificate diagnostics](dns-and-certificates.md#92-validate-and-start-the-transient-service). Never post complete environment variables, credentials, secret-bearing JSON or accounting snapshots in public issues.

## Installed configuration reference

## Authoritative settings and paths

| Parameter or path | Owner / purpose |
|---|---|
| `/srv/ledgeros/ops/hostname` | Canonical application name, written by setup. Read it; change it only via `setup.py --change-hostname`. |
| `/srv/ledgeros/release` | Approved source checkout, including installer/templates |
| `/srv/ledgeros/ops` | Root-owned mode 700 installed settings/scripts; files are preserved on setup reruns |
| `/srv/ledgeros/ops/runtime.env` | Root-owned mode 600 configuration and generated application/database/integration secrets; data file, not a shell script |
| `/srv/ledgeros/ops/operator-site.env` | Non-secret literal site settings; mode 600, preserved across upgrades. Pending DNS values are checked at the step that needs them. |
| `/srv/ledgeros/ops/operator-application.sh` | Source after reconnecting for application commands (`dc`) |
| `/srv/ledgeros/ops/operator-infrastructure.sh` | Source separately for candidate/live Caddy validation |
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

The supplied installer supports `--hostname`, `--change-hostname`, `--root`, `--install-systemd`, and first-install image/Gunicorn options. It does not offer an IP, Cloud DNS project or target option. Do not invent one. A custom root requires adapting all paths and matching checkout location. Use the standard root in this guide. For exact implementation see [setup.py](../../deploy/ubuntu/setup.py), [deployment README](../../deploy/ubuntu/README.md) and [runtime reference](../../deploy/ubuntu/runtime.env.example).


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
