# Deployment checkpoints and production acceptance

[Return to the installation guide](../deployment-manual.md).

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

**Location:** Ubuntu / root. Notify all Docker and shared-proxy owners; restarting Docker affects unrelated containers. Pause users and integrations and wait for requests, pause backup scheduling as in [Pause backups for maintenance](operations.md#pause-backups-for-maintenance), confirm no backup job is running. If the timer has not yet been enabled (normal initial install), record that fact; do not enable/resume it until Phase 13. If real data exists, take approved recovery checkpoint and use maintenance/recovery procedure, not an improvised restart.

```bash
systemctl restart docker.service
systemctl status ledgeros.service caddy.service --no-pager
dc ps
```

Expect healthy db/web and running gateway; wait for documented readiness and investigate failures. `ledgeros.service` active(exited) is normal for the one-shot unit but is not proof of container health. Repeat [Step 7 running preflight and backend test](../deployment-manual.md#7-initialize-the-application) (verification commands only, not initialization), [Step 10 trusted HTTPS and active route](../deployment-manual.md#10-activate-trusted-https) (verification only, do not restart Caddy just to test), [Step 11 LAN/VPN client checks](../deployment-manual.md#11-test-approved-clients) and independent denied-network checks in 12.1. Check unrelated workload recovery with owners.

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
. /root/ledgeros-site.sh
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

**Gate 12:** approved and denied evidence before/after both restarts, header behavior, healthy recovery, recorded time and persistence evidence (or separately pending isolated test). Return to [Step 13](../deployment-manual.md#13-prove-backup-and-recovery).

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
