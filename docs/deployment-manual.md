# LedgerOS Ubuntu Server Deployment Manual

Docker Engine on Ubuntu Server with internal HTTPS access  
Revised draft edition 30 November 2026

Deploy LedgerOS on an Ubuntu Linux server, with users accessing **`https://forteresources.com/admin/`** from approved internal networks. Internal DNS resolves `forteresources.com` to the server. An Nginx container terminates HTTPS and forwards requests to Gunicorn; PostgreSQL stores the books in a persistent Docker volume. Only HTTPS is published to clients. Start with loopback-only access, complete the network controls, then explicitly enable internal client access on the server's private IPv4 address.

This manual is for the person administering Ubuntu, Docker, networking, certificates, and recovery. The reference platform is Ubuntu Server 24.04 LTS with rootful Docker Engine, the Compose plugin, and Docker's iptables firewall backend. Commands run on the Ubuntu host unless a container is specified. This is a proposed deployment runbook; the reference files must be created and accepted on the target server. The repository's default Dockerfile and Compose file remain development configurations.

Application accounting limitations remain those in the [product specification](PRD.md). Bookkeeping operations are described in the [user manual](user-manual.md). Deployment does not correct application authorization, accounting, reporting, or retry defects.

## Contents

1. [Deployment decisions and responsibilities](#deployment-decisions-and-responsibilities)
2. [Prepare Ubuntu Server](#prepare-ubuntu-server)
3. [Configure internal DNS and network access](#configure-internal-dns-and-network-access)
4. [Obtain and maintain a trusted certificate](#obtain-and-maintain-a-trusted-certificate)
5. [Prepare the deployment files](#prepare-the-deployment-files)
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
| Client URL | `https://forteresources.com`; application entry `/admin/` |
| Hosting | One maintained Ubuntu Server host running Docker Engine and Linux containers |
| Books | One accounting deployment and one agreed currency |
| Network | Approved internal client subnets; no public application exposure |
| Server address | Stable private IPv4 address on the approved internal network |
| Certificates | Publicly trusted certificate using DNS validation, or organizational CA trusted by every client |
| Recovery | Named primary and backup operator, approved backup frequency, retention, recovery point and recovery time targets |
| Startup | Docker and deployment systemd services enabled at boot; tested disk-unlock and recovery procedure |
| Integration | Named clients, scoped credentials, internal HTTPS URL, controlled retry behavior |

Before execution, record the named sudo administrators, deployment root, Ubuntu release/architecture, private IP, approved client/management subnets, firewall backend, internal resolver, DNS provider, certificate authority and renewal method, image digests, release ID, approved Gunicorn version, backup destination and encryption tool, RPO/RTO, and primary/backup operator. Values are site inputs, not facts inferred by this manual. Domain ownership, DNS changes, firewall changes and certificate issuance must be handled by their authorized administrators.

Assume the organization controls `forteresources.com` and can arrange internal DNS and certificate issuance. Confirm that with the domain owner before making changes. The domain's existing public website, DNS records and email services must be considered in the internal DNS design. No change to public web hosting is required for this internal installation.

```mermaid
flowchart LR
    C[Approved internal clients] -->|HTTPS 443 forteresources.com| N[Nginx container]
    N -->|HTTP on private container network| W[Gunicorn and Django]
    W -->|Private database network| D[PostgreSQL 16]
    D --> V[Persistent database volume]
```

The HTTP hop inside Docker is deliberate; client access remains HTTPS. The application and database have no published host ports. Restrict other local applications and users: Docker administration and access to its VM/storage provide privileged access to the books.

## Prepare Ubuntu Server

1. Install Ubuntu Server 24.04 LTS on a supported amd64 or arm64 server, with reliable power, monitored storage and a console recovery path. For a VM, include hypervisor restart and storage availability in the plan. Confirm the selected release/architecture against [Docker's Ubuntu installation instructions](https://docs.docker.com/engine/install/ubuntu/).
2. Create named administrative accounts with sudo and SSH keys. Test a second session and console recovery before restricting SSH or enabling a default-deny host firewall. Permit SSH only from approved management networks. Keep application user accounts separate from host administrators. Review [Ubuntu's security guidance](https://ubuntu.com/server/docs/how-to/security/).
3. Assign a stable private IPv4 address, internal DNS resolvers and synchronized time. Check `ip -br address`, `ip route`, `timedatectl status`, `uname -m` and `/etc/os-release`. Record actual interfaces; examples use `192.168.50.20` and client subnet `192.168.50.0/24` and must be adapted.
4. Install Docker Engine from Docker's signed apt repository using the official procedure, including `docker-ce`, `docker-ce-cli`, `containerd.io`, `docker-buildx-plugin` and `docker-compose-plugin`. Do not install Docker Desktop or mix Ubuntu's `docker.io` package with the Docker CE instructions. Install host tools required here: `git`, `curl`, `ca-certificates`, `openssl`, `dnsutils`, `iptables`, `util-linux` and GNU core utilities.
5. Enable boot startup with `sudo systemctl enable --now docker.service containerd.service`. Verify `sudo docker version`, `sudo docker compose version` and `sudo systemctl is-active docker`. Record versions and rootful daemon context. Docker-group membership is effectively root access; this runbook uses a controlled sudo/root shell rather than granting broad group membership. See [Docker Linux post-installation guidance](https://docs.docker.com/engine/install/linux-postinstall/).
6. Allocate and measure capacity. A small installation might start with 4 CPUs and 8 GB RAM, with sufficient disk for data, images, growth and backup staging. These are planning values, not a tested workload guarantee. Measure report times, memory and concurrent use before acceptance. Disable host sleep/suspend under the organization's server policy.

Use `sudo -i` for the root-owned deployment operations below. Keep that session limited to administration. System services start without a desktop login. Encrypted root/data disks may still require console or managed remote unlock at boot; document and rehearse that dependency rather than disabling encryption. Record the restart behavior after power loss and prove it meets RTO.

Monitor the filesystems holding `/srv/ledgeros`, Docker's actual data root from `docker info --format '{{.DockerRootDir}}'`, and backup staging. Named volumes are local persistent data, not backups. Preserve the Docker data root and accounting volumes during troubleshooting. Do not disable AppArmor globally to solve a bind-mount error.

## Configure internal DNS and network access

### Resolve the required name internally

1. Reserve the server's private address. In examples, `192.168.50.20` is illustrative; replace it everywhere with the assigned address.
2. Configure the internal resolver to answer the exact name `forteresources.com` with that address. Have the DNS administrator choose a split-DNS/host-override implementation that preserves other required domain records. An authoritative internal zone containing only one A record can unintentionally hide public MX, TXT, and subdomain records.
3. Ensure approved clients use that resolver. Check browser secure-DNS settings, VPN DNS policies and resolver caches if browser results differ from Terminal.
4. Define IPv6 deliberately. This reference publishes IPv4 only. Do not return a conflicting internal/public AAAA answer that sends clients elsewhere; preserve unrelated DNS records as required.
5. Keep the public application address/routing unchanged unless the domain owner separately authorizes a change. Do not point public DNS at the server as a method of granting access.

From a second approved client, run:

```bash
dig +short A forteresources.com
dig +short AAAA forteresources.com
```

Verify the A answer is the assigned private address and the AAAA behavior agrees with the design. A temporary hosts-file entry can diagnose DNS, but it is not the managed DNS solution for the user population. `www.forteresources.com` is not included in this design; neither its name nor its certificate is implied.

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

For the specified Docker **iptables backend**, create `ops/firewall.sh` after preparing the directory below. The example allows one approved client CIDR. Replace both values; for multiple CIDRs have the network administrator supply a reviewed equivalent policy rather than repeatedly adding mutually conflicting deny rules.

```bash
#!/bin/bash
set -euo pipefail
LEDGEROS_LAN_IP=192.168.50.20
LEDGEROS_CLIENT_CIDR=192.168.50.0/24
/usr/sbin/iptables -w -nL DOCKER-USER > /dev/null
rule=(-p tcp -m conntrack --ctdir ORIGINAL --ctorigdst "$LEDGEROS_LAN_IP" --ctorigdstport 443 ! -s "$LEDGEROS_CLIENT_CIDR" -j DROP)
if ! /usr/sbin/iptables -w -C DOCKER-USER "${rule[@]}" 2>/dev/null; then
  /usr/sbin/iptables -w -I DOCKER-USER 1 "${rule[@]}"
fi
```

Docker has already translated destination addresses when `DOCKER-USER` is evaluated; conntrack matches the original host address/port. Original direction avoids filtering response traffic with the client's rule. The script is repeatable and does not flush unrelated rules. Inspect existing earlier rules and verify actual packet behavior; it is designed for Docker's default bridge/NAT model, not direct routing or host networking. Ubuntu's `iptables-nft` frontend is distinct from Docker's native nftables firewall backend. If the latter is selected, this script is not applicable: retain loopback and design/test the equivalent nftables policy. See [Docker with iptables](https://docs.docker.com/engine/network/firewall-iptables/).

Install the firewall boot service described under operations before LAN enablement. After every Docker restart, confirm the rule is present and denial still works. Do not disable Docker's firewall management or flush iptables to make connectivity work. The rule supplements the mandatory upstream ACL, which also covers any interval while Docker recreates its chains.

## Obtain and maintain a trusted certificate

The certificate must include the exact DNS name **`forteresources.com`** in its Subject Alternative Name and have a matching private key and valid chain. Browsers must trust its issuing CA. Access by raw IP will not satisfy this hostname requirement.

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

## Prepare the deployment files

### Directory layout and command convention

Use the root-owned deployment directory `/srv/ledgeros`. Keep secrets outside the source checkout and keep backups on a protected filesystem with sufficient capacity:

```text
/srv/ledgeros/
    release/                     approved repository checkout
    ops/
        compose.server.yml
        Dockerfile
        runtime.env
        server_settings.py
        api_clients.yml
        preflight.sh
        backup.sh
        recovery_snapshot.py
        firewall.sh
        nginx.conf
        tls/
            fullchain.pem
            privkey.pem
    backups/                     protected staging before off-device transfer
```

As root, create the base directories before installing the files:

```bash
install -d -o root -g root -m 0750 /srv/ledgeros
install -d -o root -g root -m 0700 /srv/ledgeros/ops /srv/ledgeros/ops/tls /srv/ledgeros/backups
```

Place the approved source checkout at `/srv/ledgeros/release`; record its revision. Make deployment files root-owned and not writable by application users. Secrets remain outside `release`. Do not paste secret-bearing `docker inspect` or expanded Compose output into tickets.

In the administrative root shell, define the helper:

```bash
export LEDGEROS_ROOT=/srv/ledgeros
dc() {
  docker compose --project-name ledgeros-server \
    --env-file "$LEDGEROS_ROOT/ops/runtime.env" \
    -f "$LEDGEROS_ROOT/ops/compose.server.yml" "$@"
}
```

All `dc` commands below use that separate file and stable project name. Do not combine it with the repository development Compose file: merging can retain database/web port exposure or development bind mounts. Do not use `make reset` or `docker compose down -v` on the accounting deployment; those operations can destroy volumes.

Shell variables can override Compose interpolation values from `--env-file`. Use a controlled administrative environment and clear conflicting exported variables before operating; verify effective configuration with the preflight and runtime checks below. Do not `source runtime.env` as shell code. See [Compose interpolation precedence](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/).

### Environment file

Create `ops/runtime.env` with mode `600`. Replace every `REPLACE_` value before building or starting. Use a secret manager or password generator; independent `openssl rand -hex 32` values are suitable for a database password and integration secret, and a longer generated value for Django's key. Hex avoids Compose interpolation and quoting surprises.

```dotenv
DJANGO_SETTINGS_MODULE=server_settings
DJANGO_SECRET_KEY=REPLACE_WITH_LONG_RANDOM_SECRET
DJANGO_ALLOWED_HOSTS=forteresources.com
DJANGO_DEBUG=0
POSTGRES_DB=ledgeros
POSTGRES_USER=ledgeros
POSTGRES_PASSWORD=REPLACE_WITH_RANDOM_DATABASE_PASSWORD
POSTGRES_HOST=db
POSTGRES_PORT=5432
LEDGEROS_API_CLIENTS_CONFIG=/run/ledgeros/api_clients.yml
LEDGEROS_API_CLIENT_FULL_SECRET=REPLACE_WITH_INDEPENDENT_RANDOM_SECRET
LEDGEROS_APP_IMAGE=ledgeros-server:REPLACE_WITH_RELEASE_ID
PYTHON_IMAGE=REPLACE_WITH_APPROVED_PYTHON_312_IMAGE_REFERENCE
POSTGRES_IMAGE=REPLACE_WITH_APPROVED_POSTGRES_16_IMAGE_REFERENCE
NGINX_IMAGE=REPLACE_WITH_APPROVED_NGINX_IMAGE_REFERENCE
GUNICORN_VERSION=REPLACE_WITH_APPROVED_VERSION
HTTPS_BIND_IP=127.0.0.1
```

Select maintained images matching the Ubuntu server architecture, record their tested digest references such as `repository:tag@sha256:...`, and use a reviewed exact Gunicorn version. Do not assume an image built on an Apple silicon Mac will run natively on an amd64 server; build/test the target platform or retain a verified multi-platform image. These placeholders intentionally do not select future untested releases. The application presently permits dependency ranges rather than providing a full lockfile. Retain the built image, resolved dependency inventory and base digests so an identical release can be restored without rebuilding against changed dependencies.

The proposed settings module below enforces production options. `DJANGO_DEBUG=0` alone cannot disable the repository's `local.py`, which sets DEBUG true directly. Ensure the active module is `server_settings`. Changing the PostgreSQL password environment variable after database initialization does not change the existing database role password; rotate the role and application configuration together during maintenance.

### Deployment settings module

Create `ops/server_settings.py`. It imports the existing production settings and adds deployment-specific requirements. It is mounted into the container; it does not modify accounting code.

```python
import os
from django.core.exceptions import ImproperlyConfigured
from config.settings.production import *  # noqa: F403

if len(os.environ.get("DJANGO_SECRET_KEY", "")) < 64:
    raise ImproperlyConfigured("Provide a production Django secret key.")
DEBUG = False
ALLOWED_HOSTS = ["forteresources.com"]
CSRF_TRUSTED_ORIGINS = ["https://forteresources.com"]
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
STATIC_URL = "/static/"
STATIC_ROOT = "/staticfiles"
```

The short HSTS duration is an initial policy for this exact host. Do not enable include-subdomains or preload without the domain owner's review. Review [Django's deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/) and [proxy-header settings](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header). Trusting the header is safe only when direct backend access is blocked and the proxy replaces client-provided values. The proxy configuration below does that. A trusted origin does not replace Django's CSRF token requirements.

The repository uses UTC. Confirm that server-current-date reversal/credit behavior is understood by the accountant, especially near local midnight. Do not silently change application date semantics as part of deploying the service.

### Application image

Create `ops/Dockerfile`:

```dockerfile
ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml manage.py ./
COPY apps ./apps
COPY config ./config
ARG GUNICORN_VERSION
RUN test -n "$GUNICORN_VERSION" \
    && python -c 'import tomllib; from pathlib import Path; print("\n".join(tomllib.loads(Path("pyproject.toml").read_text())["project"]["dependencies"]))' > /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt "gunicorn==$GUNICORN_VERSION" \
    && useradd --uid 10001 --create-home ledgeros \
    && mkdir /staticfiles \
    && chown ledgeros:ledgeros /staticfiles
USER ledgeros
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "60", "--error-logfile", "-"]
```

Use the Python 3.12 slim family, with its reviewed digest, for this Linux-container example. Dependencies are read from `pyproject.toml`; application modules run from `/app`, without relying on the repository's package-discovery behavior. The positive COPY list excludes the developer `.env`, Git history, local backups, and runtime certificate files from image layers. Do not replace it with `COPY .`. If dependency/build prerequisites differ on your selected architecture, resolve and test them in staging rather than adding development tools indiscriminately. Gunicorn serves the project's existing WSGI application; see its [run reference](https://gunicorn.org/run/). Worker count and timeouts require measurement for the actual workload.

### Standalone Compose configuration

Create `ops/compose.server.yml`:

```yaml
services:
  db:
    image: ${POSTGRES_IMAGE:?Set POSTGRES_IMAGE}
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${POSTGRES_DB:?Set POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER:?Set POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    networks: [database]
    healthcheck:
      test: [CMD-SHELL, 'pg_isready -U "$${POSTGRES_USER}" -d "$${POSTGRES_DB}"']
      interval: 5s
      timeout: 5s
      retries: 20
    logging:
      driver: json-file
      options: {max-size: "10m", max-file: "5"}

  web:
    image: ${LEDGEROS_APP_IMAGE:?Set LEDGEROS_APP_IMAGE}
    build:
      context: ../release
      dockerfile: ../ops/Dockerfile
      args:
        PYTHON_IMAGE: ${PYTHON_IMAGE:?Set PYTHON_IMAGE}
        GUNICORN_VERSION: ${GUNICORN_VERSION:?Set GUNICORN_VERSION}
    restart: unless-stopped
    env_file: runtime.env
    volumes:
      - ./server_settings.py:/app/server_settings.py:ro
      - ./api_clients.yml:/run/ledgeros/api_clients.yml:ro
      - staticfiles:/staticfiles
    networks: [application, database]
    depends_on:
      db: {condition: service_healthy}
    healthcheck:
      test:
        - CMD
        - python
        - -c
        - >-
          import json,urllib.request;
          r=urllib.request.Request('http://127.0.0.1:8000/api/v1/health/',headers={'Host':'forteresources.com','X-Forwarded-Proto':'https'});
          assert json.load(urllib.request.urlopen(r,timeout=3))['status']=='ok'
      interval: 10s
      timeout: 5s
      start_period: 20s
      retries: 6
    logging:
      driver: json-file
      options: {max-size: "10m", max-file: "5"}

  edge:
    image: ${NGINX_IMAGE:?Set NGINX_IMAGE}
    restart: unless-stopped
    ports: ["${HTTPS_BIND_IP:?Set HTTPS_BIND_IP}:443:443"]
    volumes:
      - ./nginx.conf:/etc/nginx/conf.d/default.conf:ro
      - ./tls:/etc/nginx/tls:ro
      - staticfiles:/staticfiles:ro
    networks: [application]
    depends_on:
      web: {condition: service_healthy}
    logging:
      driver: json-file
      options: {max-size: "10m", max-file: "5"}

networks:
  application: {}
  database:
    internal: true

volumes:
  postgres_data: {}
  staticfiles: {}
```

Only edge publishes a host port. The database network is private; edge does not join it. Runtime secrets reside in the environment and are visible to Docker administrators; `env_file` is not a secret vault. Volume names derive from the stable project name. Changing that name can produce an empty database that looks like lost books.

The web healthcheck checks the running server and database connection without disabling HTTPS redirects. Its forwarded header is supplied inside the container. It does not certify schema currency or accounting integrity. Edge waits for healthy web on Compose startup; this is not automatic recovery from later unhealthy states. Review [Compose startup ordering](https://docs.docker.com/compose/how-tos/startup-order/).

The PostgreSQL image's initialization user is a database superuser. This minimal reference uses that role for application connections and migrations. Record that privilege explicitly in the deployment review; an organization requiring separate runtime and migration roles must provision and test them before release. Do not assume naming the role `ledgeros` makes it unprivileged.

### HTTPS proxy configuration

Create `ops/nginx.conf`, using an approved official Nginx image compatible with this configuration:

```nginx
log_format ledgeros '$remote_addr $request_method $uri $status '
                    '$body_bytes_sent $request_time';

server {
    listen 443 ssl default_server;
    server_name forteresources.com;
    ssl_certificate /etc/nginx/tls/fullchain.pem;
    ssl_certificate_key /etc/nginx/tls/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    server_tokens off;
    client_max_body_size 2m;
    access_log /dev/stdout ledgeros;
    error_log /dev/stderr warn;

    if ($host != forteresources.com) { return 444; }

    location /static/ {
        alias /staticfiles/;
    }

    location / {
        proxy_pass http://web:8000;
        proxy_set_header Host forteresources.com;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 65s;
        proxy_next_upstream off;
    }
}
```

The log format omits query strings, request bodies, and authentication headers. Review error logs for sensitive content before sharing. Request size is an initial operating limit; raise it only for measured, approved integration needs. Do not enable proxy retries of accounting writes to mask timeouts. Preserve original paths and trailing slashes; they matter for signed integration requests. The upstream configuration follows [Nginx proxy directives](https://nginx.org/en/docs/http/ngx_http_proxy_module.html).

### Integration client registry

Initially create `ops/api_clients.yml` as:

```yaml
api_clients: []
```

This disables configured integration clients until intentionally provisioned. For each approved integration, add a distinct client ID, unquoted Boolean `enabled`, secret environment-variable reference, minimum scopes and allowed event types according to the [integration contract in the PRD](PRD.md#integration). Add its independent secret to `runtime.env`; recreate web when changing environment values. Omit `api_key_env` so the current optional API-key write bypass is not configured. Do not copy the repository's full-access example into production without review.

## Build and initialize

Perform the first deployment with no real accounting data and no client access until the acceptance checks pass. These commands assume the proposed files have been created and all placeholders replaced.

### Run preflight

Create `ops/preflight.sh` as follows and run it with `bash "$LEDGEROS_ROOT/ops/preflight.sh"`. It checks files without printing secrets. Supply image digests and the version from your release approval; resolving a placeholder is not approval of that dependency.

```bash
#!/bin/bash
set -euo pipefail
LEDGEROS_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
test "$(id -u)" -eq 0
for item in compose.server.yml Dockerfile runtime.env server_settings.py api_clients.yml nginx.conf firewall.sh tls/fullchain.pem tls/privkey.pem; do
  test -s "$LEDGEROS_ROOT/ops/$item"
done
if grep -q 'REPLACE_' "$LEDGEROS_ROOT/ops/runtime.env"; then
  printf '%s\n' 'Resolve runtime.env placeholders before starting.' >&2
  exit 1
fi
test "$(stat -c '%a' "$LEDGEROS_ROOT/ops/runtime.env")" = 600
test "$(stat -c '%a' "$LEDGEROS_ROOT/ops/tls/privkey.pem")" = 600
test -f "$LEDGEROS_ROOT/release/manage.py"
docker info > /dev/null
docker compose --project-name ledgeros-server \
  --env-file "$LEDGEROS_ROOT/ops/runtime.env" \
  -f "$LEDGEROS_ROOT/ops/compose.server.yml" config --quiet
openssl x509 -in "$LEDGEROS_ROOT/ops/tls/fullchain.pem" -noout -checkend 604800
printf '%s\n' 'Preflight passed. Verify certificate SAN, trust and network policy separately.'
```

Expected result: exit status zero and the final message. Any nonzero status stops this phase. `stat -c` is GNU/Linux syntax. The seven-day certificate check is an initial expiry margin; it does not validate hostname, chain trust or renewal. Confirm these separately. If the certificate is closer to expiry, renew it before installation.

Check ownership and host permissions: root owns `ops`, `backups`, environment and certificate key; private directories use mode `700`, environment/key use `600`. Mount the settings module and registry as root-owned mode `644` files so container UID 10001 can read them through their individual read-only mounts. Root-only parent directories protect them on the host. Keep scripts root-owned and not writable by other users. Bind mounts preserve Linux file permissions; verify UID access rather than weakening an entire directory. The Nginx master reads the root-only key through its read-only mount.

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
dc run --rm web python manage.py shell -c 'from django.conf import settings as s; assert not s.DEBUG; assert s.ALLOWED_HOSTS == ["forteresources.com"]; assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE; assert s.SECURE_SSL_REDIRECT; assert s.STATIC_ROOT == "/staticfiles"; print("Deployment settings verified")'
curl --fail --show-error --resolve forteresources.com:443:127.0.0.1 https://forteresources.com/api/v1/health/
```

Expected result: the settings verification message and a health response with status `ok`, using normal CA validation. Supply the approved CA bundle where organizational trust is not installed in the command-line client. The Nginx configuration test checks certificate/key compatibility; browser and integration trust remain separate acceptance checks.

Review all errors/warnings before continuing. `check --deploy` may flag intentionally disabled HSTS subdomain/preload options; document that policy rather than enabling domain-wide settings automatically. Migrations must be applied; a healthy DB does not prove that they are. Check that Admin CSS loads from `/static/` before handoff. Static files are generated into a volume and served by Nginx because Gunicorn does not provide Django's development static serving.

Create individual staff accounts with the required Admin model permissions. Reserve superuser use for administration. Current core API authorization is broader than Admin permission checks; limit application accounts to authorized accounting operators and review the PRD's access defect before granting nonstaff access. Do not treat internal networking as a substitute for user authentication.

Have the accountant approve chart, periods, currency and cutover plan before real postings. A technical deployment test must not create disposable journals in the live accounting database. Run application tests against an isolated staging database using the repository's development/test environment and `scripts/check.sh`, never against the production database by improvising test settings.

## Validate before releasing access

### Enable approved internal clients

1. Install and start the firewall unit under operations, record upstream ACLs and approved/denied segments, and confirm no public forwarding or tunnel exists. Verify `iptables -w -S DOCKER-USER` includes the reviewed restriction.
2. Change `HTTPS_BIND_IP` from `127.0.0.1` to the assigned private IPv4, for example `192.168.50.20`, in `runtime.env`. It must match `firewall.sh` and be present on the server. Clear any conflicting exported `HTTPS_BIND_IP` in the operating shell.
3. Run `dc config --quiet`, then `dc up -d --force-recreate edge` to apply the port mapping. A simple container restart does not update published-port configuration.
4. Perform both approved-client and denied-segment tests immediately. If an unintended path reaches 443, set `HTTPS_BIND_IP=127.0.0.1` and recreate edge again while investigating.

The configured mapping can be inspected with `dc port edge 443`. It must report the assigned private address, not `0.0.0.0` or `[::]`. Actual client eligibility is established by network/firewall tests, not by that listing. Record denial results again after a Docker restart and a full server reboot.

Run the following from a second approved internal client with normal DNS and normal certificate verification:

```bash
curl --fail --show-error https://forteresources.com/api/v1/health/
curl --head https://forteresources.com/admin/login/
curl --head https://forteresources.com/static/admin/css/base.css
```

Expect health `{"status":"ok"}`, a valid login response, and HTTP 200 for static CSS. An organizational CA may require installing its root in the CLI trust store or supplying the approved CA bundle with `--cacert`; do not accept `curl -k` as evidence. Where DNS diagnosis is needed, use `curl --resolve forteresources.com:443:192.168.50.20 https://forteresources.com/api/v1/health/` with the actual IP; this preserves hostname and certificate checks while bypassing DNS.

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

Create root-owned mode `644` unit files under `/etc/systemd/system`. Create `ledgeros-firewall.service` first; `ops/firewall.sh` must be installed, root-owned, not writable by others and adapted to the actual private IP and approved CIDR.

```ini
[Unit]
Description=LedgerOS Docker forwarding restriction
Requires=docker.service
After=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/bash /srv/ledgeros/ops/firewall.sh

[Install]
WantedBy=docker.service
```

Then create `ledgeros.service`. Enable it only after initial migrations, static collection, certificate validation and loopback health checks have succeeded. It starts the already built release and never performs migrations on boot.

```ini
[Unit]
Description=LedgerOS accounting containers
Requires=docker.service ledgeros-firewall.service
Wants=network-online.target
After=docker.service ledgeros-firewall.service network-online.target
PartOf=docker.service
RequiresMountsFor=/srv/ledgeros

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/srv/ledgeros/ops
ExecStart=/usr/bin/docker compose --project-name ledgeros-server --env-file /srv/ledgeros/ops/runtime.env -f /srv/ledgeros/ops/compose.server.yml up -d --no-build --pull never --wait --wait-timeout 120
ExecStop=/usr/bin/docker compose --project-name ledgeros-server --env-file /srv/ledgeros/ops/runtime.env -f /srv/ledgeros/ops/compose.server.yml stop
TimeoutStartSec=180
TimeoutStopSec=120

[Install]
WantedBy=multi-user.target
```

The services use the rootful daemon's default local socket and `/usr/bin/docker`. Verify that location and context on the server. Keep the selected images available locally or load the approved archives before enabling boot. Configure the appropriate network wait-online service for the server's network manager, and include the Docker data filesystem in boot/mount dependencies if it is separately mounted. The upstream ACL must remain protective while Docker restarts its containers before these oneshot checks complete.

```bash
systemd-analyze verify /etc/systemd/system/ledgeros-firewall.service /etc/systemd/system/ledgeros.service
systemctl daemon-reload
systemctl enable --now ledgeros-firewall.service ledgeros.service
systemctl status ledgeros-firewall.service ledgeros.service --no-pager
journalctl -u ledgeros.service -u ledgeros-firewall.service -n 100 --no-pager
```

Require successful validation/startup and then verify HTTPS and network denial remotely. `active (exited)` describes successful oneshot execution, not continuous application health. Docker restart policies handle container process exits; independent monitoring detects unhealthy services. `systemctl stop ledgeros.service` is the normal planned stop; use `systemctl start ledgeros.service` to resume. If containers were manually stopped while the unit remained active, `systemctl restart ledgeros.service` reapplies desired state. Manual inspection through `dc` remains available.

### Schedule local backups with systemd

After installing and testing `ops/backup.sh` from the next section, create `ledgeros-backup.service`:

```ini
[Unit]
Description=LedgerOS local database backup
Requires=docker.service
After=docker.service ledgeros.service
RequiresMountsFor=/srv/ledgeros/backups

[Service]
Type=oneshot
User=root
UMask=0077
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WorkingDirectory=/srv/ledgeros
ExecStart=/usr/bin/flock -n /run/ledgeros-backup.lock /bin/bash /srv/ledgeros/ops/backup.sh
TimeoutStartSec=1800
```

Create `ledgeros-backup.timer` for a nightly initial policy. Approve a more frequent schedule if required by RPO.

```ini
[Unit]
Description=LedgerOS nightly backup schedule

[Timer]
OnCalendar=*-*-* 02:00:00 UTC
Persistent=true
RandomizedDelaySec=300
Unit=ledgeros-backup.service

[Install]
WantedBy=timers.target
```

```bash
systemd-analyze verify /etc/systemd/system/ledgeros-backup.service /etc/systemd/system/ledgeros-backup.timer
systemctl daemon-reload
systemctl start ledgeros-backup.service
systemctl status ledgeros-backup.service --no-pager
systemctl enable --now ledgeros-backup.timer
systemctl list-timers ledgeros-backup.timer --all
journalctl -u ledgeros-backup.service -n 50 --no-pager
```

Require a completed test backup and checksum before enabling the timer. A successful oneshot backup normally returns to `inactive (dead)` with exit status zero. `Persistent=true` catches up a missed calendar run after the timer becomes available; it does not make a powered-off host run jobs. Connect service failures and missing off-host receipts to the monitoring system. The local timer does not provide encryption or off-host transfer; provision and test that separate monitored stage. The lock prevents overlapping scheduled/manual service invocations. Use `systemctl stop ledgeros-backup.timer` during write freezes and verify an already running backup service has finished before proceeding. See the [systemd timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) and [service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html) references.

## Back up and restore

### Backup scope and schedule

Back up the PostgreSQL database, protected deployment configuration, secret recovery material, certificates/renewal configuration, source revision, exact application image and dependency inventory. Include application request/idempotency records with the books; restoring only journals destroys evidence needed to prevent duplicate submissions. Static files can be regenerated from the matching release.

Agree backup frequency with the owner of the books. A nightly backup can lose up to approximately a day's work; if that is unacceptable, increase frequency or implement a separately designed database recovery strategy. Retain encrypted off-host copies with tested decryption access. A backup on the same server, a Docker volume, or an untested VM snapshot is insufficient recovery evidence.

### Create a logical database backup

Create `ops/backup.sh`. It uses the PostgreSQL container's matching tools, exits on failure and only gives a completed dump its `.dump` extension after archive validation. A failed run can leave a staging file for investigation; it must not be treated as a completed backup.

```bash
#!/bin/bash
set -euo pipefail
umask 077
LEDGEROS_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
dc() {
  docker compose --project-name ledgeros-server \
    --env-file "$LEDGEROS_ROOT/ops/runtime.env" \
    -f "$LEDGEROS_ROOT/ops/compose.server.yml" "$@"
}
mkdir -p "$LEDGEROS_ROOT/backups"
stage="$(mktemp "$LEDGEROS_ROOT/backups/ledgeros-$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")"
dc exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$stage"
test -s "$stage"
dc exec -T db pg_restore --list < "$stage" > /dev/null
final="$stage.dump"
mv "$stage" "$final"
sha256sum "$final" > "$final.sha256"
printf 'Local backup complete: %s\n' "$final"
```

Run `bash "$LEDGEROS_ROOT/ops/backup.sh"`; require exit status zero and the completion message. Select the exact completed file for recovery with `export LEDGEROS_BACKUP_FILE=/absolute/path/to/the-selected.dump`. Do not select the newest filename without checking the job record. The checksum file records the original absolute path; after transferring the dump, compute its hash at the new location and compare the digest value.

Archive listing checks format readability, not restorability. Record timestamp, release/image, migration state, hash, exit status and last successful restore drill. Encrypt and transfer dump, checksum and protected recovery configuration off-device with the approved backup tool, confirm transfer/decryption, and apply retention. A local script success does not establish off-device backup success. Do not put plaintext secrets in backup job logs. Preserve the script's nonzero exit status in the scheduler and alert on absent runs. Protect staging files with the same retention and access policy as completed dumps.

`pg_dump` provides a database-consistent snapshot while the database is in use, but a pre-upgrade/cutover backup should follow a write freeze so clients and external source systems share a known checkpoint. Review [PostgreSQL SQL dump and restoration guidance](https://www.postgresql.org/docs/16/backup-dump.html).

### Capture a recovery checkpoint

Create root-owned mode `644` `ops/recovery_snapshot.py` using the following read-only script, so container UID 10001 can read the mounted file. It fingerprints every Accounting application table, including idempotency/audit records, and records all account balances including inactive accounts. It prints hashes and balances, not request payloads or secrets. Its output is still confidential accounting evidence. It is a recovery comparison, not a certification that the source books were correct.

```python
import hashlib
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server_settings")
import django
django.setup()

from django.apps import apps
from django.db import connection, transaction
from apps.accounting.models import Account
from apps.accounting.selectors.balances import account_balance

result = {"tables": {}, "account_balances": []}
with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    for model in sorted(apps.get_app_config("accounting").get_models(), key=lambda m: m._meta.label):
        digest = hashlib.sha256()
        count = 0
        for row in model.objects.order_by("pk").values().iterator(chunk_size=500):
            encoded = json.dumps(row, sort_keys=True, default=str, separators=(",", ":")).encode()
            digest.update(encoded + b"\n")
            count += 1
        result["tables"][model._meta.label] = {"count": count, "sha256": digest.hexdigest()}
    for account in Account.objects.order_by("pk"):
        result["account_balances"].append({
            "id": account.pk,
            "code": account.account_code,
            "active": account.is_active,
            "balance": str(account_balance(account)),
        })
print(json.dumps(result, sort_keys=True, indent=2))
```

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
dr() {
  docker compose --project-name ledgeros-restore \
    --env-file "$LEDGEROS_ROOT/ops/runtime.env" \
    -f "$LEDGEROS_ROOT/ops/compose.server.yml" "$@"
}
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

1. Test the new source revision, dependencies, images, migrations, HTTPS/static behavior and relevant integrations in isolation. Review application defects and run the repository's container test suite.
2. Retain the old application image and config. Build/tag the new immutable application image and record `pip freeze` from it, for example `dc run --rm --no-deps web pip freeze`. Do not publish its environment values.
3. Schedule downtime, pause all writers and the backup timer, let active backup/request operations finish, and take a verified backup/checkpoint. Stop edge and web before applying migrations; keep db running.
4. Update the approved release checkout and selected image/configuration. Review `dc run --rm web python manage.py migrate --plan`, apply reviewed migrations, run checks and collectstatic, then start web and edge.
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
