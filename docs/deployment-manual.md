# LedgerOS Ubuntu Server Deployment Manual

Docker Engine on Ubuntu Server with internal HTTPS access  
Fresh installation at `172.16.1.20`

This manual explains how to install LedgerOS on an Ubuntu server, check it before use, and maintain it afterward. Users will open **https://YOUR_HOSTNAME/admin/** from approved internal networks. The application will not be available to the public internet.

You will first start LedgerOS so that only the server itself can reach it. After checking the application and network restrictions, you will allow approved internal devices to connect. Complete a backup, restore rehearsal, and reboot test before entering real accounting data.

The person following this manual needs permission to administer the Ubuntu server. DNS, network, and certificate changes may require help from other administrators. Each relevant section identifies what to request from them.

The reference platform is Ubuntu Server 24.04 LTS with Docker Engine 28 or newer, the Docker Compose plugin, and a separately managed host Caddy service. Commands use a root administrator shell on that server unless a step explicitly says to use another device. They use full paths or the `dc` shortcut introduced below, so your current directory normally does not matter. Commands for a development checkout explicitly state their directory.

This manual describes the packaged configuration in [deploy/ubuntu](../deploy/ubuntu/README.md). The repository's default Dockerfile and `docker-compose.yml` are for development. Use the installed server scripts for deployment.

Bookkeeping instructions are in the [user manual](user-manual.md). Review the [product specification](PRD.md) for application limitations; installing the server does not resolve known application defects.

## Contents

