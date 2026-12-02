# LedgerOS Ubuntu Server Deployment Manual

Docker Engine on Ubuntu Server with internal HTTPS access  
Readability revision: 1 December 2026

This manual explains how to install LedgerOS on an Ubuntu server, check it before use, and maintain it afterward. Users will open **https://ledgeros.forteresources.com/admin/** from approved internal networks. The application will not be available to the public internet.

You will first start LedgerOS so that only the server itself can reach it. After checking the application and network restrictions, you will allow approved internal devices to connect. Complete a backup, restore rehearsal, and reboot test before entering real accounting data.

The person following this manual needs permission to administer the Ubuntu server. DNS, network, and certificate changes may require help from other administrators. Each relevant section identifies what to request from them.

The reference platform is Ubuntu Server 24.04 LTS with Docker Engine, the Docker Compose plugin, and Docker's iptables firewall backend. Commands use a root administrator shell on that server unless a step explicitly says to use another device. They use full paths or the `dc` shortcut introduced below, so your current directory normally does not matter. Commands for a development checkout explicitly state their directory.

This manual describes the packaged configuration in [deploy/ubuntu](../deploy/ubuntu/README.md). The repository's default Dockerfile and `docker-compose.yml` are for development. Use the installed server scripts for deployment.

Bookkeeping instructions are in the [user manual](user-manual.md). Review the [product specification](PRD.md) for application limitations; installing the server does not resolve known application defects.

## Contents

