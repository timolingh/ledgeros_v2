# DNS, Caddy and certificate lifecycle

[Return to the installation guide](../deployment-manual.md).

## Infrastructure entry and handoff

This module owns private/public DNS, Caddy and certificate lifecycle. Legacy phase numbers are retained for existing links; they describe infrastructure stages, not a requirement to repeat application setup. Use the [production runbook](../deployment-manual.md) for application installation, upgrade and acceptance.

**New infrastructure:** choose hostname/IP and approved network access in the runbook worksheet. Create the infrastructure helper below, complete DNS/IAM (Phase 5), and prepare Caddy (Phase 6). Site validation in 6.5–6.6 needs the application installer to have generated its fragment and preflight. Return to the runbook for local backend startup, then complete staging/activation here (Phases 9–10) and return for client/network acceptance.

**Existing working infrastructure:** inspect the actual private hostname/address, module-enabled Caddy, imported site, service environment and storage locations. Verify DNS resolves to the approved address; inspect current certificate SAN/expiry and renewal evidence. Compare the generated application fragment and actual upstream `127.0.0.1:18080`, then use Phase 10.3 for read-only effective-route and trusted-health checks once the backend is ready. Do not recreate zones/keys, reload unchanged Caddy or request new certificates merely because the application was reinstalled. An existing certificate does not prove a newly changed credential can renew it.

Record the hostname, private IP, backend, actual imported file/admin endpoint, Caddy owner, credential/storage recovery locations (not secret contents), certificate/renewal evidence and outstanding items. Changed proxy, hostname or credentials use the relevant change path here. Preserve unrelated sites and shared global settings.

### Reuse an existing site

Use this path when retaining DNS and Caddy for the same hostname and server, including an application-only reinstall. Run these read-only checks as Ubuntu root after loading the application helper created in runbook Step 3:

```bash
. /root/ledgeros-site.sh
getent ahostsv4 "$APP_HOST"
systemctl is-active caddy
caddy list-modules | grep -F dns.providers.googleclouddns
cat /etc/caddy/sites/ledgeros.caddy
set -o pipefail
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
    --imported-site /etc/caddy/sites/ledgeros.caddy
openssl s_client -connect "$SERVER_IP:443" -servername "$APP_HOST" \
  -verify_hostname "$APP_HOST" -verify_return_error </dev/null
```

Use the actual imported file and local admin endpoint if they differ from these defaults. Require the approved server IP, `active`, the Google Cloud DNS module, the expected hostname and upstream `127.0.0.1:18080`, `Configuration checks passed`, and successful certificate verification (`Verify return code: 0 (ok)`). The TLS handshake does not require the application backend to be running. A stopped backend may return HTTP 502 until runbook Step 7; do not use the application health URL as this step's gate.

Confirm the Caddy owner has recorded the service environment, credential and certificate-storage locations, recovery access, and renewal status. Record locations and evidence, never secret contents. A valid certificate does not prove renewal works: retain that outstanding check for runbook Step 9 if renewal evidence is missing.