1. [Deployment decisions and responsibilities](#deployment-decisions-and-responsibilities)
2. [Prepare Ubuntu Server](#prepare-ubuntu-server)
3. [Prepare the deployment files](#prepare-the-deployment-files)
4. [Configure internal DNS and network access](#configure-internal-dns-and-network-access)
5. [Configure shared Caddy and automatic TLS](#configure-shared-caddy-and-automatic-tls)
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

Fill in this worksheet before running setup. Ask the responsible administrator for any value you do not know. Use the VM address and record the approved LAN and VPN ranges for your site.

| Detail | Record for this installation |
|---|---|
| Primary and backup operator | Names and contact details |
| Server administrators | Named accounts with sudo and SSH access |
| Ubuntu version and processor | Ubuntu release; amd64 or arm64 |
| Application hostname | One exact DNS name controlled by the organization, such as `ledgeros.forteresources.com` |
| Public DNS | Authoritative parent, delegated validation zone, exact challenge CNAME target and actual Google Cloud project ID (step 3) |
| Server private IPv4 address | Assigned stable address for the Ubuntu VM: `172.16.1.20` |
| Approved client network | Approved LAN and VPN ranges in CIDR notation |
| Management network | Devices or networks allowed to use SSH |
| Internal DNS | Resolver address and administrator responsible |
| Domain and certificate | Domain owner, authoritative public DNS administrator, delegated validation zone owner, ACME contact and shared Caddy owner |
| Network restrictions | Host firewall, upstream restrictions and responsible network administrator |
| Release | Approved Git commit or release tag; tested image identifiers and Gunicorn version |
| Backup storage | Protected destination on another device, encryption tool, retention and responsible operator |
| Acceptable data loss (RPO) | Maximum time between recoverable transactions and a failure |
| Acceptable downtime (RTO) | Maximum time allowed to restore service |
| Accounting approval | Owner of the books; agreed currency, chart, periods and cutover plan |
| Restart dependencies | Disk-unlock procedure, storage mounts and console access |

CIDR notation describes a network range. For example, `192.168.50.0/24` includes addresses in the `192.168.50.x` network. Have the network administrator confirm the range; do not infer it from one device's address. Include the source addresses actually seen by the Ubuntu host for VPN clients.

Confirm control of the chosen application name. The worked DNS example uses `forteresources.com`. Your application name, private IP, Google Cloud project ID and delegated target are independent. Record each separately. Substitute your actual parent domain, child zone, assigned nameservers, project, target, contact email and private address wherever examples appear. Preserve website and mail records.

### Understand the services

| Service | Purpose |
|---|---|
| Shared host Caddy | Listens on `172.16.1.20:443`, routes by hostname, and obtains and renews certificates |
| `gateway` | Nginx serves collected static files and forwards application requests. Docker publishes it on `127.0.0.1:18080` |
| `web` | Gunicorn runs Django on a private container network |
| `db` | PostgreSQL 16 stores the books on a separate private container network |

```mermaid
flowchart LR
    U[Approved internal and VPN clients] -->|HTTPS| C[Caddy on Ubuntu]
    C -->|DNS-01 TXT records| G[Delegated Google Cloud DNS zone]
    C -->|127.0.0.1:18080| N[LedgerOS gateway]
    N --> W[LedgerOS web]
    W --> D[LedgerOS PostgreSQL]
    C --> P[PropertyLedger]
    C --> F[Future apps]
```

Caddy runs as a host systemd service under separate ownership. LedgerOS's setup scripts manage its three containers. PostgreSQL and Gunicorn have no published ports. The database volume preserves records across container replacement and still requires independent backups.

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
sudo apt-get install python3 git curl ca-certificates openssl dnsutils util-linux coreutils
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

In the Ubuntu root shell set the application hostname once from the worksheet. Replace the example before running setup. Use a plain DNS name without a scheme, path, port, wildcard or trailing dot. A fresh install without the option uses the example default. For an existing deployment follow [Change or adopt a hostname](#change-or-adopt-a-hostname).

```bash
APP_HOST=ledgeros.forteresources.com
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --hostname "${APP_HOST:?}"
cat /srv/ledgeros/ops/hostname
```

Expect `Setup complete` and your worksheet name in lowercase. Stop on any mismatch. The installed `ops/hostname` is authoritative. Use the change procedure to update it. If setup reports an error, resolve it before continuing. It creates:

```text
/srv/ledgeros/
    release/       Repository checkout
    ops/           Server configuration, scripts and LedgerOS Caddy site fragment
    backups/       Protected local backup staging
```

Setup generates passwords and secret keys and installs the supplied server files. It does not install Docker, obtain certificates, apply database changes, alter the firewall or start services. Those actions follow in this manual.

Rerunning setup preserves existing settings, secrets, backups and installed files. It creates missing files and rejects unsafe destinations. The installer expects a fresh Caddy-based installation. It does not update existing files from newer templates. Do not delete `runtime.env` to fix a password problem: generating a new password does not change the password already stored in PostgreSQL.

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
LEDGEROS_APP_IMAGE=ledgeros-server:initial
```

Keep the passwords and secret keys generated by setup. The [reference file](../deploy/ubuntu/runtime.env.example) explains the available settings; its placeholder passwords must not replace the generated values. Treat `runtime.env` as a configuration file: do not execute it or load it with `source` or `. /srv/ledgeros/ops/runtime.env`.

Setup restricts access to these files automatically. Private directories are accessible only to root (`700`), and the environment file is readable and writable only by root (`600`). Selected application configuration and recovery files are readable by the container's application user, UID 10001 (`644`). Keep these permissions and root ownership. If a container cannot read a file, investigate that file's access rather than making the whole directory accessible. Anyone with Docker administrator access can read container secrets, so access to Docker must also remain restricted.

#### Set up the `dc` command used in this manual

Run this line in the same root shell:

```bash
dc() { /srv/ledgeros/ops/compose.sh "$@"; }
APP_HOST=$(cat /srv/ledgeros/ops/hostname)
printf '%s\n' "${APP_HOST:?}"
```

Confirm the printed name matches the worksheet. Repeat this block after reconnecting. This creates a temporary shortcut named `dc`. Whenever a later instruction starts with `dc`, it runs Docker Compose using the installed server configuration and settings. For example, these two commands do the same thing:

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
| HTTPS and secure cookies | Caddy accepts encrypted client traffic; Django redirects insecure requests and restricts cookies to HTTPS |
| Exact hostname | Django accepts the installed hostname as the application host |
| Debugging disabled | Production responses do not expose Django debug pages |
| Private database network | Clients cannot connect directly to PostgreSQL through a published port |
| Restricted application user | Gunicorn runs as user ID 10001 inside its container |
| Restricted build contents | The production Dockerfile copies application files; runtime secrets and backups are excluded |

The initial upload/request limit is 2 MB, and an application worker times out after 60 seconds. Investigate slow reports or integrations before changing those limits. If an accounting request times out, determine whether it completed before retrying it. Preserve the original operation identity; do not enable automatic proxy retries for accounting writes.

Django also sends a short HTTP Strict Transport Security (HSTS) policy, telling browsers to use HTTPS for this host. Extending it to all subdomains or requesting browser preloading affects the domain more broadly and requires domain-owner approval.

**Database access limitation:** LedgerOS currently connects to PostgreSQL using an account with full database administrative privileges (a superuser). The same account handles everyday operations and migrations, which change the database structure during installation or upgrades. Everyday operations do not need this access. If the application or credentials are compromised, an attacker could change or delete tables, modify database users, or access other databases in the same PostgreSQL instance. A private container network reduces direct exposure but does not restrict the application's own database permissions.

A safer design uses a restricted application account and a separate migration account. The installer does not configure these; they require additional provisioning and testing. Record the limitation in the security review and decide whether remediation is required before production acceptance or may be deferred under an approved exception.

**Password changes:** Changing `runtime.env` alone does not change an existing PostgreSQL account password. Coordinate changes to both. Application date handling continues to use UTC.

**Connections to other applications (optional):** An integration lets other software send requests to LedgerOS through its application programming interface (API). For example, a separately implemented and authorized property management application could submit accounting transactions. A fresh installation has no authorized integration clients; generating an integration secret alone does not authorize one. Browser-based use does not require integration setup, which can be deferred. LedgerOS is not yet a complete standalone bookkeeping interface; see the [product overview](PRD.md).

If needed, follow the [integration specification](PRD.md#integration). Give each external application its own client identity and secret, and grant only the operations (scopes) and event types it needs. Store secrets in `runtime.env` and client definitions in `/srv/ledgeros/ops/api_clients.yml`; omit `api_key_env` as specified there. Recreate `web` after changing its environment, then recreate `gateway` so Nginx resolves the current web container. Have the application owner review permissions and retry behavior before enabling submissions. Other API authentication mechanisms, including Django user authentication, are separate from the integration-client registry; review their limitations in the specification.

## Configure internal DNS and network access

LedgerOS uses the same name for two different jobs. You can hand the first job to whoever manages office and VPN DNS and the second to whoever manages the public domain.

| Who uses it | What DNS does |
|---|---|
| Someone opening LedgerOS from the LAN or VPN | Internal DNS tells their device that `ledgeros.forteresources.com` is at `172.16.1.20`. An **A record** is a name paired with an IPv4 address. |
| The organization issuing the HTTPS certificate | Public DNS shows a temporary piece of text that proves control of the name. Caddy adds and removes this **TXT record** automatically. The certificate issuer reads the TXT record over public DNS. It can issue the certificate while LedgerOS stays private. |

Office and VPN devices connect directly to the Ubuntu VM. The delegated Google Cloud DNS zone is used only for the certificate check. [How DNS certificate validation works](https://letsencrypt.org/docs/challenge-types/#dns-01-challenge)

### Step 1. Set up the address users will open

Use the installed name and worksheet address in the example request below.

Send the office or VPN DNS administrator this request:

> Make `ledgeros.forteresources.com` resolve to `172.16.1.20` on the office LAN and VPN. This is an internal A record. Please confirm which DNS resolver devices should use and keep all other `forteresources.com` names working, including mail and the public website. The LedgerOS VM uses IPv4 only.

Make the change in the DNS service that office and VPN devices use. Keep the server's private address in internal DNS. The public DNS steps below are for the temporary certificate TXT record.

**Check from a client device.** In each client shell set `APP_HOST` to the exact name printed on Ubuntu, for example `APP_HOST=books.example.net`. Repeat that assignment in new client shells before the HTTPS checks. Run these commands once on the LAN and once from a device using the VPN. Run them on the client, since it may use different DNS settings from Ubuntu.

```bash
dig +short A "${APP_HOST:?}"
dig +short AAAA "${APP_HOST:?}"
```

The first command should print `172.16.1.20`. The second checks for an IPv6 address and should return nothing for this installation. If the results differ, share the output and the network you tested from with the DNS administrator. If the command works but the browser goes elsewhere, have the administrator check whether the browser's Secure DNS setting bypasses the office or VPN resolver. You can check the address now, even though the web page will only work later.

### Step 2. Agree who can reach the server

Ask the network administrator to apply these rules at the Ubuntu firewall and, where the traffic passes through one, the router or network firewall. Give them the approved LAN and VPN ranges from the installation worksheet. A DNS record gives clients an address. The firewall controls which clients can connect to it.

| Traffic | Rule |
|---|---|
| HTTPS to `172.16.1.20`, TCP port 443 | Allow the approved LAN and VPN ranges, including authorized integration hosts. Deny other sources, including guests and unapproved devices on the same LAN. |
| SSH administration | Keep the existing rule for approved management devices. |
| Plain HTTP (80), backend (18080), Caddy administration (2019), Gunicorn (8000), and PostgreSQL (5432) | Block access from other devices. |
| Ubuntu to the certificate issuer and Google Cloud DNS API | Allow outgoing HTTPS (TCP 443). |
| Ubuntu to the DNS resolvers used to check the public TXT record | The supplied Caddy site uses `8.8.8.8` and `8.8.4.4`. Allow outgoing DNS (UDP and TCP 53) to those addresses. If your network blocks them, ask the Caddy administrator to use the organization's resolver that can see the public DNS records. |

Keep internet port forwarding and public tunnels disabled for LedgerOS. Docker publishes the Nginx `gateway` container's port 8080 as `127.0.0.1:18080` on Ubuntu for Caddy. Publishing maps a container port to a host address and port. `127.0.0.1` (localhost or loopback) means the host itself; unlike a network-facing address, it is not intended to accept connections from other computers. With Docker Engine 28 or later, default bridge networking and direct routing disabled, only the host can use this mapping, so remote users must go through Caddy on HTTPS port 443. Run `dc port gateway 8080` after startup and require `127.0.0.1:18080`; independently test remote restrictions below. [Docker loopback publishing](https://docs.docker.com/engine/network/port-publishing/)

**Before continuing**, confirm the firewall rules are in place and SSH still works from a management device. You will test access from allowed and denied networks after Caddy is running.

## Configure shared Caddy and automatic TLS

Caddy is the HTTPS service on the Ubuntu host. When someone opens the LedgerOS URL, Caddy forwards the request to the LedgerOS gateway at `127.0.0.1:18080`, an address reachable only on that host. The shared Caddy service can also handle other apps using their own names and site files.

Prepare Caddy in steps 3–6. The site goes live in [step 7](#step-7-activate-the-ledgeros-site-in-shared-caddy), after LedgerOS passes its [local backend check](#start-and-test-the-local-gateway-backend).

### Step 3. Create and delegate the validation zone

**Overview.** The registrar maintains the domain registration; the authoritative public DNS provider answers public queries. Internal DNS separately directs approved users to the private VM. The operator reports Squarespace Domains II LLC as registrar and access to Squarespace DNS settings; neither that report nor Google-branded nameservers proves which account controls authoritative records. Google Workspace Admin, Google Cloud Console and Squarespace are different consoles. No existing Google Cloud project is needed. Do not generate a challenge in Google Admin.

The permanent public child NS records delegate only the validation zone; the permanent CNAME delegates the certificate challenge. Caddy authenticates to Cloud DNS to create and remove a **temporary TXT** there. The issuer reads public DNS independently. The application remains internal: no public application A record, port forwarding, public listener, domain transfer or manual Certbot challenge is required. [Let's Encrypt DNS-01](https://letsencrypt.org/docs/challenge-types/#dns-01-challenge) · [Caddy override](https://caddyserver.com/docs/caddyfile/directives/tls)

```text
Squarespace / actual public parent         Cloud DNS validation project
  acme NS ------------------------------> acme.forteresources.com zone
  _acme-challenge.ledgeros CNAME -------> ledgeros.acme... temporary TXT
                                                ^             |
Caddy -- authenticated DNS API create/delete --+             |
Issuer ---------------- public DNS lookup ---------------------+
Internal DNS --> private VM --> Caddy --> 127.0.0.1:18080
```

*Diagram description: the public parent delegates the child zone and aliases the challenge to it; Caddy writes a temporary TXT there, which the issuer reads. The internal application path is separate.*

The following are **proposed examples, not provisioned resources**. Confirm ownership, availability and approval before use. If a name is already in use, the parent cannot support child NS records, or authority cannot be confirmed, stop and agree an alternative with the DNS owner; do not overwrite records or replace the parent nameservers.

| Item | Worked example |
|---|---|
| Project display name | Forte ACME Validation |
| Project ID | Unique ID actually chosen or assigned by Google; record it separately |
| Managed zone name | `forte-acme-validation` |
| Public DNS zone | `acme.forteresources.com.` |
| Parent NS host | `acme` |
| Parent CNAME host | `_acme-challenge.ledgeros` |
| CNAME target | `ledgeros.acme.forteresources.com.` |
| Service account | `ledgeros-caddy-dns` |
| `ACME_DNS_TARGET` | `ledgeros.acme.forteresources.com` (no trailing dot in environment file) |

**3.1 Access and conflict checks — workstation and Ubuntu.** Arrange a public DNS administrator who can inspect and edit the authoritative parent; a Google Cloud administrator who can create a project, link approved billing, enable APIs, create a service account and grant IAM; and an Ubuntu/Caddy administrator with root shell access. Assign backup owners and authorize ongoing zone costs. Obtain an approved encrypted transfer and recovery location for secrets. Ask the DNS owner to inspect existing records, delegation and DNSSEC, including any CNAME or TXT at the challenge name. A CNAME cannot coexist with other data at the same name. Do not infer absence from one cached response.

On Ubuntu or a workstation with `dig`, inspect public authority and existing names:

```bash
dig +trace NS forteresources.com
dig @8.8.8.8 NS acme.forteresources.com
dig @8.8.8.8 CNAME "_acme-challenge.${APP_HOST:?}"
dig @8.8.8.8 TXT "_acme-challenge.${APP_HOST:?}"
```

The trace identifies public delegation, not the account that can edit it. The administrator must confirm editing authority in the provider console and approve changes. Existing answers or DNSSEC require investigation; empty answers alone do not prove ownership or availability. [Squarespace's NS instructions](https://support.squarespace.com/hc/en-us/articles/31093649681037-Adding-NS-records-to-subdomains) currently say its DNSSEC must be disabled before adding subdomain NS records. **Do not disable DNSSEC as part of this procedure.** If that restriction applies, stop for the DNS/security owners to approve a compatible alternative delegation or DNSSEC plan. If the actual parent is elsewhere, its administrator must adapt the parent-record steps below.

**What the consoles look like (illustrative, not screenshots).** The names and layout can change; the written paths and official links remain the authoritative guide.

```text
Google Cloud:  [project selector] → [New Project] → [Create]
               [API Library] → [Cloud DNS API] → [Enable]
               [Cloud DNS] → [Create zone] → [zone details: assigned NS]
Squarespace:   [Domains] → [forteresources.com] → [DNS] → [DNS Settings]
               → [Custom Records] → [Add record] → [Save]
```

*Diagram description: first create and select the Cloud project and zone; then use the domain's DNS settings to add records at the parent.*

**3.2 Create the dedicated project — cloud administrator, workstation browser.** Open [Google Cloud Console](https://console.cloud.google.com/), sign in with the organization's approved account, open the project selector at the top and choose **New Project**. Zero projects in the selector is fine. [Google project creation](https://cloud.google.com/resource-manager/docs/creating-managing-projects)

| Field | Entry and result |
|---|---|
| Project name | `Forte ACME Validation` |
| Organization / Location | Select the approved organization and folder, or approved no-organization location. Do not choose an unrelated organization. |
| Project ID | Review **Edit** if offered; use a globally unique approved ID. Record the actual ID, not the display name. |

Click **Create**, wait for the notification, then select the new project in the top selector. Expected: its name and ID appear in project selection. If creation, organization or project selection is unavailable, stop for an administrator with project-creation permission. In **Billing**, link the project to the approved billing account when required; stop if billing or permission is blocked. In [API Library](https://console.cloud.google.com/apis/library), confirm the project selector, search **Cloud DNS API**, open it and click **Enable**. Expected: API status enabled. Stop on an error; enabling requires authorization and may incur charges.

**3.3 Create the zone — cloud administrator, browser.** Open [Cloud DNS](https://console.cloud.google.com/net-services/dns/zones), confirm the project, choose **Create zone**, then:

| Field | Entry |
|---|---|
| Zone type | Public |
| Zone name | `forte-acme-validation` (Google resource name) |
| DNS name | `acme.forteresources.com.` (fully qualified public name) |
| Description | Optional, e.g. dedicated LedgerOS ACME validation |
| DNSSEC and other options | Follow the DNS owner's approved plan; do not silently change existing parent DNSSEC. |

Click **Create**. Open the zone details and copy **every assigned NS** exactly and the SOA; never invent nameservers. The zone exists in Cloud DNS but is not yet publicly delegated. If creation fails or the zone is not the approved public name, stop. See [Google public zones](https://cloud.google.com/dns/docs/zones/zones-overview).

**3.4 Delegate the child — public DNS administrator, browser.** Open the [Squarespace domains dashboard](https://account.squarespace.com/domains), select `forteresources.com` → **DNS** → **DNS Settings** → **Custom Records** → **Add record**, and reauthenticate if prompted. This assumes Squarespace is confirmed authoritative and the DNSSEC restriction above is resolved. For each assigned nameserver add one record:

| Field | Entry |
|---|---|
| Type | `NS` |
| Name / host | `acme` (relative to `forteresources.com`, not `@`) |
| Nameserver / data | One exact assigned Cloud DNS NS hostname; repeat for all assigned NS |
| TTL | Provider default unless the DNS owner specifies otherwise |

Click **Save** for each and confirm all appear under Custom Records. Squarespace appends the domain to the relative host. If it rejects a field, shows a conflict, or requires changing root nameservers, stop and consult the DNS owner. These child records do not replace the parent domain's nameservers. Preserve all website and mail records. Squarespace's UI may normalize a final dot on fully qualified data; confirm the resulting public name, never append the parent twice. [Squarespace subdomain NS](https://support.squarespace.com/hc/en-us/articles/31093649681037-Adding-NS-records-to-subdomains)

**3.5 Verify delegation — Ubuntu or workstation.** Replace the placeholder in the last command with one actual assigned NS hostname, without angle brackets:

```bash
dig +trace NS acme.forteresources.com
dig @8.8.8.8 NS acme.forteresources.com
dig @8.8.8.8 SOA acme.forteresources.com
dig @ASSIGNED_CLOUD_DNS_NAMESERVER acme.forteresources.com SOA
```

The trace and recursive NS answers should reach the assigned NS set; recursive SOA and the direct authoritative SOA should identify the new zone. Check the direct response has the authoritative `aa` flag. A missing answer, wrong server or DNSSEC failure is a stop point. DNS caches, including negative answers, can take time to expire; Squarespace says changes may take 24–48 hours. Ask the DNS owners to investigate before continuing.

Use the challenge owner `_acme-challenge.$APP_HOST` for the application. In the provider console remove only the authoritative parent suffix to obtain the relative host. Verify the answer against the separately chosen target, even if the domains differ.

**3.6 Add the challenge alias — public DNS administrator, browser.** In the same Squarespace **DNS Settings → Custom Records → Add record**, add:

| Field | Entry |
|---|---|
| Type | `CNAME` |
| Name / host | `_acme-challenge.ledgeros` (relative) |
| Data / target | `ledgeros.acme.forteresources.com.` (full target; use the UI's accepted final-dot form) |
| TTL | Provider default unless approved otherwise |

Click **Save**, confirm the row and run:

```bash
dig @8.8.8.8 +short CNAME "_acme-challenge.${APP_HOST:?}"
dig @8.8.8.8 TXT "_acme-challenge.${APP_HOST:?}"
```

The first answer must be `ledgeros.acme.forteresources.com.`. Before issuance or after cleanup no TXT is normal; a TXT query can still display the CNAME alias. If it resolves elsewhere or conflicts with existing TXT/CNAME data, stop. Do not create a production challenge TXT manually. The issuer follows this CNAME; Caddy's `dns_challenge_override_domain` writes to the same target directly. Record the owner, actual project ID, nameservers and target in the protected handoff.

**3.7 Authorize Caddy — cloud administrator, workstation browser.**

The fields below are examples; select the new validation project at the top of every Google Cloud page.

| Console action | Field | Value |
|---|---|---|
| Create service account | Name and ID | `ledgeros-caddy-dns` |
| Grant access | New principals | The exact service-account email created in this project |
| Grant access | Role | DNS Administrator (`roles/dns.admin`), only if the owner accepts the scope below |
| Create key | Key type | JSON, only if organization policy permits and the owner approves |


**What is being authorized?** Caddy signs in to Google Cloud's DNS management API to add and remove a short-lived TXT record in the validation zone. The certificate issuer independently reads that record through public DNS; it does not use the Google credential or connect to LedgerOS. The domain administrator controls the CNAME, the Google Cloud administrator owns the validation project and its identity, and the Caddy administrator installs and operates the credential. Arrange a backup owner for each responsibility.

These are separate credentials and assets:

| Item | Created and used by | Purpose and storage |
|---|---|---|
| Google service account and credential | Google Cloud administrator creates the identity and authorizes it; Caddy uses its credential | Allows DNS API changes. The JSON key described below is a private secret on Ubuntu and in the approved secret store. |
| ACME account | Caddy registers it with the certificate issuer | Identifies the certificate automation account. Caddy stores its account key in its protected persistent data directory. |
| HTTPS certificate and private key | Issuer signs the certificate; Caddy generates and uses the private key | Lets clients verify the hostname and establish HTTPS. Caddy stores both in its persistent data directory; the private key must remain secret. |
| LedgerOS user credentials | LedgerOS administrator creates user accounts | Authenticate people to LedgerOS; they are not used for DNS or certificate issuance. |

**Create the dedicated identity.** The following is a concrete baseline for an administrator with permission to create a project, enable APIs, manage IAM and create service-account keys. Use the Google Cloud console; names are examples. Organization policy may prohibit keys: in that case the cloud and Caddy owners must arrange a supported keyless Application Default Credentials method and verify it with the staging test; do not weaken policy merely to follow this example.

1. Select the dedicated project created and publicly delegated in step 3. Confirm its actual project ID at the top of [Google Cloud Console](https://console.cloud.google.com/); do not put the company's main DNS zone in this project.
2. Open [Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts), confirm the project, then **Create service account**. Enter name and ID `ledgeros-caddy-dns`, optional description “LedgerOS ACME DNS”; click **Create and continue**. A service account is a software identity, not a person. Skip optional access-to-this-service-account grants and click **Done**. Confirm the account appears and record its email. Stop if creation is denied. [Google service account guide](https://cloud.google.com/iam/docs/service-accounts-create)
3. Open the project [IAM page](https://console.cloud.google.com/iam-admin/iam), select **Grant access**, enter the recorded service-account email as **New principals**, select **DNS Administrator**, and click **Save**. Verify the principal and role appear. Stop if denied or the owner has not accepted the scope. This grants that account **DNS Administrator** (`roles/dns.admin`) on this dedicated project. This practical baseline allows administration of *all* DNS resources in the project, including deletion of the validation zone; it is not limited to TXT records. Its scope is acceptable only if the project is dedicated and its owner accepts that residual risk. Never grant it on the company DNS project. Google also supports zone and record-set IAM policies; the cloud administrator may use narrower tested custom roles and conditions, but must account for zone discovery, record reads, changes and cleanup. Do not claim a narrower policy works until the actual binary passes issuance and cleanup. [Google Cloud DNS IAM](https://docs.cloud.google.com/dns/docs/zones/iam-per-resource-zones)
4. The reviewed upstream `caddy-dns/googleclouddns` module declares `libdns/googleclouddns` v1.2.0; that [version lists managed zones in the project](https://github.com/libdns/googleclouddns/blob/v1.2.0/client.go) and reads and changes records. A zone-only grant may therefore be insufficient for discovery. After installing Caddy in step 4, record `/usr/bin/caddy build-info` and review the actual module/library versions when pinning or updating the binary; a different version can require different permissions. The staging test below verifies the effective permission path without printing the key.
5. If a key is approved, return to **IAM & Admin → Service Accounts**, select `ledgeros-caddy-dns`, open its **Keys** tab, choose **Add key → Create new key → JSON**, and create it on the administrator's trusted workstation. Google generates the private key there; Ubuntu does not create it. Transfer it to a root-only temporary location on Ubuntu using the organization's approved encrypted channel. Store a protected recovery copy or record how an authorized administrator can create a replacement. Remove the temporary transfer copy according to policy after installation. Do not paste it into a ticket, shell history, repository, logs or chat. [Google service-account keys](https://cloud.google.com/iam/docs/keys-create-delete)

### Step 4. Install Caddy with Google Cloud DNS support

If the Ubuntu host already has a shared Caddy service, have its owner run the module check below first. If the module is present, keep the existing binary and proceed to step 5.

For a fresh Caddy service, follow the official **Debian, Ubuntu, Raspbian** installation instructions to set up the package and systemd service. The package may start its default service immediately, so complete the firewall step first. On a VPS shared with other apps, coordinate any restart with their owners. [Official Caddy installation instructions](https://caddyserver.com/docs/install#debian-ubuntu-raspbian)

For a fresh host, as Ubuntu root, use the current [official stable package instructions](https://caddyserver.com/docs/install#debian-ubuntu-raspbian); check the official page for changes first. These commands add Caddy's signed package repository and install its service and `caddy` user:

```bash
set -o pipefail
apt install -y debian-keyring debian-archive-keyring apt-transport-https curl gnupg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list
chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
apt update
apt install caddy
```

Stop on any failed command. Confirm `id caddy` and `systemctl cat caddy` succeed. The package may start a default service; check listeners and firewall before proceeding. Existing shared installations should not repeat package installation or change their service without the owner's approval.

The standard binary needs the Google Cloud DNS add-on. On the Caddy download page, select Linux and the Ubuntu VM's architecture. Use `uname -m` on Ubuntu to check. Choose amd64 for `x86_64` or arm64 for `aarch64`. Select `github.com/caddy-dns/googleclouddns` in the add-on list, then download the reviewed binary. Follow Caddy's **Package support files for custom builds** procedure to register that binary with the installed package. Save the restart for step 7 once the site is ready. If your team builds its own binaries, use its approved pinned Caddy and module versions. [Caddy download](https://caddyserver.com/download) · [Install a custom build on Ubuntu](https://caddyserver.com/docs/build#package-support-files-for-custom-builds-for-debianubunturaspbian)

For the official custom-build package integration, put the reviewed downloaded binary named `caddy` in a protected working directory on Ubuntu. For a fresh package with no prior diversion, run the following as root from that directory. If an existing diversion or alternatives setup exists, stop and have the Caddy owner integrate the build instead; do not overwrite it. These commands install the binary but do not restart the shared service.

```bash
chmod 0755 ./caddy
dpkg-divert --divert /usr/bin/caddy.default --rename /usr/bin/caddy
mv ./caddy /usr/bin/caddy.custom
update-alternatives --install /usr/bin/caddy caddy /usr/bin/caddy.default 10
update-alternatives --install /usr/bin/caddy caddy /usr/bin/caddy.custom 50
```

Expected: `/usr/bin/caddy` selects the custom alternative. Record its build provenance and approved versions. The currently running service still uses its old executable until an agreed restart in step 7; verify the running process after that restart. The download may contain newer versions than this guide: review `/usr/bin/caddy build-info`, including Caddy, `caddy-dns/googleclouddns` and `libdns/googleclouddns`, before approval. The referenced libdns v1.2.0 discovers zones by listing the project and reads/changes records; no universal version is pinned by this repository. Confirm the selected module supports `gcp_project` and the selected Caddy supports the override before proceeding. [Module configuration](https://github.com/caddy-dns/googleclouddns) · [Caddy custom builds](https://caddyserver.com/docs/build#package-support-files-for-custom-builds-for-debianubunturaspbian)

**Check on Ubuntu.**

```bash
/usr/bin/caddy version
/usr/bin/caddy build-info
/usr/bin/caddy list-modules | grep -Fx dns.providers.googleclouddns
```

The last command should print `dns.providers.googleclouddns`. If it prints nothing, the system path is still using a build without the add-on. Resolve that before editing the site configuration. Record the version and the source of the installed binary.

### Step 5. Give Caddy the DNS credential

The identity authorized in step 3 must be installed only after the Caddy package creates its service user.

Run the following on Ubuntu in the root shell. Replace the source path with the securely transferred credential file. The command installs it where the Caddy service can read it.

```bash
install -o root -g caddy -m 0640 /path/to/approved-credential.json /etc/caddy/google-cloud-dns.json
runuser -u caddy -- test -r /etc/caddy/google-cloud-dns.json
```

Continue when the second command exits successfully. This checks file access, not API authorization. Keep the credential out of the repository and LedgerOS containers. If the shared proxy already has a suitable credential, use its approved path and confirm its scope and readability. [Credential formats supported by the module](https://github.com/libdns/googleclouddns#authenticating)

Create or edit `/etc/caddy/cloud-dns.env` as root. Replace the staging contact `ops@example.com` with a monitored email address and replace `YOUR_DNS_PROJECT_ID` and the example target with the confirmed values from step 3. Set the credential path to the file Caddy will read.

```dotenv
ACME_EMAIL=ops@example.com
GCP_PROJECT=YOUR_DNS_PROJECT_ID
ACME_DNS_TARGET=ledgeros.acme.forteresources.com
GOOGLE_APPLICATION_CREDENTIALS=/etc/caddy/google-cloud-dns.json
```

```bash
chown root:root /etc/caddy/cloud-dns.env
chmod 0600 /etc/caddy/cloud-dns.env
systemctl edit caddy
```

In the editor opened by `systemctl edit caddy`, add these settings above the divider that marks the reference unit. If a shared service already has a settings file, preserve its existing entries and have its owner merge these changes.

```ini
[Unit]
Wants=network-online.target
After=network-online.target

[Service]
EnvironmentFile=/etc/caddy/cloud-dns.env
```

This tells systemd where to load the project ID and credential path. It also asks Ubuntu to wait for the network on boot, so the private address can be ready when Caddy starts. [Caddy service environment settings](https://caddyserver.com/docs/running#environment-variables)

**Check the saved settings.** Run `systemctl cat caddy.service` and confirm it lists `EnvironmentFile=/etc/caddy/cloud-dns.env`. This displays the file reference. Keep the credential contents private.

The standard Ubuntu Caddy service normally stores certificate and ACME account material under `/var/lib/caddy/.local/share/caddy`; verify the actual service user, `HOME`, `XDG_DATA_HOME` and any custom storage configuration with the Caddy owner. The service user needs read/write access, while other users should not be able to read private keys. Keep this persistent directory and the Caddy configuration in the protected recovery set. A running Caddy service reuses the credential and account automatically for renewal; an administrator does not repeat authorization for each certificate. Monitor renewal and ensure the DNS identity stays enabled.

### Step 6. Add the LedgerOS site to Caddy

Run these commands on Ubuntu after running the LedgerOS installer. They copy the supplied site file into Caddy's configuration directory. The installer preserves existing files on rerun: for an existing installation, follow [Change or adopt a hostname](#change-or-adopt-a-hostname) first. Compare any existing imported file and preserve site-specific changes before installing. Keep rollback files outside the import directory.

```bash
install -d -o root -g caddy -m 0750 /etc/caddy/sites
install -o root -g caddy -m 0640 /srv/ledgeros/ops/ledgeros.caddy /etc/caddy/sites/ledgeros.caddy
```

For a new Caddy service that will serve internal apps, open `/etc/caddy/Caddyfile` and use the configuration below. Replace the example email with a monitored address for the Caddy administrator. If Caddy already serves other apps, preserve their entries and ask the service owner to merge these settings. Caddy uses one global settings block at the top. The `import` line goes below that block so Caddy loads each site file.

```caddyfile
{
	email ops@example.com
	default_bind 172.16.1.20
	auto_https disable_redirects
	servers {
		protocols h1 h2
	}
}

import sites/*.caddy
```

`default_bind` tells Caddy to listen on the VM's private IPv4 address. `disable_redirects` keeps it from opening port 80 for HTTP redirects while leaving automatic certificates enabled. The `protocols` setting uses TCP for HTTPS. Keep Caddy's administration port at its local-only default. The supplied LedgerOS site file contains the exact hostname, DNS settings and address of the LedgerOS backend. [Caddy listener and HTTPS settings](https://caddyserver.com/docs/caddyfile/options)

In the Ubuntu root shell define this check again after reconnecting. It checks the imported copy and the effective route in the complete candidate configuration with the service environment. Keep the JSON private.

```bash
check_ledgeros_site() {
  systemd-run --quiet --wait --pipe --collect --property=User=caddy \
    --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
    /usr/bin/caddy adapt --validate --config /etc/caddy/Caddyfile --adapter caddyfile |
    python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
      --imported-site /etc/caddy/sites/ledgeros.caddy
}
check_ledgeros_site
```

Require `Configuration checks passed` before continuing. On failure check the named file, imports and stale routes. Repeat immediately before staging and production activation. Coordinate shared reloads with the proxy owner throughout.

## Build and initialize

Use an empty initial database and keep client access disabled throughout this section. Do not enter real books until the acceptance checks pass.

### Run preflight

In the Ubuntu root shell, run:

```bash
python3 /srv/ledgeros/ops/preflight.py
```

Continue only when it prints `Preflight passed` and exits successfully. It checks file permissions, runtime configuration, Linux Docker Engine 28 or newer, and Compose syntax. Resolve reported errors and rerun it. Review any notices about pinning images to their exact digests.

The `--config-only` option skips Docker checks. Verify shared Caddy and client trust separately during acceptance.

### Build the application and start the database

Run commands individually. If a command fails, stop and investigate before running the next one.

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

### Start and test the local gateway backend

```bash
dc up -d --wait web
dc run --rm --no-deps gateway nginx -t
dc up -d gateway
dc ps
dc port gateway 8080
```

Require a successful Nginx configuration test, healthy `db` and `web`, and a running `gateway`. The last command must report `127.0.0.1:18080`, the host-only mapping used by Caddy. This check does not replace remote access tests. Inspect failures with `dc logs --tail 100 gateway web db`.

Check the running web settings, health check, gateway binding, correct host response and rejection of another host.

```bash
python3 /srv/ledgeros/ops/preflight.py --running --imported-site /etc/caddy/sites/ledgeros.caddy
```

Require `Preflight passed`. If Nginx closes the connection for the intended name (444), compare the installed hostname and gateway configuration and recreate the gateway after web.

Then have the Ubuntu root shell test the gateway directly with the headers that Caddy sends:

```bash
curl --fail --show-error -H "Host: ${APP_HOST:?}" -H 'X-Forwarded-Proto: https' http://127.0.0.1:18080/api/v1/health/
```

Expect `{"status":"ok"}`. This validates the backend; test trusted HTTPS and the network path through Caddy after installing boot services.

Have the accountant approve the chart, periods, currency and cutover plan before posting. Run repository checks and test journals in a separate development or staging stack.

## Install boot services

In the Ubuntu root shell, install and start the LedgerOS service:

```bash
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --install-systemd
systemd-analyze verify /etc/systemd/system/ledgeros*.service /etc/systemd/system/ledgeros*.timer
systemctl daemon-reload
systemctl enable --now ledgeros.service
systemctl status ledgeros.service --no-pager
```

Expect `ledgeros.service` to report `active (exited)`. The unit starts the existing LedgerOS images and waits for readiness. It does not build, pull, or migrate at boot.

## Validate before releasing access

### Test DNS authorization and certificate renewal in staging

The Caddy administrator performs this after steps 3–5 and before production activation. This test creates real temporary DNS records and an untrusted [Let's Encrypt staging certificate](https://letsencrypt.org/docs/staging-environment/), but uses its own loopback listener and storage. It does not reload or stop the shared proxy. Coordinate with the validation-zone owner and avoid concurrent challenge tests or production renewals for the same target. Do not install the staging root in client trust stores.

On Ubuntu, check that `127.0.0.1:18443` is free with `ss -lntp`. If occupied, choose another unused loopback port and substitute it throughout. The following commands create a separate persistent test directory; stop if it already contains an earlier test that must be retained. Use a root shell:

```bash
install -d -o caddy -g caddy -m 0700 /var/lib/ledgeros-acme-staging
install -d -o caddy -g caddy -m 0700 /var/lib/ledgeros-acme-staging/data /var/lib/ledgeros-acme-staging/config
```

Install the generated staging configuration. It reads the monitored email and DNS settings from step 5. If you selected another port, update only the test copy and verify its site address before starting.

```bash
check_ledgeros_site
install -o root -g caddy -m 0640 /srv/ledgeros/ops/staging.caddy /var/lib/ledgeros-acme-staging/Caddyfile
head -n 8 /var/lib/ledgeros-acme-staging/Caddyfile
```

Require successful checks and the selected hostname on the staging port with loopback binding. Stop if either differs.

```bash
systemd-run --wait --pipe --collect --property=User=caddy \
  --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
  --property=Environment=XDG_DATA_HOME=/var/lib/ledgeros-acme-staging/data \
  --property=Environment=XDG_CONFIG_HOME=/var/lib/ledgeros-acme-staging/config \
  /usr/bin/caddy validate --config /var/lib/ledgeros-acme-staging/Caddyfile --adapter caddyfile
systemd-run --unit=ledgeros-acme-staging --property=User=caddy \
  --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
  --property=Environment=XDG_DATA_HOME=/var/lib/ledgeros-acme-staging/data \
  --property=Environment=XDG_CONFIG_HOME=/var/lib/ledgeros-acme-staging/config \
  /usr/bin/caddy run --config /var/lib/ledgeros-acme-staging/Caddyfile --adapter caddyfile
journalctl -u ledgeros-acme-staging.service -n 100 --no-pager
```

Run the start command only after validation succeeds. Check the journal for successful certificate acquisition and no DNS permission or propagation errors. A transient systemd service does not automatically return after a reboot: restart it with the same start command and the same test storage if needed. It must stay running through the renewal window to demonstrate automatic renewal.

Inspect the certificate served by the test listener; retry after issuance completes:

```bash
openssl s_client -connect 127.0.0.1:18443 -servername "${APP_HOST:?}" </dev/null 2>/dev/null | openssl x509 -noout -subject -issuer -serial -dates -ext subjectAltName -checkhost "$APP_HOST"
```

Require the exact installed DNS name in the SAN list and a matching hostname result. Check `systemctl status ledgeros-acme-staging.service` and `journalctl -u ledgeros-acme-staging.service --no-pager` for successful certificate acquisition; errors mentioning permission denied, propagation or challenge failure mean stop and correct the cause. Then check cleanup:

```bash
dig @8.8.8.8 CNAME "_acme-challenge.${APP_HOST:?}"
dig @8.8.8.8 TXT ledgeros.acme.forteresources.com
```

The alias should remain and the temporary TXT should disappear after propagation; coordinate with the zone owner if it remains. Record the hostname, staging issuer, serial, expiry, time and journal evidence. The staging chain is intentionally untrusted, so this is an inspection, not a trust test. The successful challenge demonstrates that this credential could create the TXT record; confirm successful cleanup in the journal and with the zone administrator. An empty TXT response after cleanup is normal. Check the public CNAME and delegated zone from step 3 if propagation fails; review the Caddy journal and Cloud DNS audit logs for denied operations without sharing credentials. A config validation alone does not test API permissions.

Keep the test instance and its isolated storage running until Caddy automatically renews it. Record a later certificate serial and expiry and the corresponding renewal log, and confirm cleanup again. This can take weeks: mark renewal **pending** until observed; never report initial issuance or a forced new issuance as automatic renewal. Monitor the test service while waiting. The production site may be activated after successful staging issuance if its owner accepts renewal as pending, but production acceptance remains pending until renewal is demonstrated and the other acceptance checks pass.

After collecting evidence, stop the test with `systemctl stop ledgeros-acme-staging.service`. The Caddy owner should securely dispose of `/var/lib/ledgeros-acme-staging` under the organization's retention policy; it contains a staging private key. Do not remove production Caddy storage. For credential rotation, test the replacement first using a separately protected test environment file pointing to the replacement credential and a fresh isolated staging data directory. Then install the replacement, restart the shared service in an agreed window, confirm health, and revoke the old key only after the replacement succeeds. If compromise is suspected, revoke promptly and coordinate recovery instead of retaining the compromised key. Record the key ID and revocation, never the key contents.

**Completion record.** One-time: record the authoritative parent and editor, conflict/DNSSEC review, project ID and billing owner, assigned NS and verified public SOA, CNAME target, IAM scope acceptance, credential recovery owner, module build versions, and staging issuance/cleanup evidence. Automatic operations: Caddy uses its protected credential and persistent ACME account to renew and clean up TXT records. Record observed staging renewal separately from initial issuance, plus trusted production HTTPS, denied-network and restart checks below. Mark each unobserved item **pending**; do not include secrets in the record.

### Step 7. Activate the LedgerOS site in shared Caddy

Run these commands on Ubuntu in the root shell after the [local backend check](#start-and-test-the-local-gateway-backend) passes. The first command makes systemd reread the service settings. The second checks the Caddyfile with the same user and DNS settings the service will use.

```bash
systemctl daemon-reload
check_ledgeros_site
systemd-run --wait --pipe --collect --property=User=caddy \
  --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
  /usr/bin/caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
```

Continue when the validation command reports success. If it reports an unknown DNS provider, check the binary in step 4. If it reports a missing project, target or credential file, check the settings in step 5. Validation checks the configuration. The certificate test below confirms that issuance succeeded and that Caddy can reach LedgerOS.

Enable Caddy to start automatically after an Ubuntu reboot:

```bash
systemctl enable caddy.service
```

Then apply the configuration using the one command that matches the current service:

| Current state | Run on Ubuntu |
|---|---|
| Caddy is stopped | `systemctl start caddy.service` |
| Caddy is running and you changed only the site configuration | `systemctl reload caddy.service` |
| Caddy is running and you changed the binary or service environment | `systemctl restart caddy.service` during the agreed maintenance window for the shared proxy |

Check the service and its recent logs. If a custom binary was installed, check the running process after the agreed restart:

```bash
systemctl show caddy.service -p ExecStart -p MainPID
readlink -f /proc/MAIN_PID/exe
readlink -f /usr/bin/caddy
```

Replace `MAIN_PID` with the nonzero number reported above. The resolved executable should match the reviewed custom binary. If it does not, stop and involve the Caddy owner. The earlier `list-modules` check identifies modules in that binary; it does not inspect a different running process.


```bash
systemctl is-active caddy.service
journalctl -u caddy.service -n 100 --no-pager
```

Expect `active`. A running service may still be waiting for the certificate issuer to see the TXT record. If the log reports a DNS permission error, send the error to the Google Cloud administrator. If it reports a TXT lookup timeout, have the Caddy and domain administrators check public DNS and outgoing traffic from Ubuntu. A missing TXT record after successful issuance is normal because Caddy removes the temporary record.

Check the running route through the local administration endpoint. Expect `Configuration checks passed`. If it fails, verify which configuration the service loaded.

```bash
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json --imported-site /etc/caddy/sites/ledgeros.caddy
```

**Check HTTPS from Ubuntu.** This command gives curl the VM's address directly. It still checks that Caddy presents a trusted certificate for the installed hostname.

```bash
curl --fail --show-error --resolve "${APP_HOST:?}:443:172.16.1.20" "https://${APP_HOST:?}/api/v1/health/"
```

Expect `{"status":"ok"}`. A certificate error points to HTTPS or certificate issuance. An HTTP 502 means Caddy is answering but the backend needs attention. Repeat the [local backend check](#start-and-test-the-local-gateway-backend) and review Caddy and gateway logs.

Run `ss -lntp` on Ubuntu and confirm that Caddy listens on `172.16.1.20:443`. Run `dc port gateway 8080` to confirm the backend is still on `127.0.0.1:18080`. Then test through normal DNS from a client device.

### Check from an approved client device

Run these checks from an approved LAN device, then repeat them from an approved VPN device. These commands use each device's normal DNS and certificate trust settings.

```bash
curl --fail --show-error "https://${APP_HOST:?}/api/v1/health/"
curl --head "https://${APP_HOST:?}/admin/login/"
curl --head "https://${APP_HOST:?}/static/admin/css/base.css"
```

Expect health status `ok`, HTTP 200 for the login page and HTTP 200 for the stylesheet. For this setup, the certificate should validate using the device's normal trust settings. Stop and investigate if curl or the browser reports a certificate error.

Open the Admin URL in a browser. Confirm that login works, the page is styled correctly, and logout works. If the Ubuntu HTTPS check passed but the client cannot connect, repeat the DNS check in step 1. If the address is correct, have the network administrator check the client's access to TCP 443. If an integration uses LedgerOS, verify certificate trust from that integration as well.

### Check denied paths and restart behavior

Ask the network team to test port 443 from guest networks, disallowed VPN paths and outside the organization. Those connections must fail. From remote clients, ports 80, 18080, 2019, 8000 and 5432 must also be unavailable. Include IPv6 checks to rule out an unintended path. Use the network team's approved port-check tools and record the results.

On Ubuntu, inspect listeners and the running containers:

```bash
ss -lntp
dc ps
```

Check that no unrelated development container publishes the database or port 8000. The published-address listing alone cannot prove that denied clients are blocked.

During a planned acceptance window, pause test users/integrations and backups using [Pause backups for maintenance](#pause-backups-for-maintenance). Do not improvise restart tests on an active accounting system. On Ubuntu, restart Docker:

```bash
systemctl restart docker.service
systemctl status ledgeros.service caddy.service --no-pager
dc ps
```

Repeat the approved-client HTTPS checks and have the network team repeat denied-network checks. Before release, confirm from an approved client that a supplied `X-Forwarded-Proto: http` header does not cause a redirect or failure on an HTTPS health request. This checks that Caddy replaces client-supplied forwarding headers. Stop and investigate if service or restrictions do not recover.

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
| Network | Approved clients reach 443; denied networks cannot; ports 80, 18080, 2019, 8000 and 5432 unavailable remotely |
| Production settings | Running preflight passed; `server_settings` active; debug disabled |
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

Complete the [isolated staging test](#test-dns-authorization-and-certificate-renewal-in-staging) and record actual renewal evidence before production acceptance. Monitor the certificate served to clients. Keep Caddy's configuration, DNS credential and persistent certificate data in its protected recovery set. Record zone ownership, project ID, target, CNAME and secure credential recovery location. Recheck production renewal and alerts after credential rotation. Use monitoring on another host so that a powered-off server is detected. Record the monitoring jobs, time zone, recipients and escalation contacts. Detect missing runs as well as explicit failures. Approve the schedules against the acceptable data loss and downtime in the worksheet.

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

- `/srv/ledgeros/ops`, including settings, secrets and installed service templates.
- Shared Caddy configuration, persistent certificate storage, delegated zone and Google Cloud DNS credential recovery details from the proxy administrator.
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
dc stop gateway web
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

This rehearsal uses separate containers, networks and database storage. It must not overwrite production. Use the source release, application image, settings and PostgreSQL 16 version matching the selected backup. Never start `gateway` or integrations in the drill; the loopback port is reserved for the real service.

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
4. On a replacement server, securely recover secrets, certificate and renewal configuration. Restore the shared Caddy configuration and certificates, then configure the host firewall, boot services and backup schedule. Confirm private addressing and DNS. The drill procedure starts only its isolated database and one-off Web checks; a replacement service must complete the normal HTTPS and network validation before cutover.
5. Obtain the designated operator/accountant's cutover approval. Switch the intended DNS/address routing if necessary and verify the recovered service from approved and denied networks.
6. Reconcile source-system submissions after the restored checkpoint. Older request records may omit operations that succeeded later. The accountant must identify missing operations and preserve original identities where appropriate; do not replay all submissions blindly.
7. Reopen access, resume integrations and backup scheduling, and record actual downtime, data loss, reconciliation and follow-up work.

Never restore over the only live database copy or remove volumes as an exploratory fix. For migration from the previous macOS installation, use a verified PostgreSQL 16 logical backup/restore and reconciliation. Do not copy Docker Desktop's virtual-machine files to Ubuntu or load opening balances a second time.

## Upgrade and roll back

Shared Caddy has its own release and reload procedure. If the LedgerOS site fragment changes, have the proxy administrator merge, validate and reload it separately. Retain the previous site fragment with the protected recovery set.

### Change or adopt a hostname

This procedure covers the shared Caddy package, including a manually corrected installation without `ops/hostname`. Use it to adopt the working name or change it. An earlier installation terminating TLS in Nginx requires a separate migration.

1. Record the old name, release, DNS records, proxy settings and client URLs. Plan a maintenance window with the Caddy owner. Pause integrations, writes and scheduled backups. [Capture a recovery checkpoint](#capture-a-recovery-checkpoint), leaving the database running. Keep the same project and volumes. Select the reviewed release containing the hostname installer. Run each command separately and stop on failure.
2. In the Ubuntu root shell, with `dc` defined, save the existing configuration outside Caddy's import directory. Keep the printed path private. If the site uses a different import path, substitute it throughout. If the site has never been imported, skip the copy of that file and record its absence.

```bash
SAVED=$(mktemp -d /srv/ledgeros/backups/hostname-XXXXXXXX)
printf '%s\n' "${SAVED:?}"
cp -a /srv/ledgeros/ops "$SAVED/ops"
cp -a /etc/caddy/sites/ledgeros.caddy "$SAVED/imported.caddy"
```

Check that the copies exist. For a first upgrade, compare the two installed Python helpers with the reviewed versions. Setup preserves existing scripts. Merge local changes if present. For stock scripts install the reviewed pair together.

```bash
TEMPLATES=/srv/ledgeros/release/deploy/ubuntu/templates
diff -u /srv/ledgeros/ops/deployment_config.py "$TEMPLATES/deployment_config.py"
diff -u /srv/ledgeros/ops/preflight.py "$TEMPLATES/preflight.py"
install -m 0644 "$TEMPLATES/deployment_config.py" /srv/ledgeros/ops/deployment_config.py
install -m 0700 "$TEMPLATES/preflight.py" /srv/ledgeros/ops/preflight.py
```

A diff exit of 1 indicates differences for review. Resolve read errors before continuing. For existing boot units merge `ExecStartPre=/usr/bin/python3 /srv/ledgeros/ops/preflight.py --config-only` into the service section of both the installed ops unit and the systemd copy, then run `systemctl daemon-reload`. Setup preserves both copies. This check runs on LedgerOS unit startup. Docker restart policies and shared Caddy can start independently, so keep the maintenance window coordinated.

3. Set the approved name once and verify internal DNS and the public challenge CNAME as in steps 1 and 3. Keep the old DNS records available for rollback. Confirm the separate project and delegated target with the DNS owner. Use the existing corrected name for adoption. Run only one installer at a time.

```bash
APP_HOST=books.example.net
python3 /srv/ledgeros/release/deploy/ubuntu/setup.py --change-hostname "${APP_HOST:?}"
APP_HOST=$(cat /srv/ledgeros/ops/hostname)
printf '%s\n' "$APP_HOST"
cmp "$SAVED/ops/runtime.env" /srv/ledgeros/ops/runtime.env
python3 /srv/ledgeros/ops/preflight.py
```

Require the selected name, silent `cmp` and successful preflight. The installer reports changed directives, backs up existing hostname files, and preserves unrelated settings. If interrupted, rerun with the same intended name before starting services. For ambiguous directives, compare the named file with the release template and resolve local edits first. Preserve the original recovery copy.

4. Review the difference between the imported site and `ops/ledgeros.caddy`. Merge any customizations into the installed fragment, keeping the single new site address. Repeat [step 6](#step-6-add-the-ledgeros-site-to-caddy) to install only that site and check the complete configuration. Check the staging contact in step 5. Recreate web first so the gateway resolves its current address.

```bash
dc up -d --no-deps --no-build --pull never --force-recreate --wait web
dc run --rm --no-deps gateway nginx -t
dc up -d --no-deps --no-build --pull never --force-recreate --wait gateway
python3 /srv/ledgeros/ops/preflight.py --running --imported-site /etc/caddy/sites/ledgeros.caddy
```

Require healthy web, successful Nginx validation and `Preflight passed`. Repeat [isolated staging](#test-dns-authorization-and-certificate-renewal-in-staging) for the new name with fresh test storage. Follow [step 7](#step-7-activate-the-ledgeros-site-in-shared-caddy) to reload the reviewed site or restart for service environment or binary changes. Verify trusted HTTPS, login and static assets from approved clients. Update integrations, bookmarks and monitoring. Confirm the original database volume and accounting checkpoint before resuming writes and backups. Retire old DNS records only with owner approval after cutover.

**Rollback.** Keep writes paused. Recover the original release and the saved ops directory as a complete set, moving the failed directory aside first. Restore the prior LedgerOS site from `imported.caddy` or withdraw the newly added fragment if previously absent. Restore any changed unit, DNS, service environment and client settings. Recreate web then gateway with the prior configuration. Validate and reload the shared proxy with its owner and check the old trusted URL and books before resuming. A hostname change requires no database restore.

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

Schedule downtime. Pause users, integrations and the backup timer; wait for active requests and backups. Capture a verified recovery checkpoint. Keep `db` running and `gateway`/`web` stopped.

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
dc run --rm --no-deps gateway nginx -t
dc up -d --no-build --pull never --force-recreate gateway
dc ps
```

Recreating `gateway` after `web` ensures Nginx resolves the current application-container address. Require healthy `db`/`web`, running `gateway`, expected migration status and successful configuration tests.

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
| Browser opens another website | On the client: `dig +short A "${APP_HOST:?}"` and the corresponding AAAA query | Compare with the assigned address. Ask the DNS administrator to check browser secure DNS, VPN policies and caches. |
| Certificate warning | On Ubuntu: `journalctl -u caddy.service -n 100 --no-pager` | Check the served certificate name, expiry and chain. Review the public CNAME and target delegation, Cloud DNS project access, TXT propagation and ACME issuance with the Caddy administrator. Do not bypass the warning for acceptance. |
| Connection refused or timed out | `systemctl status docker ledgeros caddy --no-pager` and `dc ps` | Check server reachability, address binding, port conflicts and firewall/network rules. Compare approved and denied clients. |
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

For DNS diagnosis only, an approved client can bypass DNS while retaining certificate verification. Replace the example IP with the assigned address:

```bash
curl --resolve "${APP_HOST:?}:443:172.16.1.20" "https://${APP_HOST:?}/api/v1/health/"
```

If this works but the normal URL does not, investigate DNS. A successful response still does not prove denied networks are blocked.

## Record the deployment handoff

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

The readable runbook and repository checks do not certify an actual Ubuntu installation. Mark unexecuted checks as **pending**. Before accepting production service, demonstrate trusted HTTPS, denied-network behavior across Docker/server restarts, certificate renewal, backup scheduling and encrypted off-host restoration on the target installation. Record outstanding application limitations from the PRD and the owner's decision about them.
