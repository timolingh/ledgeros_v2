# Prerequisites and private network setup

[Return to the installation guide](../deployment-manual.md).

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

Reference: [packaged Ubuntu deployment](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/README.md), [user manual](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/docs/user-manual.md), [application specification](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/docs/PRD.md). The repository's default Dockerfile and `docker-compose.yml` are for development, not this server.

### 1.3 Record progress

Use the [single deployment progress record](production-acceptance.md#deployment-progress-record) to record dated evidence and the next incomplete step. No checks are pre-certified.

**Gate 1:** owners, approved release and site values recorded; unknown cloud-generated values explicitly pending. Return to [Step 2](../deployment-manual.md#2-prepare-ubuntu-and-docker).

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

**Gate 2:** record versions, architecture, capacity, storage location, SSH/console access and existing workload state. Return to [Step 3](../deployment-manual.md#3-install-ledgeros-files).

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

**Gate 4:** firewall owner confirms policy, management access remains intact, no public port forwarding; internal DNS either verified or explicitly pending while a local-only test is approved. Phase 12 independently verifies actual remote restrictions. Return to [Step 5](../deployment-manual.md#5-delegate-public-dns-validation).