If any check fails, resolve that failure before continuing. Do not recreate DNS zones, replace keys, delete certificate storage, or reload unchanged Caddy as part of reuse. After the checks pass, return to [runbook Step 6](../deployment-manual.md#6-validate-the-applicationinfrastructure-boundary). Final application health and HTTPS checks occur after startup.

## Infrastructure shell inputs

**Where:** Ubuntu root. The name and IP come from the infrastructure worksheet; application installation is not required for DNS provisioning. Create this small, non-secret operator helper once for the remainder of the runbook; it is not an installer feature. Record the intended hostname explicitly so infrastructure provisioning does not depend on installed application files. Compare it with ops/hostname once application setup is complete. Revisit the DNS parameters when a hostname or delegated zone changes. On existing installations merge the function below into the helper, preserving approved site values. Earlier versions always inspected the live directory even when passed a candidate argument. Never source application or Caddy environment files.

```bash
umask 077
nano /root/ledgeros-infrastructure.sh
```

File contents: replace illustrative values with the worksheet. The actual Cloud project ID and assigned NS can remain explicit placeholders until Step 5. Do not proceed with placeholder values at a dependent step.

```bash
APP_HOST='ledgeros.example.net'
export APP_HOST
export SERVER_IP='192.168.50.20'
export PARENT_DOMAIN='example.net'
export DNS_ZONE='acme.example.net'
export CHALLENGE_NAME="_acme-challenge.$APP_HOST"
export ACME_DNS_TARGET='ledgeros.acme.example.net'
export ACME_EMAIL='ops@example.net'
export GCP_PROJECT='REPLACE_WITH_ACTUAL_PROJECT_ID'
export ASSIGNED_NS='REPLACE_WITH_ACTUAL_ASSIGNED_NS'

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
chown root:root /root/ledgeros-infrastructure.sh
chmod 0600 /root/ledgeros-infrastructure.sh
bash -n /root/ledgeros-infrastructure.sh
. /root/ledgeros-infrastructure.sh
printf '%s\n' "$APP_HOST" "$SERVER_IP" "$PARENT_DOMAIN" "$DNS_ZONE" \
  "$CHALLENGE_NAME" "$ACME_DNS_TARGET" "$ACME_EMAIL"
```

Expected: actual hostname, private IP and planned DNS values, not the example domain. GCP_PROJECT and ASSIGNED_NS may remain marked pending until their provisioning steps; set the actual values before any command that consumes them. Once application setup has run, confirm `APP_HOST` against `cat /srv/ledgeros/ops/hostname`. DNS-only provisioning does not require that file. Shell variables/functions disappear when you log out; after each SSH reconnect:

```bash
sudo -i
. /root/ledgeros-infrastructure.sh
```


## In this reference

- [5. Public DNS and Cloud IAM](#phase-5-establish-public-certificate-validation-and-authorize-caddy): one-time delegation, project, billing and software identity. Reuse an existing approved dedicated arrangement only after verifying it.
- [6. Prepare host Caddy](#phase-6-prepare-the-shared-host-caddy-service): standard package or existing proxy, custom module, credential, service environment and generated site.
- [9. Isolated staging issuance](#phase-9-test-dns-authorization-in-isolated-caddy-staging): test API authorization and cleanup without touching production.
- [10. Activate and verify production](#phase-10-activate-production-https-in-shared-caddy): effective route, trust, actual binary, renewal/cleanup.

Run Ubuntu commands as root with the [operator helper](#infrastructure-shell-inputs) loaded unless a step states otherwise. Do not repeat cloud provisioning or shared service installation if the owner has already provided and verified the required resources.

## Phase 5. Establish public certificate validation and authorize Caddy

**Location:** administrator workstation browser and Ubuntu root terminal. **Prerequisites:** domain-owner approval, public authoritative DNS editing access, dedicated Cloud project/billing and IAM owners, protected secret transfer. **Objective:** allow automatic DNS-01 certificates without exposing LedgerOS. Keep website, email, existing public DNS and internal resolution unchanged.

### 5.1 Understand what is permanent and what is temporary

A registrar manages domain registration; the authoritative DNS provider publishes the actual records. A Google-branded nameserver does not prove that Google Cloud controls the domain. Google Workspace Admin, Google Cloud Console and Squarespace's DNS editor are distinct. You can start with zero Cloud projects. Caddy registers its own ACME account; do not generate a Certbot or Google Admin challenge.

```text
Public parent DNS                      Dedicated Cloud DNS zone
  acme NS ---------------------------> acme.example.net.
  _acme-challenge.ledgeros CNAME -----> ledgeros.acme.example.net.
                                                   |
  Caddy -- DNS API (create/delete) ----------------> TXT (temporary)
  Certificate issuer -- public DNS lookup --------> TXT

Private DNS: ledgeros.example.net -> private VM -> Caddy -> gateway
```

The child NS delegation and challenge CNAME are permanent. Caddy writes the short-lived TXT via its authorized DNS API identity. The issuer independently reads it over public DNS. No public application A record, public app listener, port forwarding, tunnel or domain transfer is needed. [DNS-01](https://letsencrypt.org/docs/challenge-types/#dns-01-challenge) · [Caddy TLS override](https://caddyserver.com/docs/caddyfile/directives/tls).

### 5.2 Check authority, existing records and DNSSEC

**Location:** Ubuntu root (load the root operator helper from [shell conventions](#infrastructure-shell-inputs)) or workstation with actual values. Ask the public DNS owner to confirm the authoritative editor account and approve the new child/alias. On Ubuntu run:

```bash
dig +trace NS "$PARENT_DOMAIN"
dig @8.8.8.8 NS "$PARENT_DOMAIN"
dig @8.8.8.8 NS "$DNS_ZONE"
dig @8.8.8.8 DS "$PARENT_DOMAIN" +dnssec
dig @8.8.8.8 DS "$DNS_ZONE" +dnssec
dig @8.8.8.8 CNAME "$CHALLENGE_NAME"
dig @8.8.8.8 TXT "$CHALLENGE_NAME"
```

The trace identifies the authoritative delegation; the owner must also sign in and confirm edit rights. Check existing records at the actual authoritative provider, not just one cached query. A CNAME cannot coexist with other record types at its owner name (apart from DNSSEC metadata). Stop if the proposed child, challenge owner or target conflicts, there is a DNSSEC validation failure, or ownership is unclear. Do not replace parent nameservers.

| Setting | Baseline for this guide | Stop condition |
|---|---|---|
| New dedicated child validation zone | DNSSEC **Off**, if DNS owner approves an unsigned child | Signed child required: owner must plan DNSKEY/DS lifecycle; this guide does not configure it |
| Parent DNSSEC | Preserve existing configuration | Provider requires changing it: security/domain owner must approve a compatible alternative |
| Child DS | No DS for unsigned child | Existing DS can cause validation failure; have DNS owner investigate |
| NS and SOA inside child | Google generates them | Do not manually replace these records or copy SOA to parent |

DS records are the parent's statement linking a signed child to its keys. An absent DS for an intentionally unsigned child is normal; `SERVFAIL` is not normal. Squarespace's published [subdomain NS instructions](https://support.squarespace.com/hc/en-us/articles/31093649681037-Adding-NS-records-to-subdomains) describe a DNSSEC prerequisite. If that conflicts with the existing parent policy, stop and have the owner select an approved compatible delegation/provider; do not turn off parent DNSSEC simply to follow this guide.

### 5.3 Access Google Cloud and create the project

**Location:** workstation / authorized Cloud administrator. Open [Google Cloud Console](https://console.cloud.google.com/). If Workspace reports Cloud access disabled, ask the Workspace administrator to open [Admin Console](https://admin.google.com/) → Apps → Additional Google services → Google Cloud Platform → Service status, and enable it for the approved group/organizational unit if authorized. See [Workspace service access](https://support.google.com/a/answer/182442). A Workspace admin is not automatically a Cloud IAM or billing admin.

In Cloud Console, open the project selector → **New Project** (or [project creation](https://console.cloud.google.com/projectcreate)). Follow [project creation guidance](https://cloud.google.com/resource-manager/docs/creating-managing-projects).

| Field | Entry |
|---|---|
| Name | Approved display name, e.g. Example ACME Validation |
| Organization / location | Approved company organization/folder (no-organization only if explicitly approved) |
| Project ID | Review Edit if available; choose a globally unique approved ID |

Click Create, wait for completion, and select the resulting project. Open IAM & Admin → Settings (or project dashboard) to record its **actual Project ID** and distinguish it from the numeric Project Number. Do not use the display name or numeric ID in `GCP_PROJECT`. If project creation is denied, the Cloud administrator must provide project creation permission at the approved parent (e.g. Project Creator) and the necessary access to the new project. `resourcemanager.projects.get` denial usually means wrong selected account/project or missing project-read access; ask the project owner for the least necessary read access and reselect the project. Do not solve by making the operator organization Owner.

### 5.4 Link billing and enable Cloud DNS API

**Location:** workstation / Cloud billing and project administrators. Cloud Billing is separate from a Google Workspace subscription. Existing approved Cloud billing accounts can pay for several projects; no new account is required if an appropriate account exists. Do not charge a personal payment method without authorization.

| Situation | Console procedure |
|---|---|
| Approved account exists | [Billing](https://console.cloud.google.com/billing) → My projects → project row Actions → Change billing / Link billing account → select account → Set account |
| No approved account | Billing → Manage billing accounts → Create account; select approved organization, account name, country and company payments profile; complete payment setup with billing owner, then link as above |
| Change billing unavailable | Verify project selected and obtain project billing-assignment and target billing-account permissions (see official roles below) |

Expected: Billing → My projects shows the correct project linked to an active approved account. [Link/change billing](https://docs.cloud.google.com/billing/docs/how-to/modify-project) · [Create billing account](https://cloud.google.com/billing/docs/how-to/manage-billing-account). Typical linking requires a project billing role/read access and Billing Account User access on the selected account; the billing owner should grant only necessary permissions. Stop on billing errors, inactive account or permission denial.

**Planning cost (USD, checked 2026-12-14):** the first tier of [Cloud DNS pricing](https://cloud.google.com/dns/pricing) lists $0.20 per managed zone/month and $0.40 per million standard queries. One low-traffic validation zone should generally cost a small amount above $0.20/month, not including other services, taxes or changed pricing. Confirm current price and traffic with the billing owner; public queries can vary. Optionally configure a project budget in Billing → Budgets & alerts → Create budget, with approved recipients and threshold. A budget alert does not cap charges.

Select the dedicated project at the top of [API Library](https://console.cloud.google.com/apis/library). Search **Cloud DNS API** (`dns.googleapis.com`) → open → Enable. Expected: enabled/Manage rather than Enable; check APIs & Services → Enabled APIs & services. If denied, ask for approved Service Usage enable permission; do not enable unrelated APIs. Keep the main company public DNS outside this dedicated project.

On Ubuntu / root, update the worksheet helper with the **recorded actual** project ID:

```bash
nano /root/ledgeros-infrastructure.sh
bash -n /root/ledgeros-infrastructure.sh
. /root/ledgeros-infrastructure.sh
printf 'Cloud project ID: %s\n' "$GCP_PROJECT"
```

Compare with the Cloud project Settings screen. No placeholder, spaces or numeric-only value should remain.

### 5.5 Create the dedicated public managed zone

**Location:** [Cloud DNS zones](https://console.cloud.google.com/net-services/dns/zones), authorized project DNS admin. Confirm project selector → **Create zone**.

| Field | Entry |
|---|---|
| Zone type | Public |
| Zone name (resource) | Approved name, e.g. `example-acme-validation` |
| DNS name | Actual `DNS_ZONE` with final dot, e.g. `acme.example.net.` |
| Description | Dedicated LedgerOS certificate validation |
| DNSSEC | Off for approved unsigned-child baseline from 5.2 |

Click Create. Open the zone → Record sets. Inspect NS row **data** and copy every assigned nameserver exactly to worksheet; inspect the SOA row and retain its data as evidence. Do not add, modify or export SOA into Squarespace. Google generates NS/SOA; a public zone in Cloud Console is not publicly delegated until its parent points at those nameservers.

**Expected:** correct project, public zone, child DNS name, complete assigned NS set and SOA. If zone exists with other data or wrong name, stop and have the owner review. Never create a guessed nameserver or edit existing website/mail records.

### 5.6 Add child NS records at the actual public parent

**Location:** authorized public DNS administrator / workstation. For confirmed Squarespace authority, open [Domains](https://account.squarespace.com/domains) → select actual parent → DNS → DNS Settings → Custom Records → Add record. If another provider is authoritative, its owner adapts field labels without altering the DNS meaning. Confirm the DNSSEC decision first.

Add **one NS record for each assigned Google nameserver** (usually four), clicking Save for each:

| Field | Entry |
|---|---|
| Type | NS |
| Host / name | Relative child label `acme` in the example, not `@` |
| Nameserver / data | One exact assigned Google NS FQDN from 5.5 |
| TTL | Provider default or approved value |

Check all saved rows. The provider may normalize the trailing dot. Do not replace the root domain nameservers or append the parent twice. If the console refuses child NS, conflicts with existing data, or insists on parent DNSSEC changes, stop for the DNS/security owner.

**Location:** Ubuntu / root, worksheet loaded. Verify publicly:

```bash
dig +trace NS "$DNS_ZONE"
dig @8.8.8.8 +short NS "$DNS_ZONE"
dig @8.8.8.8 SOA "$DNS_ZONE"
```

Then query an actual assigned authoritative nameserver. Set `ASSIGNED_NS` to one **copied from the zone**, not the placeholder, and repeat for each:

```bash
ASSIGNED_NS='REPLACE_WITH_ACTUAL_ASSIGNED_NS'
dig @"$ASSIGNED_NS" "$DNS_ZONE" SOA
```

After verifying the direct authoritative result, record one actual assigned NS in `ASSIGNED_NS` in `/root/ledgeros-infrastructure.sh`, validate with `bash -n`, and reload the helper. Expected: trace ends at assigned nameservers; recursive NS set matches Cloud Console; SOA identifies the same zone; direct response has `aa` (authoritative) and `NOERROR`. Example abbreviated output uses `NS_1`, `NS_2`, etc. solely as labels for the actual nameservers:

```text
acme.example.net.  IN NS  NS_1.
acme.example.net.  IN NS  NS_2.
acme.example.net.  IN SOA NS_1. ...
```

Allow for TTL and negative caching; if authority and recursive results disagree, ask the owner to verify saved records and DNSSEC. A missing delegation or `SERVFAIL` is a blocker. Do not continue merely because the Cloud console displays a zone.

### 5.7 Add and verify the certificate challenge alias

**Location:** public parent DNS editor / authorized admin. In the same Custom Records page add:

| Field | Entry |
|---|---|
| Type | CNAME |
| Host/name | `_acme-challenge.ledgeros` relative to parent (example) |
| Target/data | Actual `ACME_DNS_TARGET` FQDN, e.g. `ledgeros.acme.example.net.` |
| TTL | Provider default or approved value |

Save and confirm the row. Squarespace appends the parent to a relative name; use the accepted full target syntax and verify the public result. No static production TXT record should be created.

```bash
dig @8.8.8.8 +short CNAME "$CHALLENGE_NAME"
dig @8.8.8.8 TXT "$CHALLENGE_NAME"
dig @"$ASSIGNED_NS" "$ACME_DNS_TARGET" TXT
```

Expected CNAME: the exact recorded target with final dot. A recursive TXT query following the CNAME can show `status: NXDOMAIN` and still include the correct CNAME in its answer, because the target does not yet exist. Direct target TXT can return NXDOMAIN or NOERROR without TXT depending on other names/data. This is normal **only** if alias and child delegation are correct and no challenge is running. Wrong/missing alias, bad delegation, `SERVFAIL` or NXDOMAIN at the *wrong application suffix* during issuance are errors. Distinguish these cases rather than treating all NXDOMAIN as harmless.

### 5.8 Authorize Caddy with a dedicated software identity

**Location:** [Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts) and [IAM](https://console.cloud.google.com/iam-admin/iam), Cloud administrator. Select dedicated project on each screen.

Caddy must authenticate to the DNS API to create/delete TXT. The certificate issuer does not see this credential. Keep these assets separate:

| Asset | Purpose and owner |
|---|---|
| Google service account / ADC credential | Software identity for DNS API; Cloud owner authorizes, Caddy operator stores/uses it |
| ACME account/key | Caddy registers with issuer; retained in protected Caddy data |
| Certificate/private key | Caddy generates key, obtains signed certificate and serves TLS; protect private key |
| LedgerOS user credentials | Application authentication only, not DNS or TLS issuance |

1. Service Accounts → Create service account. Enter name and ID `ledgeros-caddy-dns`, optional description; Create and continue; skip optional user-access grants; Done. Copy the exact generated email from the account listing, not the display name or guessed principal. [Create service account](https://cloud.google.com/iam/docs/service-accounts-create).
2. IAM → Grant access → New principals: paste that exact email → select DNS Administrator (`roles/dns.admin`) → Save. This baseline is approved **only** on the dedicated validation project; it can administer all its DNS resources, not merely TXT. Record owner acceptance. Never grant on the main DNS project. Narrower custom/zone/record IAM may be preferable but must cover actual selected module/library zone listing/discovery, reads, change and cleanup operations; test before claiming it works. [Zone IAM](https://cloud.google.com/dns/docs/zones/iam-per-resource-zones).
3. Verify IAM row contains the exact service account and approved role. If principal is rejected, check the account exists, current project and spelling by copying email again; check for propagation or policy restrictions with IAM owner. If denied, stop. Do not use a human's personal credential or broad Owner role.

| Identifier | How to identify | Used for |
|---|---|---|
| Project display name | Cloud project list | Human identification |
| Project ID | Project Settings, unique string | `GCP_PROJECT` |
| Project number | Numeric value in project Settings | Not the value used by this runbook |
| Service account email | Service Accounts list | IAM principal |
| Service account unique ID / OAuth client ID | Account/credential metadata | Not the project ID |
| Managed zone resource name | Cloud DNS zone list | Cloud API resource name |
| DNS zone name | Cloud DNS zone details | Public DNS delegation |

### 5.9 Choose credential method and address policy blockers

**Location:** Cloud security/IAM administrator. Prefer a supported keyless Application Default Credentials (ADC) approach, e.g. workload identity federation if the organization has a suitable external identity provider. This on-premises runbook has not tested a keyless setup; if required, the owner must establish a supported module-compatible renewable identity and verify staging issuance/cleanup before proceeding. Do not use an interactive personal `gcloud` login for unattended Caddy. See [Google authentication guidance](https://cloud.google.com/docs/authentication/application-default-credentials) and [key practices](https://cloud.google.com/iam/docs/best-practices-for-managing-service-account-keys).

The documented baseline uses an approved JSON service-account key. A staging issuance on the prior release was observed using this approach; this revised runbook has not been executed. If approved and policy permits: Service Accounts → exact account → Keys → Add key → Create new key → JSON → Create. The browser downloads a private file once; do not open/paste it into messages, store in Git or leave in shared Downloads. Register key ID, issuance date, responsible owner, rotation and protected recovery method (not key content) in the secure inventory.

If "Service account key creation is disabled" or `FAILED_PRECONDITION` appears, stop. The organization may enforce `iam.disableServiceAccountKeyCreation` or the newer managed equivalent. This is a security control, not a broken console. Ask the authorized security/org-policy owner to review the effective constraints for the dedicated project in [Organization Policies](https://console.cloud.google.com/iam-admin/orgpolicies). The owner must approve a keyless path or an explicitly scoped exception for this project/identity (if policy supports it), with time limit, authorization, effective policy evidence and restoration plan. Google documents [project/tag exemptions and troubleshooting](https://cloud.google.com/iam/docs/troubleshoot-org-policies) and [key creation](https://cloud.google.com/iam/docs/keys-create-delete); follow the current applicable policy, not a blanket organization override. If an exception is approved, verify effective scope before creating the key, then restore the approved inherited restriction/exception state and confirm it after issuance. Restoring a key-creation prohibition does not revoke an already issued key; rotate/revoke separately. If no approved path exists, deployment is blocked. Record actual approval and residual risk; do not claim an exception was restored without evidence.

**Gate 5:** actual project ID, billing/API, NS/SOA/CNAME evidence, IAM scope and credential approval recorded. DNS-01 API capability is not proven until Phase 9. Return to [Step 6](../deployment-manual.md#6-validate-the-applicationinfrastructure-boundary) and use Phase 6 below.

## Phase 6. Prepare the shared host Caddy service

**Location:** Ubuntu / root, shared Caddy owner; workstation for key transfer. **Prerequisites:** network restrictions approved, Phase 5 delegation and identity complete, Step 3 installed files reviewed. **Objective:** prepare the module, credential, site and service environment without activating the production LedgerOS site yet. Caddy listens on the private host address and forwards to the local Nginx gateway. Do not interfere with existing sites.

### 6.1 Install the standard package, or inspect existing Caddy

```bash
command -v caddy
systemctl status caddy.service --no-pager
ss -lntup
```

On an existing shared proxy, inspect the owner-approved configuration, version, currently running executable and module list; skip fresh install. Check whether the service has custom environment/storage and unrelated sites. If the installed binary and module meet the approved versions, keep them. On a fresh host only, follow the current [official stable Debian/Ubuntu package procedure](https://caddyserver.com/docs/install#debian-ubuntu-raspbian). The package may start a stock HTTP service; Phase 4 restrictions must be in place first.

```bash
apt-get install debian-keyring debian-archive-keyring \
  apt-transport-https curl gnupg
set -o pipefail
curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
  | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
  | tee /etc/apt/sources.list.d/caddy-stable.list
chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
  /etc/apt/sources.list.d/caddy-stable.list
apt-get update
apt-get install caddy
id caddy
systemctl cat caddy.service
```

Expect a service user/group and installed systemd unit. On a fresh dedicated service stop the stock HTTP site now, until activation:

```bash
systemctl disable --now caddy.service
ss -lntp
```

Expect no stock Caddy listener on 80. Do not disable a running shared proxy. For shared Caddy, leave it running and coordinate validation/activation at Phase 10; do not reload unrelated changes now.

### 6.2 Obtain and select the Google Cloud DNS-enabled binary

The stock Caddy executable does not necessarily include the DNS module. Inspect:

```bash
/usr/bin/caddy version
/usr/bin/caddy build-info
/usr/bin/caddy list-modules | grep -Fx dns.providers.googleclouddns
uname -m
dpkg-divert --list /usr/bin/caddy
update-alternatives --display caddy
```

Expected module line: `dns.providers.googleclouddns`. No grep match means a suitable custom build is needed. On a fresh package no diversion or alternatives entry is normal; on existing custom installs do not repeat the diversion. For `x86_64` use amd64; for `aarch64` use arm64.

**Build policy:** prefer an approved, reproducible build with pinned Caddy, module and dependency versions following [Caddy build documentation](https://caddyserver.com/docs/build) and the [Google Cloud DNS module](https://github.com/caddy-dns/googleclouddns). A sample approved CI/build-host procedure uses `xcaddy build APPROVED_CADDY_VERSION --with github.com/caddy-dns/googleclouddns@APPROVED_MODULE_VERSION`, with real reviewed version identifiers, the target OS/architecture, reviewed transitive dependencies and retained artifact hash. The repository does not pin universal compatible versions or provide a CI build for this. Confirm support for `gcp_project` and `dns_challenge_override_domain`; test against staging. Retain build provenance and compare the reviewed checksum/signature where available. A locally computed hash identifies a binary but does not independently authenticate it.

For the operator's command-line download method, use the official custom [download service](https://caddyserver.com/download). The following URL is **unpinned**; use only as an approved candidate/testing artifact, record the resolved versions, and obtain approval before deploying it. If the endpoint changes, use the official download UI or approved pinned build, not an untrusted mirror.

```bash
install -d -m 0700 /root/caddy-build
cd /root/caddy-build
ARCH=$(dpkg --print-architecture)
# Require amd64 or arm64; stop for an unexpected architecture.
printf '%s\n' "$ARCH"
curl -fL -o caddy \
  "https://caddyserver.com/api/download?os=linux&arch=$ARCH&p=github.com/caddy-dns/googleclouddns"
chmod 0755 ./caddy
./caddy version
./caddy build-info
./caddy list-modules | grep -Fx dns.providers.googleclouddns
sha256sum ./caddy
```

Require module and reviewed build-info (including libdns/googleclouddns); record version, source and hash. Reject unexpected artifact or unsupported versions. For a fresh standard package **with no existing diversion**, use the [official package support integration](https://caddyserver.com/docs/build#package-support-files-for-custom-builds-for-debianubunturaspbian) from the directory containing the reviewed file:

```bash
dpkg-divert --divert /usr/bin/caddy.default --rename /usr/bin/caddy
mv ./caddy /usr/bin/caddy.custom
chown root:root /usr/bin/caddy.custom
update-alternatives --install /usr/bin/caddy caddy /usr/bin/caddy.default 10
update-alternatives --install /usr/bin/caddy caddy /usr/bin/caddy.custom 50
update-alternatives --set caddy /usr/bin/caddy.custom
readlink -f /usr/bin/caddy
/usr/bin/caddy list-modules | grep -Fx dns.providers.googleclouddns
```

Expected `/usr/bin/caddy.custom` and module line. If diversion/alternatives already exist, have the Caddy owner inspect them, preserve previous reviewed binaries and use the approved replacement path; do not overwrite or re-divert blindly. If both alternatives are already registered but the default is selected, `update-alternatives --set caddy /usr/bin/caddy.custom` selects the reviewed custom binary. A running process may still use the old binary until restart. Do not restart shared Caddy until Phase 10. Recheck selection and running executable after package upgrades.

### 6.3 Securely install the DNS credential

**Location:** approved workstation / regular user and Ubuntu / root. **Prerequisite:** authorized key or approved tested ADC method from 5.9, approved SSH host key and private transfer. For the JSON-key baseline, the following example uses SSH/SCP to a named administrator's private temporary directory; use actual SSH login and hostname/address. Do not use public shared storage, a permissive `/tmp` directory, or include the credential in the repository or logs. A keyless ADC design must instead use the owner-approved file/identity and separately validate service-user access and renewal; do not use these JSON-specific commands for it.

On workstation, set the actual downloaded file path and approved SSH target:

```bash
KEY_FILE="$HOME/Downloads/REPLACE_WITH_ACTUAL_FILENAME.json"
SSH_TARGET='ADMIN_USER@SERVER_ADDRESS'
chmod 0600 "$KEY_FILE"
ssh "$SSH_TARGET" 'umask 077; mkdir -p "$HOME/ledgeros-key-transfer"; test "$(stat -c %a "$HOME/ledgeros-key-transfer")" = 700 && test -O "$HOME/ledgeros-key-transfer" && test ! -e "$HOME/ledgeros-key-transfer/credential.json"'
# Continue only if the private-directory/ownership/absence checks succeeded.
scp "$KEY_FILE" "$SSH_TARGET:ledgeros-key-transfer/credential.json"
```

Verify host-key fingerprint via the organization's known host record; stop for an unexpected change. On Ubuntu as the named user, `ls -ld ~/ledgeros-key-transfer` and `stat -c '%a %U %n' ~/ledgeros-key-transfer/credential.json` should show private directory (700) and key (600), owned by the administrator. If the pre-transfer directory, ownership or absent-file check fails, stop before SCP, inspect the existing path and resolve it under the owner-approved procedure. Never overwrite an existing credential by guessing its purpose. On Ubuntu / root replace the source path with the exact home directory (do not accidentally use `/root` after `sudo -i`):

```bash
install -o root -g caddy -m 0640 \
  /home/ADMIN_USER/ledgeros-key-transfer/credential.json \
  /etc/caddy/google-cloud-dns.json
stat -c '%a %U:%G %n' /etc/caddy/google-cloud-dns.json
runuser -u caddy -- test -r /etc/caddy/google-cloud-dns.json
```

Expect `640 root:caddy` and successful readability check (exit 0). For an existing active credential, do not overwrite it with these commands; follow rotation in 9.5 and coordinate all shared sites. Readability is not API permission.

Inspect only safe identifying fields; never `cat` the JSON or print `private_key`, tokens or the full environment:

```bash
python3 - <<'PY'
import json, os
with open('/etc/caddy/google-cloud-dns.json') as f:
    data = json.load(f)
for field in ('type', 'project_id', 'client_email'):
    print(f'{field}: {data.get(field)}')
if data.get('type') != 'service_account':
    raise SystemExit('Unexpected credential type; review with IAM owner')
if data.get('project_id') != os.environ['GCP_PROJECT']:
    raise SystemExit('Credential project does not match dedicated project')
PY
```

Compare email to the dedicated principal and project to the Cloud Settings ID. This baseline expects a service account from the same dedicated project; an approved cross-project/keyless architecture requires its own verified checks. Record metadata privately. Do not delete transfer copies until the credential is installed, tested and approved recovery is arranged; cleanup is in Phase 9/10.

### 6.4 Configure the environment and systemd drop-in

**Location:** Ubuntu / root. Use actual worksheet values and ensure no other site depends on conflicting global environment variables. Inspect `systemctl cat caddy.service` and existing drop-in directory. For a new service with no conflicting settings, create/edit:

```bash
umask 077
nano /etc/caddy/cloud-dns.env
```

**File contents (literal values, no shell expansion; use real project ID and target):**

```dotenv
GCP_PROJECT=REPLACE_WITH_ACTUAL_PROJECT_ID
ACME_DNS_TARGET=ledgeros.acme.example.net
ACME_EMAIL=ops@example.net
GOOGLE_APPLICATION_CREDENTIALS=/etc/caddy/google-cloud-dns.json
```

`GCP_PROJECT` is the unique string project ID (not display name, project number, client ID or service account email). `ACME_DNS_TARGET` is the exact CNAME destination, without final dot for this runbook. `ACME_EMAIL` is the monitored contact required by the generated staging Caddyfile; use the same approved contact in the main Caddyfile. Do not paste the key into this file. In a shared service, preserve existing variables and review their scope; do not set different applications to conflicting values.

```bash
chown root:root /etc/caddy/cloud-dns.env
chmod 0600 /etc/caddy/cloud-dns.env
stat -c '%a %U:%G %n' /etc/caddy/cloud-dns.env
grep -E '^(GCP_PROJECT|ACME_DNS_TARGET|ACME_EMAIL|GOOGLE_APPLICATION_CREDENTIALS)=' \
  /etc/caddy/cloud-dns.env
systemctl cat caddy.service
```

Require `600 root:root` and exact worksheet values. If root-authored site values are stale, correct worksheet and environment deliberately; do not source the env file. For a new, non-conflicting drop-in create the named file directly, avoiding the temporary `systemctl edit` buffer:

```bash
install -d -m 0755 /etc/systemd/system/caddy.service.d
nano /etc/systemd/system/caddy.service.d/10-cloud-dns.conf
```

**File contents:**

```ini
[Unit]
Wants=network-online.target
After=network-online.target

[Service]
EnvironmentFile=/etc/caddy/cloud-dns.env
```

```bash
chown root:root /etc/systemd/system/caddy.service.d/10-cloud-dns.conf
chmod 0644 /etc/systemd/system/caddy.service.d/10-cloud-dns.conf
systemctl daemon-reload
systemctl cat caddy.service
systemctl show caddy.service -p User -p DropInPaths -p EnvironmentFiles
```

Require the intended drop-in and `EnvironmentFile=/etc/caddy/cloud-dns.env`, service user `caddy`, no conflicting override. Inspect the service's startup dependencies and actual network-online configuration with host owner; the target alone does not guarantee the address exists. On a shared host merge rather than replacing unrelated drop-ins. Environment changes take effect at restart, not simply a daemon-reload. Save restart for Phase 10. [Caddy service environment](https://caddyserver.com/docs/running#environment-variables).

The standard service uses persistent data under `/var/lib/caddy/.local/share/caddy` (verify actual user, home, XDG directories and custom storage with owner using unit definition and Caddy logs). It contains certificate private keys and ACME account material. Keep its ownership, restrictive access and encrypted off-host recovery set; do not delete it to trigger issuance. Credential and certificate/account storage are separate. The Google identity must remain enabled for automatic renewal.

### 6.5 Prepare the site fragment and main Caddyfile

**Location:** Ubuntu root with the Caddy owner. Build a separate copy under `/etc/ledgeros-candidate`. Until Phase 10 keep the production Caddyfile and its imports in place so an unrelated reload or reboot cannot activate the proposed site.

These commands assume the standard service user, a regular Caddyfile and relative `import sites/*.caddy`. Check the current imports with the owner first. For symlinks, absolute imports, nested dependencies or custom layouts, have the owner prepare an equivalent isolated tree and adapt the helper paths. Confirm that no live import includes the candidate directory. For an existing LedgerOS site, follow [hostname adoption](../deployment-manual.md#change-the-application-hostname) and merge reviewed local customizations into the generated source before copying.

```bash
python3 /srv/ledgeros/ops/preflight.py --config-only
head -n 1 /srv/ledgeros/ops/ledgeros.caddy
grep -nE 'dns |gcp_project|override_domain|reverse_proxy' \
  /srv/ledgeros/ops/ledgeros.caddy
```

Require a successful check, the approved hostname followed by `{`, the DNS settings below and the loopback backend. Create a new candidate once. If the directory already exists, stop and inspect it. Resume with the reviewed files or archive the previous tree outside all imports before starting over.

```bash
mkdir -m 0750 /etc/ledgeros-candidate
chown root:caddy /etc/ledgeros-candidate
install -d -o root -g caddy -m 0750 /etc/ledgeros-candidate/sites
install -o root -g caddy -m 0640 /etc/caddy/Caddyfile /etc/ledgeros-candidate/Caddyfile
if [ -d /etc/caddy/sites ]; then
  cp -a /etc/caddy/sites/. /etc/ledgeros-candidate/sites/
fi
install -o root -g caddy -m 0640 /srv/ledgeros/ops/ledgeros.caddy \
  /etc/ledgeros-candidate/sites/ledgeros.caddy
```

Illustrative generated site (do not type or replace it; its hostname is supplied by setup and environment placeholders remain literal):

```caddyfile
ledgeros.example.net {
    tls {
        dns googleclouddns {
            gcp_project {$GCP_PROJECT}
        }
        dns_challenge_override_domain {$ACME_DNS_TARGET}
        resolvers 8.8.8.8 8.8.4.4
    }
    reverse_proxy 127.0.0.1:18080
}
```

Confirm the site uses the correct host, module, target variable and loopback backend; `resolvers` must be reachable per Phase 4. If using a different approved resolver, it must see public DNS and be tested. Edit the candidate main file only.

```bash
nano /etc/ledgeros-candidate/Caddyfile
```

For a **fresh dedicated proxy**, replace the entire stock Caddyfile, including the stock `:80` block, with the following. Substitute the actual contact and private address. Preserve the single global block and import outside it.

```caddyfile
{
    email ops@example.net
    default_bind 192.168.50.20
    auto_https disable_redirects
    servers {
        protocols h1 h2
    }
}

import sites/*.caddy
```

For an existing shared proxy, work in the candidate copy and preserve the existing sites. Merge the reviewed import/site and coordinate bind, protocol, redirect and admin settings with owner. The private IPv4 bind, no LedgerOS public HTTP listener, and loopback administration must be maintained. Other sites' policies must remain intact; assess how global options affect them. Caddyfile whitespace warning alone is not fatal; if desired, `caddy fmt --diff /etc/ledgeros-candidate/Caddyfile` previews formatting, with reviewed file changes only.

### 6.6 Verify the effective configuration before activation

**Location:** Ubuntu root / shared Caddy owner. Load the [operator helper](#infrastructure-shell-inputs). It uses the shipped preflight, not a new installer script. Check source, import and effective route:

```bash
. /root/ledgeros-infrastructure.sh
cat /srv/ledgeros/ops/hostname
grep -nF 'import sites/*.caddy' /etc/ledgeros-candidate/Caddyfile
python3 /srv/ledgeros/ops/preflight.py --config-only \
  --imported-site /etc/ledgeros-candidate/sites/ledgeros.caddy
check_ledgeros_site candidate
```

For the default import expect the import line, canonical name, and two successful configuration checks. An alternative import is acceptable only when reviewed and the actual route and imported file are checked with matching paths. The candidate check adapts the complete Caddyfile as the service user with the service environment and checks one route for the canonical hostname to the loopback backend. It neither starts the site nor demonstrates DNS API authorization. If it fails, inspect the named file, stale site imports or service environment; fix through the generated config and shared proxy review, not additional conflicting site blocks. Repeat immediately before staging and production activation.

**Gate 6:** module, environment, protected credential, candidate site and candidate route verified. Stop here and return to [runbook Step 6](../deployment-manual.md#6-validate-the-applicationinfrastructure-boundary), then initialize the application in Step 7. Runbook Steps 9 and 10 send you back here for issuance evidence and activation.


## Phase 9. Test DNS authorization in isolated Caddy staging

**Location:** Ubuntu / root, Caddy and validation-zone owners. **Prerequisites:** Phases 5–8 complete; reviewed custom binary and same DNS credential/environment; approved staging test. **Objective:** demonstrate that Caddy can create the temporary public TXT, obtain a certificate and remove TXT without touching production. Initial issuance is not renewal or browser trust. Coordinate challenge writers for the same target; never run concurrent tests against an active renewal.

### 9.1 Create isolated listener and storage

```bash
ss -lntp 'sport = :18443'
ss -lnup 'sport = :18443'
systemctl status ledgeros-acme-staging.service --no-pager
```

Require no listener on TCP/UDP 18443. A nonexistent transient unit is normal before the first run; do not overwrite existing test evidence. If occupied, choose an unused loopback port and substitute everywhere in this phase and the remote test. If the old staging directory exists, review contents/ownership and use the retained storage when resuming an existing authorized test; do not replace its key/certificate or rerun initial issuance as evidence of renewal.

Use the generated staging fragment (it already contains the canonical hostname and reads `ACME_EMAIL`, `GCP_PROJECT` and `ACME_DNS_TARGET` from the service environment). First check the production candidate and create the separate staging directories. On a first run, copy the generated fragment. For an existing retained test, preserve its configuration/storage and compare the approved settings before reusing them. If the default port is unavailable, change only the staging test copy with owner approval; substitute that port in every check.

```bash
. /root/ledgeros-infrastructure.sh
check_ledgeros_site candidate
install -d -o caddy -g caddy -m 0700 /var/lib/ledgeros-acme-staging
install -d -o caddy -g caddy -m 0700 \
  /var/lib/ledgeros-acme-staging/data /var/lib/ledgeros-acme-staging/config
install -o root -g caddy -m 0640 /srv/ledgeros/ops/staging.caddy \
  /var/lib/ledgeros-acme-staging/Caddyfile
grep -Fx "${APP_HOST:?}:18443 {" /var/lib/ledgeros-acme-staging/Caddyfile
grep -E '^[[:space:]]*bind[[:space:]]+127[.]0[.]0[.]1$' /var/lib/ledgeros-acme-staging/Caddyfile
grep -E '^[[:space:]]*ca[[:space:]]+https://acme-staging-v02[.]api[.]letsencrypt[.]org/directory$' \
  /var/lib/ledgeros-acme-staging/Caddyfile
runuser -u caddy -- test -r /var/lib/ledgeros-acme-staging/Caddyfile
```

Require the exact name/port, `bind 127.0.0.1`, `ca https://acme-staging-v02.api.letsencrypt.org/directory`, readable file and successful candidate check. Stop before starting the service if any check fails. The generated fragment intentionally uses a separate untrusted staging chain. Do not install the staging root into client trust stores. See [Let's Encrypt staging](https://letsencrypt.org/docs/staging-environment/). Separate XDG storage keeps production account/certificates untouched. On a shared proxy with an active production renewal, coordinate timing before starting.

### 9.2 Validate and start the transient service

Validate as the real service user with the same environment file and isolated data/config paths:

```bash
systemd-run --wait --pipe --collect --property=User=caddy \
  --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
  --property=Environment=XDG_DATA_HOME=/var/lib/ledgeros-acme-staging/data \
  --property=Environment=XDG_CONFIG_HOME=/var/lib/ledgeros-acme-staging/config \
  /usr/bin/caddy validate --config /var/lib/ledgeros-acme-staging/Caddyfile \
  --adapter caddyfile
```

Proceed only on successful validation. Run this start command once (also the resume command after reboot if following the staging-renewal path):

```bash
systemd-run --unit=ledgeros-acme-staging --property=User=caddy \
  --property=EnvironmentFile=/etc/caddy/cloud-dns.env \
  --property=Environment=XDG_DATA_HOME=/var/lib/ledgeros-acme-staging/data \
  --property=Environment=XDG_CONFIG_HOME=/var/lib/ledgeros-acme-staging/config \
  /usr/bin/caddy run --config /var/lib/ledgeros-acme-staging/Caddyfile \
  --adapter caddyfile
```

```bash
systemctl is-active ledgeros-acme-staging.service
journalctl -u ledgeros-acme-staging.service --since '10 minutes ago' --no-pager
ss -lntp 'sport = :18443'
ss -lnup 'sport = :18443'
```

Require `active` and only the intended loopback listener(s). The generated staging file can allow QUIC; any UDP listener must also be loopback-only. The ACME process may still be running; inspect logs again until issuance succeeds or a blocking failure is identified. To isolate the current invocation instead of old attempts:

```bash
INVOCATION=$(systemctl show ledgeros-acme-staging.service -p InvocationID --value)
# Require a nonempty current invocation ID before running the next command.
printf '%s\n' "$INVOCATION"
journalctl _SYSTEMD_INVOCATION_ID="$INVOCATION" --no-pager
```

| Log / symptom | Meaning / response |
|---|---|
| New ACME account registration, no existing account file, followed by valid status | Normal first use of separate storage; subsequent errors still require investigation |
| Caddyfile formatting warning, admin endpoint disabled | Expected/optional formatting or intentional staging isolation, not failed issuance |
| UDP-buffer warning | Often QUIC advisory, not proof of failure; inspect actual configured protocols/listeners and resolve unexpected UDP listener |
| `trying to solve challenge`, `dns-01` for correct hostname | Challenge underway; wait for the next result, do not delete TXT |
| `certificate obtained successfully` for correct hostname | Issuance evidence; inspect served certificate and cleanup below |
| `403`, `CONSUMER_INVALID`, `Invalid project number` | Compare GCP_PROJECT string, credential project/email, API and billing; see 5.4/5.8 and 6.3/6.4 |
| `permission denied`, DNS API denied | File readability and Cloud IAM are different; check approved principal, role, project/zone discovery and audit log |
| TXT timeout, NXDOMAIN during challenge, SERVFAIL | Compare exact challenge identifier/suffix, public CNAME, assigned NS/SOA, target, propagation and resolver egress; do not manually fabricate TXT |
| unknown module or missing credential | Check custom binary selection, service user, actual env/drop-in, permissions and pinned versions |

If the Cloud project value is wrong, correct the helper and `/etc/caddy/cloud-dns.env` using Nano as in 6.4; verify metadata again. Stop the failed staging unit (`systemctl stop ledgeros-acme-staging.service`), ensure it is inactive, then rerun 9.2 using the same storage. If a failed transient unit remains registered, inspect status and use `systemctl reset-failed ledgeros-acme-staging.service` for that failed unit before retrying after it is unloaded. Do not delete its account keys or production storage or create repeated certificates blindly. For 403, ask the Cloud owner to inspect Cloud Console → APIs & Services → Enabled APIs, Billing → My projects, IAM, and Logging → Logs Explorer (filter Cloud DNS audit events for the relevant time/account; never publish credentials). Do not broaden IAM to compensate for a wrong project identifier.

### 9.3 Inspect served staging certificate and verify TXT cleanup

```bash
set -o pipefail
openssl s_client -connect 127.0.0.1:18443 -servername "$APP_HOST" \
  </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -serial -dates -ext subjectAltName -checkhost "$APP_HOST"
```

Require successful parse, exact hostname in SAN, staging issuer, serial and validity dates. Record the output, successful issuance log and UTC time. The chain is deliberately untrusted: this is an inspection, not a production trust test. If certificate is missing, inspect current logs; do not proceed with an incorrect certificate.

Check cleanup with a public recursive resolver and an actual assigned authoritative nameserver (define `ASSIGNED_NS` from 5.6 again if necessary):

```bash
dig @8.8.8.8 +short CNAME "$CHALLENGE_NAME"
dig @8.8.8.8 TXT "$ACME_DNS_TARGET"
dig @"$ASSIGNED_NS" TXT "$ACME_DNS_TARGET"
```

Expected: CNAME remains exact; no temporary TXT after completed challenge and caching interval. A target NXDOMAIN or NOERROR/no TXT is normal after cleanup; status alone is insufficient if the alias/delegation is wrong. Verify the Cloud DNS zone Record sets and relevant Caddy/Cloud audit logs with its owner. If a TXT remains, first determine whether another challenge is running, allow cache expiry, compare authoritative records; never manually delete an active challenge or permanent record. Escalate a confirmed orphan to the zone owner with explicit change approval.

### 9.4 Choose and document the renewal-evidence path

**Location:** Caddy owner, primary operator and production acceptance owner. A real automatic renewal can take weeks; no initial or manually forced issuance proves it. Document the chosen route and owner, expiry/monitoring and remaining gate. The current manual's original route is A; B is an explicitly proposed acceptance-policy alternative from Issue #53, not automatic approval.

| Route | Procedure and evidence |
|---|---|
| A. Isolated staging automatic renewal | Keep isolated service and its data/config running through renewal window. After reboot rerun 9.2 with same data (not fresh storage). Monitor logs and served cert; record later serial, dates, actual renewal log and TXT cleanup. Coordinate test vs production challenge schedules; if concurrency cannot be safely controlled, stop and select approved alternative. |
| B. Observe first automatic production renewal | If owner approves this alternative, record staging issuance/cleanup, stop staging now and observe the actual production service at its first automatic renewal. Record old/new serial and validity, renewal log, trusted HTTPS and TXT cleanup. This is not a waiver of evidence. |

For B or after A is complete, stop staging:

```bash
systemctl stop ledgeros-acme-staging.service
systemctl is-active ledgeros-acme-staging.service
ss -lntp 'sport = :18443'
```

Expected inactive or unloaded transient unit, no test listener. Preserve only required evidence and arrange retention-aware disposal of staging-only material in `/var/lib/ledgeros-acme-staging` with its owner; it contains private keys. Review the exact path and confirm service stopped before authorized deletion. **Do not delete `/var/lib/caddy` or production certificate storage.** If retaining staging, note transient service must be restarted after every boot. Do not set a fixed assumed renewal date; monitor actual certificate validity and Caddy logs.

Production activation after successful staging issuance may be authorized while renewal evidence is pending. Production acceptance is still pending under the baseline until automatic renewal is observed, unless the responsible owner explicitly adopts and documents a different acceptance policy with risk, owner and due date. Never record "renewal passed" without observed evidence.

### 9.5 Credential rotation and recovery (reference; not routine during initial setup)

**Location:** Cloud IAM and Caddy owners / approved workstation and Ubuntu root. Preserve active credentials until a replacement has been tested (unless compromise suspected: revoke promptly and coordinate recovery). Create approved replacement identity/key or renewable ADC; keep least privilege. Securely transfer it as in 6.3 to a separate protected file, create a separate root-only test env file with same project/target and new credential path, and use 9.1–9.3 with an unused loopback port, separately named unit and fresh isolated data/config directory. Review substitutions before running; coordinate challenge exclusivity. Successful staging issuance and cleanup demonstrate the replacement API access. Record evidence and stop test. During approved maintenance, preserve old active file securely, install replacement with root:caddy 0640, verify service-user access, update approved env path if needed and restart shared Caddy. Check running process, health and trusted certificate; monitor renewal. Existing valid production certificate alone does not prove new DNS credential works (staging test provides that evidence). Revoke old key in Cloud IAM → Service Accounts → account → Keys → select exact old key ID → Delete only after approved replacement succeeds; never delete new key by guessing. Verify old key gone, record ID/date and retention-aware disposal of old copies. Maintain recovery owner, approved secret store or reproducible replacement procedure. If a keyless design is used, rotate/revoke its upstream identity per its owner-tested procedure.

**Gate 9:** staging issuance, served exact-name certificate, TXT cleanup, chosen renewal route and pending/observed renewal evidence documented. No untrusted cert in client trust store. Continue to Phase 10 below, then return to the production runbook for application verification.

## Phase 10. Activate production HTTPS in shared Caddy

**Location:** Ubuntu / root, shared Caddy owner. **Prerequisites:** Phase 7 local health and Phase 8 boot passed; Phase 9 staging issuance/cleanup passed; network restriction controls in place and pending renewal policy acknowledged. **Objective:** issue a trusted certificate for the exact hostname and validate the full HTTPS path. Coordinate maintenance with other Caddy sites.

### 10.1 Recheck exact hostname, env, binary and service config

Load the [operator helper](#infrastructure-shell-inputs) if in a new shell. Before any production certificate request:

```bash
head -n 1 /srv/ledgeros/ops/ledgeros.caddy
head -n 1 /etc/ledgeros-candidate/sites/ledgeros.caddy
check_ledgeros_site candidate
grep -E '^(GCP_PROJECT|ACME_DNS_TARGET|ACME_EMAIL)=' /etc/caddy/cloud-dns.env
readlink -f /usr/bin/caddy
/usr/bin/caddy list-modules | grep -Fx dns.providers.googleclouddns
systemctl cat caddy.service
systemctl daemon-reload
```

Require the approved hostname on both lines, successful candidate validation, matching worksheet settings and the reviewed module-enabled binary. Coordinate a change window with the proxy owner and pause other configuration changes and reloads through activation. Compare the candidate with the current production files locally. Keep any sensitive output private.

```bash
diff -u /etc/caddy/Caddyfile /etc/ledgeros-candidate/Caddyfile
if [ -d /etc/caddy/sites ]; then
  diff -qr /etc/caddy/sites /etc/ledgeros-candidate/sites
fi
```

Exit 1 means differences to review. Stop on read errors. Expect only the approved main-file changes and LedgerOS site. If another site changed, incorporate the current files into the candidate and repeat Phase 6.6 before continuing. Save rollback copies outside the import directory and record the printed path.

```bash
CADDY_SAVED=$(mktemp -d /root/ledgeros-caddy-XXXXXXXX)
printf '%s\n' "${CADDY_SAVED:?}"
cp -a /etc/caddy/Caddyfile "$CADDY_SAVED/Caddyfile"
if [ -f /etc/caddy/sites/ledgeros.caddy ]; then
  cp -a /etc/caddy/sites/ledgeros.caddy "$CADDY_SAVED/ledgeros.caddy"
fi
```

After confirming the backup, promote only the LedgerOS fragment. For a fresh dedicated proxy also install the reviewed candidate Caddyfile. On a shared proxy the owner merges only the approved main-file edits, if any, using `nano /etc/caddy/Caddyfile`.

```bash
if [ ! -d /etc/caddy/sites ]; then
  install -d -o root -g caddy -m 0750 /etc/caddy/sites
fi
install -o root -g caddy -m 0640 /etc/ledgeros-candidate/sites/ledgeros.caddy \
  /etc/caddy/sites/ledgeros.caddy
```

Fresh dedicated proxy only:

```bash
install -o root -g caddy -m 0640 /etc/ledgeros-candidate/Caddyfile /etc/caddy/Caddyfile
```

On both paths validate the actual files as the service user before activation.

```bash
check_ledgeros_site live
```

Require `Configuration checks passed`. On failure stop, restore the saved main file and prior LedgerOS fragment (move a newly added fragment outside the import directory if previously absent), and have the owner validate the restored configuration before releasing the change window. On success follow 10.2 below once, then return to [Step 10 verification](../deployment-manual.md#10-activate-trusted-https).

### 10.2 Enable and apply the correct service action

```bash
systemctl enable caddy.service
systemctl is-active caddy.service
```

Choose **one** action (with shared-service maintenance approval as applicable):

| State | Command |
|---|---|
| Service inactive/stopped (fresh) | `systemctl start caddy.service` |
| Already running, only reviewed site file changed | `systemctl reload caddy.service` |
| Running and binary, unit or environment changed | `systemctl restart caddy.service` |

Check active service and actual executable (path selected by alternatives alone is not proof of running version):

```bash
systemctl is-active caddy.service
systemctl show caddy.service -p ExecStart -p MainPID
PID=$(systemctl show caddy.service -p MainPID --value)
# Require numeric PID greater than zero before continuing.
printf '%s\n' "$PID"
readlink -f "/proc/$PID/exe"
readlink -f /usr/bin/caddy
```

With standard custom-package integration the two resolved paths should be `/usr/bin/caddy.custom`. If running `caddy.default` or old/deleted executable, inspect unit and symlinks:

```bash
update-alternatives --display caddy
ls -l /usr/bin/caddy* /etc/alternatives/caddy
systemctl cat caddy.service
```

If custom alternative is registered, verified and approved, select it (`update-alternatives --set caddy /usr/bin/caddy.custom`), confirm module as in 6.2, then restart service during the approved window and repeat actual PID check. If unit explicitly points at a different binary or shared owner uses a different installation, review/merge its override rather than changing package symlinks arbitrarily. PID 0 or failed restart: inspect `systemctl status caddy.service --no-pager -l` and recent journal, resolve before proceeding. Do not restart repeatedly to force certificate issuance.

### 10.3 Verify production issuance and trusted HTTPS

```bash
INVOCATION=$(systemctl show caddy.service -p InvocationID --value)
printf '%s\n' "$INVOCATION"
# Require a nonempty current invocation ID.
journalctl _SYSTEMD_INVOCATION_ID="$INVOCATION" --no-pager
```

Expect active service, exact hostname under automatic TLS management and either successful certificate acquisition or use of an existing valid production certificate. For site-only reload within the same invocation, use timestamps after the reload (`journalctl -u caddy.service --since '10 minutes ago' --no-pager`) to isolate recent events. Initial account registration and formatting notices are not failures by themselves. Any current permission, propagation or ACME error must be investigated using 9.2. An NXDOMAIN challenge for an unintended domain suffix indicates configuration drift; fix the imported fragment, not public DNS. The service being active does not establish certificate issuance.

Check the effective running route with the shipped preflight (the default local Caddy administration endpoint is used here; for a customized endpoint use approved equivalent evidence):

```bash
set -o pipefail
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
    --imported-site /etc/caddy/sites/ledgeros.caddy
```

Expect `Configuration checks passed`. Resolve any mismatch before release; do not expose the admin API remotely.

Test the full route from Ubuntu without depending on its DNS resolver:

```bash
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

Expected `{"status":"ok"}` with standard certificate validation, **no `-k`**. A TLS error indicates trust/name/issuance; 502 means HTTPS answered but backend failed; return to [Step 7](../deployment-manual.md#7-initialize-the-application) and inspect gateway/Caddy logs. Inspect the served certificate identity (separate from curl trust validation):

```bash
set -o pipefail
openssl s_client -connect "$SERVER_IP:443" -servername "$APP_HOST" \
  </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -serial -dates -ext subjectAltName
ss -lntp
/srv/ledgeros/ops/compose.sh port gateway 8080
```

Require exact SAN, trusted production issuer (not staging), expected validity dates, Caddy private address TCP 443, gateway `127.0.0.1:18080`, administration local-only (normally localhost:2019). Port 80 must not serve LedgerOS; on a dedicated proxy it should not listen. Coordinate other approved shared sites explicitly; remote denied tests in Phase 12 are mandatory. If staging remains active its port is loopback only; check both TCP and UDP listeners with `ss -lntup`.

### 10.4 Finish certificate setup and clean up temporary materials

Repeat public/authoritative TXT cleanup checks in 9.3 for production issuance. Record certificate serial, issuer, validity, trusted curl and cleanup evidence. Keep these resources for automatic renewals:

| Resource | Action |
|---|---|
| Permanent child NS records and challenge CNAME at public parent | Keep |
| Cloud DNS public validation zone, billing/API, approved identity/role | Keep |
| Active credential/ADC and root-only service environment, Caddy config | Keep securely |
| Production persistent ACME/account/certificate/private-key storage | Keep, protected/encrypted recovery set |
| Temporary TXT | Automatically removed by Caddy; investigate if retained, never delete during an active challenge |
| Staging service/storage | Follow chosen 9.4 route; retain evidence; dispose of staging-only private material when approved |
| Downloaded/transfer key copies | Remove unnecessary copies after secure recovery and credential test verified; retain only approved secure copy or recovery method |
| Temporary hosts-file override | Remove after internal DNS is ready (4.1); not evidence of internal DNS |

For the SCP example, after verifying recovery and key installation, as the transferring Ubuntu user remove only the known temporary credential file and empty directory:

```bash
rm -- "$HOME/ledgeros-key-transfer/credential.json"
rmdir -- "$HOME/ledgeros-key-transfer"
```

On the workstation use its approved secure cleanup procedure for the specific original download (e.g. remove the known `KEY_FILE` and review trash, synced/backup locations and retention). Deletion on SSD/snapshot/sync storage does not guarantee erasure; if exposed, revoke/rotate the key. **Never remove the active `/etc/caddy/google-cloud-dns.json`** or delete the Cloud identity just because issuance succeeded. Follow the renewal monitoring in Operations and Phase 14. Do not print/store key contents in the acceptance record.

**Gate 10:** trusted exact-host HTTPS and loopback backend, selected/running reviewed binary, certificate and cleanup evidence. Functional access still requires Phase 11; full production acceptance remains pending. Return to [Step 11](../deployment-manual.md#11-test-approved-clients).