1. [Deployment decisions and responsibilities](#deployment-decisions-and-responsibilities)
2. [Prepare Ubuntu Server](#prepare-ubuntu-server)
3. [Prepare the deployment files](#prepare-the-deployment-files)
4. [Configure internal DNS and network access](#configure-internal-dns-and-network-access)
5. [Obtain and maintain a trusted certificate](#obtain-and-maintain-a-trusted-certificate)
6. [Build and initialize](#build-and-initialize)
7. [Install boot services](#install-boot-services)
8. [Validate before releasing access](#validate-before-releasing-access)
9. [Operate and monitor](#operate-and-monitor)
10. [Back up and restore](#back-up-and-restore)
11. [Upgrade and roll back](#upgrade-and-roll-back)
12. [Troubleshoot](#troubleshoot)
13. [Record the deployment handoff](#record-the-deployment-handoff)

## Deployment decisions and responsibilities

### Record the installation details

Fill in this worksheet before running setup. Ask the responsible administrator for any value you do not know. The example IP address and network range in this manual are illustrations; replace them with the recorded values.

| Detail | Record for this installation |
|---|---|
| Primary and backup operator | Names and contact details |
| Server administrators | Named accounts with sudo and SSH access |
| Ubuntu version and processor | Ubuntu release; amd64 or arm64 |
| Server private IPv4 address | Assigned stable address; example: `192.168.50.20` |
| Approved client network | One network range in CIDR notation; example: `192.168.50.0/24` |
| Management network | Devices or networks allowed to use SSH |
| Internal DNS | Resolver address and administrator responsible |
| Domain and certificate | Domain owner, DNS provider, certificate issuer, renewal owner and method |
| Network restrictions | Firewall backend, upstream restriction and responsible network administrator |
| Release | Approved Git commit or release tag; tested image identifiers and Gunicorn version |
| Backup storage | Protected destination on another device, encryption tool, retention and responsible operator |
| Acceptable data loss (RPO) | Maximum time between recoverable transactions and a failure |
| Acceptable downtime (RTO) | Maximum time allowed to restore service |
| Accounting approval | Owner of the books; agreed currency, chart, periods and cutover plan |
| Restart dependencies | Disk-unlock procedure, storage mounts and console access |

CIDR notation describes a network range. For example, `192.168.50.0/24` includes addresses in the `192.168.50.x` network. Have the network administrator confirm the range; do not infer it from one device's address. The packaged firewall supports one approved client range. Multiple ranges require a reviewed alternative policy before access is enabled.

Confirm that the organization controls `forteresources.com` and can arrange internal DNS and a certificate for `ledgeros.forteresources.com`. Preserve the domain's existing website, email and other subdomains. This deployment does not require moving the public website or pointing public web traffic at the Ubuntu server.

### Understand the three services

| Service name used in commands | Purpose |
|---|---|
| `edge` | Nginx: accepts HTTPS connections and serves images, stylesheets and other static files |
| `web` | Gunicorn and Django: run the LedgerOS application |
| `db` | PostgreSQL 16: stores accounting and application records |

```mermaid
flowchart LR
    C[Approved internal devices] -->|HTTPS port 443| N[Nginx: edge]
    N -->|Private container network| W[LedgerOS: web]
    W -->|Private database network| D[PostgreSQL: db]
    D --> V[Persistent database volume]
```

Only `edge` accepts connections from client devices. The application and database ports are not published on the server. The database volume keeps records when a container is replaced, but it is not a backup. Anyone who can administer Docker or access its storage can obtain privileged access to the books.

## Prepare Ubuntu Server

### Prepare accounts, storage and networking

1. Install Ubuntu Server 24.04 LTS on a supported amd64 or arm64 machine. Provide reliable power, monitored storage and console access for recovery. For a virtual machine, also arrange host restart and storage availability.
2. Create named administrator accounts with sudo and SSH keys. Verify that a second SSH session and console recovery work before restricting SSH. Permit SSH only from the approved management network. Server administrator accounts are separate from LedgerOS application accounts.
3. Assign the stable private address and internal DNS resolver recorded in the worksheet. Enable time synchronization.
4. Start with sufficient capacity. Four CPUs and 8 GB RAM are a planning example, not a tested guarantee. Allow disk space for the database, Docker images, logs and backup staging. Measure performance before accepting the installation.
5. Disable automatic sleep or suspend under the server policy. Document how encrypted disks are unlocked after a reboot or power failure. Rehearse that process within the agreed recovery time.

Run these commands on Ubuntu to inspect the machine:

```bash
ip -br address
ip route
timedatectl status
uname -m
cat /etc/os-release
```

Check that the assigned private address appears, the routes match the network administrator's plan, the clock is synchronized, and the Ubuntu release is correct. Confirm the configured DNS resolver separately with the network administrator; these commands do not display it. `uname -m` commonly reports `x86_64` for amd64 or `aarch64` for arm64. These commands inspect the machine; they do not configure its network.

### Install Docker and required tools

Follow [Docker's Ubuntu installation instructions](https://docs.docker.com/engine/install/ubuntu/) to install Docker Engine from Docker's signed repository. Install the packages listed there, including the Compose and Buildx plugins. Do not mix that installation with Ubuntu's `docker.io` package or Docker Desktop.

Install the host tools used by this manual:

```bash
sudo apt-get update
sudo apt-get install python3 git curl ca-certificates openssl dnsutils iptables util-linux coreutils
sudo systemctl enable --now docker.service containerd.service
sudo docker version
sudo docker compose version
sudo systemctl is-active docker
```

Expect Docker client and server version information, a Compose version, and `active` from the final command. Stop and resolve installation errors before continuing. This manual uses Docker running as a system service with root privileges. Docker-group membership also grants powerful access; use the controlled administrator shell below instead of granting that membership broadly.

### Open the administrator shell

Run:

```bash
sudo -i
```

All subsequent server commands run in this shell. After reconnecting to the server, run `sudo -i` again. Use `exit` when finished with administration.

Check Docker's storage location and available disk space:

```bash
docker info --format '{{.DockerRootDir}}'
df -h
```

Monitor the filesystems containing that location and `/srv/ledgeros`. Do not remove database volumes or Docker's storage directory to free space. Do not disable AppArmor globally to resolve a file-access problem.

## Prepare the deployment files

### Clone the repository onto the Ubuntu server

In the root shell, run the following from any directory:

```bash
install -d -o root -g root -m 0750 /srv/ledgeros
git clone https://github.com/timolingh/ledgeros_v2.git /srv/ledgeros/release
```

The checkout goes into `/srv/ledgeros/release` regardless of your starting directory. If the repository is private, GitHub authentication is required; a GitHub account password is not sufficient for HTTPS Git access. Use your organization's approved Git credential method. Alternatively, use the SSH URL `git@github.com:timolingh/ledgeros_v2.git` if root on this server has an authorized SSH key. Do not put access tokens in the clone URL or manual.

If `/srv/ledgeros/release` already contains an installation, stop here and use [Upgrade application releases](#upgrade-application-releases). Do not delete it to make cloning succeed.

Select the approved release. Replace `YOUR_APPROVED_REVISION` with the Git commit or tag recorded in the worksheet:

```bash
git -C /srv/ledgeros/release checkout YOUR_APPROVED_REVISION
git -C /srv/ledgeros/release rev-parse HEAD
```

Record the commit printed by the final command. A message about a “detached HEAD” is normal when selecting a specific commit or tag.

### Run setup

Replace both example network values with those in your worksheet, then run:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py \
  --lan-ip 192.168.50.20 --client-cidr 192.168.50.0/24
```

Expect installed-file messages followed by `Setup complete`. If setup reports an error, resolve it before continuing. It creates:

```text
/srv/ledgeros/
    release/       Repository checkout
    ops/           Server configuration, scripts and certificate directory
    backups/       Protected local backup staging
```

Setup generates passwords and secret keys and installs the supplied server files. It does not install Docker, obtain certificates, apply database changes, alter the firewall or start services. Those actions follow in this manual.

Rerunning setup preserves existing settings, secrets, certificates, backups and installed files. It creates missing files and rejects conflicting network inputs or unsafe destinations. It does not update existing files from newer templates. Do not delete `runtime.env` to fix a password problem: generating a new password does not change the password already stored in PostgreSQL.

Use `/srv/ledgeros` for this procedure. A custom installation root is possible with `--root`, but requires adapting all paths in this manual; the checkout must be at that root's `release` directory. Setup requires Linux and root privileges.

### Configuration and command convention

#### Open the server configuration

Continue on the **Ubuntu server**, after running setup. All commands below use full paths, so you can run them from any directory. If you have opened a new SSH session, first enter the administrator shell:

```bash
sudo -i
```

Setup has created `/srv/ledgeros/ops/runtime.env`. This file holds the server settings and generated passwords. Open it with a terminal text editor as root; for example, if Nano is installed:

```bash
nano /srv/ledgeros/ops/runtime.env
```

Each setting goes on its own line in the form `NAME=value`, without quotation marks. For example:

```text
HTTPS_BIND_IP=127.0.0.1
```

Leave that setting at `127.0.0.1` for now. It limits access to the server itself while you prepare the installation. The network-access steps later in this manual explain when to change it.

Keep the passwords and secret keys generated by setup. The [reference file](../deploy/ubuntu/runtime.env.example) explains the available settings; its placeholder passwords must not replace the generated values. Treat `runtime.env` as a configuration file: do not execute it or load it with `source` or `. /srv/ledgeros/ops/runtime.env`.

Setup restricts access to these files automatically. Private directories are accessible only to root (`700`), and the environment file and TLS private key are readable and writable only by root (`600`). Selected application configuration and recovery files are readable by the container's application user, UID 10001 (`644`). Keep these permissions and root ownership. If a container cannot read a file, investigate that file's access rather than making the whole directory accessible. Anyone with Docker administrator access can read container secrets, so access to Docker must also remain restricted.

#### Set up the `dc` command used in this manual

Run this line in the same root shell:

```bash
dc() { /srv/ledgeros/ops/compose.sh "$@"; }
```

This creates a temporary shortcut named `dc`. Whenever a later instruction starts with `dc`, it runs Docker Compose using the installed server configuration and settings. For example, these two commands do the same thing:

```bash
dc ps
/srv/ledgeros/ops/compose.sh ps
```

`ps` lists the deployment's containers; before the first startup, the list may be empty. The shortcut lasts only for the current shell. After reconnecting, run `sudo -i` and define `dc` again, or use the full script path in place of `dc`.

The script always selects `/srv/ledgeros/ops/compose.server.yml`, reads `/srv/ledgeros/ops/runtime.env`, and uses the production project name `ledgeros-server`. It prevents settings inherited from your terminal from overriding values in that file. Use this script for server operations. The repository's `docker-compose.yml` is for development; do not combine it with the server configuration, rename the production project, run `make reset`, or remove production data volumes. During a restore rehearsal, use the separate project explicitly specified by the recovery instructions (`--project`).

#### Record the software versions before going live

The initial settings select Python 3.12 slim, PostgreSQL 16, Nginx stable Alpine, and an exact Gunicorn version. Before accepting the deployment, test and record the container image digests—the identifiers for the exact images used. Use images built for the Ubuntu server's processor architecture; an image built on an Apple-silicon Mac may not run natively on an amd64 server.

Keep the tested application image and a list of its installed Python packages and versions. Some dependency versions are specified as ranges, so rebuilding the same source later may install different versions. For each upgrade, set `LEDGEROS_APP_IMAGE` to a new release tag and never reuse that tag for a different build. Setup's image/version command-line options set initial values only; rerunning setup preserves values already in `runtime.env`.

### Runtime controls

The installed files already configure the following protections. Review them before acceptance; you do not need to implement them again.

| Control | What it does |
|---|---|
| HTTPS and secure cookies | Nginx accepts encrypted client traffic; Django redirects insecure requests and restricts cookies to HTTPS |
| Exact hostname | Django accepts `ledgeros.forteresources.com` as the application host |
| Debugging disabled | Production responses do not expose Django debug pages |
| Private database network | Clients cannot connect directly to PostgreSQL through a published port |
| Restricted application user | Gunicorn runs as user ID 10001 inside its container |
| Restricted build contents | The production Dockerfile copies application files; runtime secrets and backups are excluded |

The initial upload/request limit is 2 MB, and an application worker times out after 60 seconds. Investigate slow reports or integrations before changing those limits. If an accounting request times out, determine whether it completed before retrying it. Preserve the original operation identity; do not enable automatic proxy retries for accounting writes.

Django also sends a short HTTP Strict Transport Security (HSTS) policy, telling browsers to use HTTPS for this host. Extending it to all subdomains or requesting browser preloading affects the domain more broadly and requires domain-owner approval.

**Database privilege limitation:** the initial PostgreSQL account is a database superuser and is used by the application and migrations. Record this in the security review. Separate application and migration accounts require additional provisioning and testing. Editing the password in `runtime.env` alone does not change an existing PostgreSQL account password. Application date handling continues to use UTC as specified by the application.

**Integrations are disabled initially.** The generated integration secret does not enable a client. If integrations are required, follow the [integration specification](PRD.md#integration): configure a separate client and secret for each integration, grant only the required scopes/events, and omit `api_key_env`. Store the secrets in `runtime.env` and the client definitions in `/srv/ledgeros/ops/api_clients.yml`. Recreate `web` after changing its environment. Have the application owner review client configuration and retry behavior before enabling submissions.

## Configure internal DNS and network access

### Ask the DNS administrator to configure the name

Request an internal DNS answer mapping `ledgeros.forteresources.com` to the server's assigned private IPv4 address. An IPv4 DNS answer is called an **A record**. Approved devices must use the resolver that provides that answer.

Ask the administrator to preserve existing public email, verification and other application records. A new internal zone can accidentally hide those records if it is incomplete. Agree how IPv6 will be handled: this deployment publishes IPv4 only, so an **AAAA record** (an IPv6 answer) must not direct users to a different or unprotected service.

On a second approved client device with `dig` installed, run:

```bash
dig +short A ledgeros.forteresources.com
dig +short AAAA ledgeros.forteresources.com
```

The first command must return the assigned private IPv4 address. The second should return no address for this IPv4-only installation unless the network team has documented another reviewed design. If the browser goes somewhere else, check browser secure-DNS settings, VPN DNS policies and cached answers. A temporary hosts-file entry can help diagnose DNS but is not the permanent client configuration.

Do not change public web routing to provide internal access. The bare name `forteresources.com` and other application subdomains are not LedgerOS aliases.

### Ask the network administrator to restrict access

Agree and record these rules before allowing client connections:

| Destination | Required access |
|---|---|
| Server TCP port 443: HTTPS | Approved internal clients and integration hosts only |
| Server TCP port 80: HTTP | Closed |
| Server TCP ports 8000 and 5432: application/database | No client access; no published container ports |
| SSH administration | Approved management devices or networks only |
| Outbound certificate/DNS services | Access required by the chosen renewal process |

Keep public port forwarding, UPnP mappings, public tunnels and other public publishing disabled for LedgerOS. The network team must provide an **upstream access control list (ACL)**: a restriction on the router or network firewall that permits the approved client range and denies other paths. That restriction must remain effective while Docker or Ubuntu restarts.

A host UFW rule by itself is insufficient because Docker-published traffic can bypass its normal input rules. The packaged firewall script adds a Docker-specific restriction for the recorded server address, client range and port 443. Repeated runs do not add duplicate rules or erase unrelated rules.

The script supports Docker's iptables backend and one client range. Multiple ranges, Docker's native nftables backend, direct routing, or host networking need a reviewed equivalent policy before proceeding. Ubuntu's `iptables-nft` command interface is different from Docker's native nftables backend. The network administrator can consult [Docker's firewall documentation](https://docs.docker.com/engine/network/firewall-iptables/).

For now, leave `HTTPS_BIND_IP=127.0.0.1` in `/srv/ledgeros/ops/runtime.env`. Only the server can then reach HTTPS. You will install the firewall service after initial startup and enable the private address during validation.

## Obtain and maintain a trusted certificate

### Arrange certificate issuance

Ask the certificate administrator for a certificate and matching private key for **`ledgeros.forteresources.com`**. The certificate must list that name in its Subject Alternative Name (SAN) field. Users must connect using the name; connecting to the IP address does not satisfy this requirement.

Choose one route with that administrator:

| Route | What the administrator must arrange |
|---|---|
| Publicly trusted certificate | Automated DNS-01 validation using the approved ACME client and DNS-provider integration. This proves control through public DNS TXT records; the server itself can remain private. Do not open public ports 80 or 443 for issuance. |
| Organizational certificate authority (CA) | Issue the certificate and install the organization's trusted root/intermediate certificates on every supported browser and integration runtime. An untrusted self-signed server certificate is insufficient. |

Certificate issuance and renewal commands depend on the chosen provider. Record the exact provider procedure and renewal owner in the handoff before acceptance. Use narrowly scoped DNS credentials and preserve unrelated DNS records. See [Let's Encrypt challenge types](https://letsencrypt.org/docs/challenge-types/) for DNS validation background.

### Install the certificate files

The administrator must supply a PEM certificate chain and an unencrypted PEM private key. Keep the key protected; unattended Nginx startup cannot prompt for its password.

In the Ubuntu root shell, replace the two source paths below with the actual supplied files:

```bash
install -o root -g root -m 0644 /path/to/supplied-fullchain.pem /srv/ledgeros/ops/tls/fullchain.pem
install -o root -g root -m 0600 /path/to/supplied-private-key.pem /srv/ledgeros/ops/tls/privkey.pem
```

The destination directory was created by setup and must remain accessible only to root. Do not commit the key, DNS credentials or ACME account credentials to Git. Copy the complete files into this directory; symlinks pointing outside it will not work inside the container.

The preflight check in the next section checks the certificate name, dates, matching key and file permissions. Browser and integration trust must also be tested from their own devices.

### Arrange and test renewal

Assign a renewal owner, automate the provider procedure, and monitor expiry daily with at least 14 days' warning. Run the provider's renewal rehearsal before acceptance.

After the application is running, each renewal must install the matching chain/key at the paths above, preserve permissions, then run on Ubuntu:

```bash
dc exec -T edge nginx -t
dc exec -T edge nginx -s reload
```

Run the reload only if the configuration test succeeds. Expect a successful configuration test and reload without errors. Check from a client that the newly served certificate has the expected expiry and trusted chain. Replacing files without reloading Nginx does not update the certificate used by existing workers. The `dc` shortcut is defined in [Configuration and command convention](#configuration-and-command-convention).

## Build and initialize

Use an empty initial database and keep client access disabled throughout this section. Do not enter real books until the acceptance checks pass.

### Run preflight

In the Ubuntu root shell, run:

```bash
python3 /srv/ledgeros/ops/preflight.py
```

Continue only when it prints `Preflight passed` and exits successfully. It checks permissions, configuration, the certificate/key, at least seven days until certificate expiry, the Linux Docker daemon and Compose syntax. Resolve reported errors and rerun it. Review any notices about pinning images to their exact digests.

The `--config-only` option skips TLS and Docker checks; it does not replace this full check. Preflight also does not prove client trust, firewall denial, applied migrations or accounting correctness.

### Build the application and start the database

Keep `HTTPS_BIND_IP=127.0.0.1`. Run commands individually. If a command fails, stop and investigate before running the next one.

```bash
dc config --quiet
dc build web
dc up -d db
dc ps
```

The first command checks Compose configuration and normally prints nothing. The build must finish successfully. Wait until `dc ps` shows `db` as healthy. For startup errors, inspect `dc logs --tail 100 db`.

### Check and prepare the database

Django calls database structure changes **migrations**. First check the application and review the proposed changes:

```bash
dc run --rm web python manage.py check
dc run --rm web python manage.py check --deploy
dc run --rm web python manage.py makemigrations --check --dry-run
dc run --rm web python manage.py migrate --plan
```

Expect no application errors or missing migration files. Review every deployment warning. Warnings about intentionally disabled HSTS subdomain/preload settings may be documented under the domain policy; do not enable domain-wide settings just to silence them. Resolve other findings before proceeding.

Apply the reviewed migrations and list their status:

```bash
dc run --rm web python manage.py migrate
dc run --rm web python manage.py showmigrations
```

Expect successful migration messages and `[X]` beside applied migrations. A healthy database container alone does not show that migrations have been applied.

### Prepare browser assets and an administrator account

```bash
dc run --rm web python manage.py collectstatic --noinput
dc run --rm web python manage.py createsuperuser
```

The first command collects the Admin stylesheets and other static files into a shared volume. The second prompts for an administrator username, email and password. Store the credentials in the approved secret store. Reserve this superuser account for administration; create individual staff accounts with the permissions needed for their jobs.

Current API authorization is broader than Admin model permissions. Review the PRD's access limitation before granting nonstaff access. Internal networking does not replace user authentication.

### Start the application and HTTPS service

```bash
dc up -d web
dc run --rm --no-deps edge nginx -t
dc up -d edge
dc ps
```

Continue only when Nginx reports a successful configuration test, `db` and `web` are healthy, and `edge` is running. Inspect failures with `dc logs --tail 100 edge web db`.

### Verify the settings and local HTTPS response

Run the following command as written. It checks selected production settings without printing secrets:

```bash
dc run --rm web python manage.py shell -c 'from django.conf import settings as s; assert not s.DEBUG; assert s.ALLOWED_HOSTS == ["ledgeros.forteresources.com"]; assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE; assert s.SECURE_SSL_REDIRECT; assert s.STATIC_ROOT == "/staticfiles"; print("Deployment settings verified")'
```

Expect `Deployment settings verified`. A failed assertion means the active settings need investigation.

Then check HTTPS from the Ubuntu server itself:

```bash
curl --fail --show-error --resolve ledgeros.forteresources.com:443:127.0.0.1 https://ledgeros.forteresources.com/api/v1/health/
```

Expect a response containing `{"status":"ok"}` without a certificate error. `--resolve` directs this request to the server's local address while preserving the hostname and certificate checks. If using an organizational CA, install its approved trust bundle or add `--cacert /path/to/approved-ca-bundle.pem` with the actual path. Do not use `-k` to bypass trust verification.

Have the accountant approve the chart, periods, currency and cutover plan before real postings. Use a separate staging environment for test journals, browser saves and integration retries. Run `scripts/check.sh` from a separate development checkout with its development Compose environment, never against the production database.

## Install boot services

Complete this section after successful local initialization and before enabling internal client access. These services make Ubuntu start the firewall restriction and LedgerOS at boot.

### Install and start the services

In the Ubuntu root shell:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --install-systemd
systemd-analyze verify /etc/systemd/system/ledgeros*.service /etc/systemd/system/ledgeros*.timer
systemctl daemon-reload
systemctl enable --now ledgeros-firewall.service ledgeros.service
systemctl status ledgeros-firewall.service ledgeros.service --no-pager
journalctl -u ledgeros.service -u ledgeros-firewall.service -n 100 --no-pager
```

Run each command separately and resolve errors before continuing. Setup copies missing service files into `/etc/systemd/system`; it preserves existing files. `daemon-reload` tells Ubuntu to read them. `enable --now` starts the services and arranges startup at boot.

Expect both services to report `active (exited)`. This is normal: each runs its startup task and then leaves the containers running. It does not prove continued application health; also check `dc ps` and HTTPS.

The application service starts existing images and waits for readiness. It never builds or pulls images or applies migrations at boot. It requires Docker and the firewall service. If the server has separately mounted data or special network startup requirements, have its administrator configure the required mount and network-online dependencies before the reboot test.

### Verify the firewall restriction

```bash
iptables -w -S DOCKER-USER
```

Have the network administrator verify that the output contains the intended rule dropping port-443 traffic to the server's private address from sources outside the approved client range. The rule uses connection-tracking fields describing the connection's original destination. Do not remove other rules. If the chain is absent or the rule is wrong, stop and resolve the Docker backend/configuration before enabling clients.

The upstream network restriction must remain active while Docker recreates firewall chains during restart. Do not disable Docker firewall management to make connections work.

## Validate before releasing access

### Enable approved internal clients

On Ubuntu, confirm the firewall service and upstream restriction are in place. Then:

1. Open `/srv/ledgeros/ops/runtime.env` with your root editor.
2. Change `HTTPS_BIND_IP=127.0.0.1` to the server's assigned private IPv4 address. It must match `LEDGEROS_LAN_IP` and an address present on the server. Do not use `0.0.0.0`.
3. Save the file and run:

   ```bash
   dc config --quiet
   dc up -d --force-recreate edge
   dc port edge 443
   ```

The final command must show the assigned private address and port 443, not `0.0.0.0` or `[::]`. Recreating the container applies the changed port mapping; a simple restart does not.

Immediately test both permitted and denied access below. If an unintended network can reach the service, set `HTTPS_BIND_IP` back to `127.0.0.1` and recreate `edge` again while investigating.

### Check from an approved client device

Use a second approved internal device with normal DNS and certificate trust:

```bash
curl --fail --show-error https://ledgeros.forteresources.com/api/v1/health/
curl --head https://ledgeros.forteresources.com/admin/login/
curl --head https://ledgeros.forteresources.com/static/admin/css/base.css
```

Expect health status `ok`, HTTP 200 for the login page and HTTP 200 for the stylesheet. An organizational CA may require its approved trust bundle with `--cacert`. Do not bypass trust using `curl -k`.

Open the Admin URL in a supported browser. Confirm that login works, the page is styled correctly, and logout works. Browser trust and integration-runtime trust must both be checked; they can use different certificate stores.

### Check denied paths and restart behavior

Ask the network team to test port 443 from guest networks, disallowed VPN paths and outside the organization. Those connections must fail. From remote clients, ports 80, 8000 and 5432 must also be unavailable. Include IPv6 checks to rule out an unintended path. Use the network team's approved port-check tools and record the results.

On Ubuntu, inspect listeners and the running containers:

```bash
ss -lntp
dc ps
```

Check that no unrelated development container publishes the database or port 8000. The published-address listing alone cannot prove that denied clients are blocked.

During a planned acceptance window, pause test users/integrations and backups using [Pause backups for maintenance](#pause-backups-for-maintenance). Do not improvise restart tests on an active accounting system. On Ubuntu, restart Docker:

```bash
systemctl restart docker.service
systemctl status ledgeros-firewall.service ledgeros.service --no-pager
dc ps
```

Repeat the approved-client HTTPS checks and have the network team repeat denied-network checks. Stop and investigate if service or restrictions do not recover.

Then, with console/disk-unlock access available, reboot Ubuntu:

```bash
systemctl reboot
```

Your SSH session will disconnect. Complete any required disk unlock, reconnect, run `sudo -i`, and redefine `dc`. Check service status, container health, HTTPS and denied paths again. Record how long recovery took. Services must recover without a desktop login, subject to the documented unlock procedure. Resume the backup timer and confirm its next run after the checks succeed.

### Complete the acceptance record

| Check | Evidence to retain |
|---|---|
| DNS | Assigned private IPv4 returned from each supported network; no unintended IPv6 answer |
| HTTPS | Browser and integration validate the exact name, chain and expiry without exceptions |
| Network | Approved clients reach 443; denied networks cannot; ports 80, 8000 and 5432 unavailable remotely |
| Production settings | Settings verification message; `server_settings` active; debug disabled |
| Browser workflow | Login, readable Admin assets, logout; secure cookies and protected save tested in staging |
| Proxy behavior | No redirect loop; forwarded-header handling reviewed/tested without bypassing HTTPS |
| Persistence | Staging records survive container recreation and Docker restart |
| Reboot | Healthy service and network restrictions restored; unlock duration recorded |
| Recovery | Recent backup restored separately and reconciled with recorded balances/state |
| Integration, if used | Staging submission and retry with the same operation key, unchanged payload and fresh nonce produce one intended result |

Assign the proxy/header and integration tests to an application administrator if you do not have the necessary test tools. Mark them pending until evidence exists. The health endpoint checks database connectivity; it does not verify migrations, authorization, backups or accounting accuracy.

Resolve acceptance failures before entering real books or reopening accounting submissions.

## Operate and monitor

### Inspect the service

After reconnecting, enter the root shell and redefine `dc` as described earlier. Run:

```bash
dc ps
dc logs --tail 100 edge web db
dc exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Expect healthy `db` and `web`, a running `edge`, and PostgreSQL accepting connections. Investigate repeated errors or container exits. A container healthcheck alone does not restart an unhealthy process.

### Assign monitoring and response

| Check | Initial schedule | Action if it fails |
|---|---|---|
| HTTPS health from another internal device | Every five minutes during required availability | Inspect server, Docker and containers; notify primary then backup operator |
| Local backup and receipt on another device | After every scheduled backup | Treat a missing or failed run as a missed recovery point; repair and rerun |
| Certificate expiry and renewal | Daily; warn at least 14 days before expiry | Investigate renewal and install/reload a renewed certificate |
| Disk space: server, Docker storage and backup staging | Daily, using an agreed alert threshold | Increase capacity or remove approved disposable files; preserve accounting volumes |
| Restore rehearsal | Before first use, after recovery changes, then at least quarterly | Repair failed procedures and repeat before relying on the backup |

Use monitoring on another host so that a powered-off server is detected. Record the monitoring jobs, time zone, recipients and escalation contacts. Detect missing runs as well as explicit failures. Approve the schedules against the acceptable data loss and downtime in the worksheet.

Plan Ubuntu, kernel, Docker and container upgrades in maintenance windows. Do not automatically pull or deploy application image tags. After maintenance, check HTTPS, denied-network behavior and backup scheduling.

### Schedule local backups

After installing boot services, test one backup before enabling its schedule:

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

### Pause backups for maintenance

Before a recovery checkpoint, upgrade or planned shutdown, stop new scheduled backups and wait for any running job:

```bash
systemctl stop ledgeros-backup.timer
systemctl is-active ledgeros-backup.service
```

If the service reports `activating` or `active`, wait for it to finish and check its result. Do not terminate a working backup merely to proceed. If it is failed, investigate before taking the maintenance checkpoint. Continue when no backup is running.

After maintenance and validation:

```bash
systemctl start ledgeros-backup.timer
systemctl list-timers ledgeros-backup.timer --all
```

A catch-up run may start immediately. Resume the timer only after the maintenance checkpoint is complete and the service is ready.

### Stop and resume the application

For planned shutdown, pause user activity and integrations, pause backups as above, wait for requests to finish, and take a verified checkpoint using the next section. Then:

```bash
systemctl stop ledgeros.service
```

To resume after validation permits it:

```bash
systemctl start ledgeros.service
dc ps
```

Check HTTPS and denied-network behavior, then resume users/integrations and the backup timer. If you manually stopped containers with Compose while the unit still reports active, use `systemctl restart ledgeros.service` to bring its state back into agreement. Never unplug power as the normal shutdown method.

## Back up and restore

### Decide what to retain

The local backup script captures the whole PostgreSQL database, including accounting, request and audit records. Request records are needed to prevent duplicate submissions after recovery; retaining only journal entries is insufficient.

Also retain a protected recovery set containing:

- `/srv/ledgeros/ops`, including settings, secrets, certificates and installed service templates.
- Certificate renewal configuration and credentials from their actual provider-managed locations.
- The source commit, exact application image, base-image identifiers and installed Python package list.
- Site-specific systemd overrides, network rules, DNS details and disk-unlock instructions.
- Backup checksums, checkpoint comparisons and reconciliation records.

Static files can be regenerated using the matching application image. Agree retention and frequency with the owner of the books. Nightly backups can lose approximately a day's work; choose a more frequent schedule or a separately designed database recovery strategy if that is unacceptable.

Store encrypted copies on another device and test access to the decryption keys. A copy on this server, a Docker volume or an untested virtual-machine snapshot is insufficient. Provider-specific encryption and transfer commands must be recorded and tested in the site's handoff.

### Create and select a database backup

In the Ubuntu root shell, run this only when another backup is not running:

```bash
/srv/ledgeros/ops/backup.sh
```

Expect `Local backup complete:` followed by an exact `.dump` path. A matching `.dump.sha256` checksum file must exist. The script stops on errors and checks archive readability before naming a completed dump. Files without the completed extension are staging files, not completed backups. Readability alone does not prove the database can be restored.

Select the exact path printed by the successful run. Replace the example filename here; do not guess from the newest filename:

```bash
export LEDGEROS_BACKUP_FILE=/srv/ledgeros/backups/REPLACE_WITH_COMPLETED_FILENAME.dump
sha256sum --check "$LEDGEROS_BACKUP_FILE.sha256"
```

Expect `OK`. This variable exists only in the current shell; set it again after reconnecting. Record the backup time, source commit, application image, migration state, checksum and job result. Encrypt and transfer the dump, checksum and recovery set to the approved destination; verify receipt, decryption and retention there. After moving a dump, the checksum file still names its original path, so compare the recorded digest with `sha256sum` of the moved file.

### Capture a recovery checkpoint

A checkpoint pairs a backup with before/after snapshots of table contents and account balances. Matching snapshots show that the books did not change during the backup. They do not prove the original accounting was correct.

Use this procedure for the initial restore rehearsal and before an upgrade. First pause users and integrations, pause the backup timer and wait for its job to finish, and confirm that no other process can write to the database. Leave `db` running.

Create a new private directory for this checkpoint. Run this once per checkpoint; retain the path it prints:

```bash
umask 077
LEDGEROS_CHECKPOINT_DIR="$(mktemp -d /srv/ledgeros/backups/checkpoint-XXXXXXXX)"
export LEDGEROS_CHECKPOINT_DIR
printf '%s\n' "$LEDGEROS_CHECKPOINT_DIR"
dc stop edge web
```

Take a snapshot, make the backup, and take a second snapshot. Run each command separately and stop if it fails:

```bash
dc run --rm -T -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/before.json"
/srv/ledgeros/ops/backup.sh
dc run --rm -T -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/after.json"
diff -u "$LEDGEROS_CHECKPOINT_DIR/before.json" "$LEDGEROS_CHECKPOINT_DIR/after.json"
```

Expect no output from `diff`. To inspect the result, run `echo $?` immediately after `diff`: `0` means identical, `1` means differences, and another value means an error. If there are differences or errors, investigate and repeat with a new checkpoint directory. Do not accept the checkpoint as matched.

Set `LEDGEROS_BACKUP_FILE` to the exact completed filename printed by this backup, as described above. Check its checksum, then record its association with this checkpoint:

```bash
printf '%s\n' "$LEDGEROS_BACKUP_FILE" > "$LEDGEROS_CHECKPOINT_DIR/backup-path.txt"
```

Retain the snapshots, selected dump/checksum, source commit, image and migration state together in the recovery set. Snapshot output is confidential accounting data. The snapshot script reads Accounting tables and balances, including inactive accounts and request/audit records; it does not change them.

Keep writes paused if the next action is an upgrade or recovery operation. For a rehearsal that is now ready to end, use `systemctl restart ledgeros.service` to resume the containers and synchronize the service state. Check the application before allowing writes, then resume the backup timer. Ordinary online backups do not require a write freeze, but they cannot be compared to an unrelated frozen snapshot as proof of identical contents.

### Restore drill into an isolated project

This rehearsal uses separate containers, networks and database storage. It must not overwrite production. Use the source release, application image, settings and PostgreSQL 16 version matching the selected backup. Never start `edge` or integrations in the drill; its normal port would conflict with the real service.

In the Ubuntu root shell, set `LEDGEROS_BACKUP_FILE` to the selected completed dump. Also set `LEDGEROS_CHECKPOINT_DIR` to its matching checkpoint directory if resuming in a new shell. For example, replace the directory name below with the recorded one:

```bash
export LEDGEROS_CHECKPOINT_DIR=/srv/ledgeros/backups/checkpoint-REPLACE_WITH_RECORDED_NAME
```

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

Wait until the drill database is healthy. It must be freshly initialized with no existing application schema. The `dr` helper lasts only for this shell; redefine it with the same selected drill name after reconnecting.

Restore the dump and check the application:

```bash
dr exec -T db sh -c 'exec pg_restore --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$LEDGEROS_BACKUP_FILE"
dr run --rm web python manage.py check
dr run --rm web python manage.py showmigrations
```

Run each separately. The restore must exit successfully without restore errors; application checks must pass and migration status must match the backed-up release. The restore uses the database account provisioned by this fresh environment instead of restoring original ownership/grants. If you introduced separate runtime/migration accounts, reproduce and verify those grants too.

For a frozen checkpoint, compare the restored data with its matching snapshot:

```bash
dr run --rm -T -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/restored.json"
diff -u "$LEDGEROS_CHECKPOINT_DIR/before.json" "$LEDGEROS_CHECKPOINT_DIR/restored.json"
```

Expect no differences and `diff` exit status `0`. Have the accountant also compare recent source references, period states and control balances with the checkpoint records. A routine online backup without matching frozen snapshots needs a separately documented reconciliation to the backup's snapshot time.

The comparisons do not verify login, future sequence-number allocation or accounting correctness. Check login and a new transaction/identity allocation in a separately isolated acceptance environment; do not post trial corrections into live books. Treat all restored data as confidential. When finished:

```bash
dr stop
```

Retain restore logs, exit results, comparisons and accountant acceptance. Stopping the drill preserves its storage; removal requires a separate, deliberate cleanup identifying only that drill's resources.

### Recover the actual service

An actual incident needs the operator and accountant to agree the recovery point and cutover. Use this sequence:

1. Stop integrations and user writes. Pause backup scheduling. Preserve the failing database, volumes and logs for investigation.
2. Select a verified backup and matching image/configuration. Record its timestamp and the transactions that may be missing.
3. Restore into a fresh recovery environment using the isolated procedure above. Verify data, migration state, account access and accounting totals before replacing service.
4. On a replacement server, securely recover secrets, certificate and renewal configuration. Install the documented firewall, boot services and backup schedule. Confirm private addressing and DNS. The drill procedure deliberately omits the HTTPS service; a replacement service must complete the normal HTTPS and network validation before cutover.
5. Obtain the designated operator/accountant's cutover approval. Switch the intended DNS/address routing if necessary and verify the recovered service from approved and denied networks.
6. Reconcile source-system submissions after the restored checkpoint. Older request records may omit operations that succeeded later. The accountant must identify missing operations and preserve original identities where appropriate; do not replay all submissions blindly.
7. Reopen access, resume integrations and backup scheduling, and record actual downtime, data loss, reconciliation and follow-up work.

Never restore over the only live database copy or remove volumes as an exploratory fix. For migration from the previous macOS installation, use a verified PostgreSQL 16 logical backup/restore and reconciliation. Do not copy Docker Desktop's virtual-machine files to Ubuntu or load opening balances a second time.

## Upgrade and roll back

### Update an existing installation's hostname

This subsection applies only to installations that previously used the bare name `forteresources.com`. New installations already use `ledgeros.forteresources.com`. Rerunning setup preserves installed files and will not change the old hostname automatically.

1. Arrange internal DNS, a certificate for the exact new name and its renewal procedure.
2. Retain the existing protected recovery set. Schedule downtime, pause users/integrations and backups, and capture a verified checkpoint. Keep the database running and `edge`/`web` stopped.
3. Compare these installed files with their matching templates under `/srv/ledgeros/release/deploy/ubuntu/templates/`. Apply the new hostname while preserving site-specific edits and rendered absolute paths:

   | Installed file under `/srv/ledgeros/ops/` | References to update |
   |---|---|
   | `nginx.conf` | Server name and allowed Host checks |
   | `server_settings.py` | Allowed host and trusted CSRF origin |
   | `compose.server.yml` | Hostname in the web healthcheck |
   | `preflight.py` | Required certificate SAN |

4. Install the new certificate/key using the certificate procedure. Keep `runtime.env`, secrets and database volumes intact.
5. Run these checks and recreate the services:

   ```bash
   python3 /srv/ledgeros/ops/preflight.py
   dc run --rm web python manage.py check
   dc up -d --no-build --pull never --force-recreate --wait web
   dc run --rm --no-deps edge nginx -t
   dc up -d --no-build --pull never --force-recreate edge
   dc ps
   ```

6. Require healthy `db`/`web` and running `edge`. Repeat settings, HTTPS, browser assets and permitted/denied-network checks using the new name. Update integration URLs, bookmarks and monitoring. Users should expect to log in again; the old hostname is no longer an alias.
7. Restore the systemd service state as described after an application upgrade below. Resume users/integrations and backups only after validation. Retain the updated recovery set.

This hostname change requires neither a database migration nor an application image rebuild.

### Upgrade application releases

#### Prepare and test the release

Use a separate staging environment to test the approved source, dependencies, migrations, HTTPS, static files and integrations. Run the repository's container tests from a development checkout. Review known application defects before scheduling the upgrade.

On production, record the old Git commit and the current `LEDGEROS_APP_IMAGE` value from the protected configuration. Retain the old image and recovery set. Record all base-image digests and package versions used by the release. Preserve image archives or protected registry copies; a tag in the server's disposable image cache is insufficient.

To archive an image, replace both placeholders with the actual protected destination and image tag:

```bash
docker image save --output /protected/path/release-image.tar ledgeros-server:APPROVED_RELEASE_ID
sha256sum /protected/path/release-image.tar
```

Encrypt and transfer the archive and checksum with the recovery set. To load a retained archive, use `docker image load --input /protected/path/release-image.tar` with its actual path. An image archive does not contain database volumes or runtime settings.

#### Stop writes and select the new source

Schedule downtime. Pause users, integrations and the backup timer; wait for active requests and backups. Capture a verified recovery checkpoint. Keep `db` running and `edge`/`web` stopped.

Fetch the approved release. Replace the revision placeholder before running:

```bash
git -C /srv/ledgeros/release status --short
git -C /srv/ledgeros/release fetch --tags origin
git -C /srv/ledgeros/release checkout YOUR_APPROVED_REVISION
git -C /srv/ledgeros/release rev-parse HEAD
```

If the status command shows uncommitted changes, stop and resolve them before checkout; do not discard them. Record the selected commit. Compare changed templates with installed files in `/srv/ledgeros/ops` and apply reviewed changes explicitly. Do not copy templates containing unrendered paths directly over installed configuration. Rerunning setup does not update existing files.

#### Build and check the new image

Edit `/srv/ledgeros/ops/runtime.env` and set `LEDGEROS_APP_IMAGE` to a new release tag, for example `ledgeros-server:release-20261201-1`. Use a different tag for every different build. Preserve the old value in the upgrade record.

```bash
dc config --quiet
dc build web
dc run --rm --no-deps web pip freeze
python3 /srv/ledgeros/ops/preflight.py
```

The build must succeed. Retain the package-version output with the release record, archive the new image, and resolve preflight findings. `pip freeze` reports installed package versions, not environment secrets. Avoid publishing environment dumps.

#### Apply reviewed migrations and restart

Run checks and review the migration plan before changing the database:

```bash
dc run --rm web python manage.py check
dc run --rm web python manage.py check --deploy
dc run --rm web python manage.py makemigrations --check --dry-run
dc run --rm web python manage.py migrate --plan
```

Stop if the plan or checks differ from the tested release. When approved, run each command in order:

```bash
dc run --rm web python manage.py migrate
dc run --rm web python manage.py showmigrations
dc run --rm web python manage.py collectstatic --noinput
dc up -d --no-build --pull never --force-recreate --wait web
dc run --rm --no-deps edge nginx -t
dc up -d --no-build --pull never --force-recreate edge
dc ps
```

Recreating `edge` after `web` ensures Nginx resolves the current application-container address. Require healthy `db`/`web`, running `edge`, expected migration status and successful configuration tests.

Repeat the settings verification, trusted HTTPS, browser/static, existing-book balances and network checks. If manual Compose operations have left the service unit active, bring it back into agreement during the maintenance window:

```bash
systemctl restart ledgeros.service
dc ps
```

Recheck HTTPS and service health. Then resume users/integrations and the backup timer. Retain logs, release identifiers, images and the checkpoint.

#### Choose a rollback method

If the old application remains compatible with the current database schema and data, a code-only rollback may be possible. Confirm this against the tested migration plan. Select the old source and compatible installed settings, restore the old `LEDGEROS_APP_IMAGE` value, ensure its retained image is loaded, and recreate/validate services as above without applying new migrations.

If compatibility is uncertain or a migration changed data incompatibly, use the verified pre-upgrade backup in a fresh recovery environment with the matching old image/configuration. Reconcile transactions accepted since that backup before reopening writes. Do not run reverse migrations on the live books without a reviewed recovery plan.

Do not select an older PostgreSQL major-version image against an existing data directory. Major database upgrades need a separate planned migration and restore rehearsal.

## Troubleshoot

Start with inspection. Preserve the books and logs; do not reset or reinitialize storage to see whether it helps. Run server commands in the Ubuntu root shell with `dc` defined.

| Symptom | First check | Next action |
|---|---|---|
| Browser opens another website | On the client: `dig +short A ledgeros.forteresources.com` and the corresponding AAAA query | Compare with the assigned address. Ask the DNS administrator to check browser secure DNS, VPN policies and caches. |
| Certificate warning | On Ubuntu: `openssl x509 -in /srv/ledgeros/ops/tls/fullchain.pem -noout -dates -ext subjectAltName` | Confirm the exact name and dates. Have the certificate administrator verify the served chain and client trust. Do not bypass the warning for acceptance. |
| Connection refused or timed out | `systemctl status docker ledgeros --no-pager` and `dc ps` | Check server reachability, address binding, port conflicts and firewall/network rules. Compare approved and denied clients. |
| Nginx returns 502 | `dc logs --tail 100 edge web db` | Check web/database health. If web was replaced, recreate edge to refresh its upstream address. |
| Repeated HTTPS redirects | Inspect `/srv/ledgeros/ops/nginx.conf` and repeat the settings verification | Confirm Nginx sets `X-Forwarded-Proto` to `https` and that no backend port is exposed. |
| Admin rejects a save with CSRF error | Confirm the browser uses the exact HTTPS URL; inspect web logs | Review trusted origin, secure cookies and proxy scheme. Do not disable CSRF protection. |
| Admin has missing styles | Run the stylesheet `curl --head` check from validation | Check the earlier collectstatic result, shared static volume and Nginx `/static/` configuration. |
| Database login fails after editing a password | `dc logs --tail 100 db web` | The existing database account retains its old password. Coordinate the database-role change and environment update, then recreate web. |
| Books appear empty after restart | `dc ps` and `docker volume ls --filter label=com.docker.compose.project=ledgeros-server` | Verify project, configuration, Docker context and attached volume before any import. Do not load opening balances again. |
| Disk full or repeated crashes | `df -h`, `docker system df`, and recent container logs | Review Docker storage, logs, backup staging and resource use. Preserve accounting volumes; do not prune all volumes. |
| LAN access fails after reboot | `systemctl status ledgeros-firewall ledgeros --no-pager` and `ip -br address` | Inspect service journals, address availability and network dependencies. Ask the network team to verify restrictions; do not remove them to restore access. |
| Timer ran but remote backup is missing | Inspect backup service result and logs using the backup-scheduling commands | Verify local dump/checksum, then investigate encryption/transfer separately. Alert on missing receipts. |
| Integration signature (HMAC) rejected | Have the integration owner compare URL, path, trailing slash and clock | Review client registry, permitted scopes and secret injection without logging secrets or signatures. |
| Accounting submission timed out | Have the application/accounting operator inspect the original operation result | If retry is appropriate, keep the same operation key and payload and use a fresh nonce. Do not enable automatic proxy retries. |

For DNS diagnosis only, an approved client can bypass DNS while retaining certificate verification. Replace the example IP with the assigned address:

```bash
curl --resolve ledgeros.forteresources.com:443:192.168.50.20 https://ledgeros.forteresources.com/api/v1/health/
```

If this works but the normal URL does not, investigate DNS. A successful response still does not prove denied networks are blocked.

## Record the deployment handoff

Complete this record and store it with protected operational documentation. Keep credentials in the approved secret store; record where authorized operators can recover them, not the secret values themselves.

| Record | Required details |
|---|---|
| Ownership | Primary/backup operators, server administrators, accounting approver and escalation contacts |
| Server | Ubuntu/kernel/Docker versions, processor architecture, storage paths and firewall backend |
| Release | Source commit, application image/tag and checksum, base-image digests, package inventory |
| Configuration | `/srv/ledgeros` layout, `ledgeros-server` project, ownership and protected recovery-set location |
| Network | Private address, DNS resolver, approved/denied networks, upstream and host restrictions, test evidence |
| Certificate | Issuer, exact hostname/SAN, expiry, renewal owner/job, tested renewal and trust procedure |
| Startup | Service names, mount/network dependencies, disk-unlock procedure and timed reboot results |
| Backups | Local timer/time zone, encryption/transfer jobs, remote destination, retention, alerts and latest receipts |
| Recovery | Acceptable loss/downtime, selected backup/checkpoint, last restore comparison and accountant approval |
| Acceptance | Each validation check, date, result, evidence, operator and unresolved items |

The readable runbook and repository checks do not certify an actual Ubuntu installation. Mark unexecuted checks as **pending**. Before accepting production service, demonstrate trusted HTTPS, denied-network behavior across Docker/server restarts, certificate renewal, backup scheduling and encrypted off-host restoration on the target installation. Record outstanding application limitations from the PRD and the owner's decision about them.
