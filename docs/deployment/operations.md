# Operations and monitoring

[Return to the installation guide](../deployment-manual.md).

## Operate and monitor

### Inspect the service

After reconnecting, enter the root shell, load `. /root/ledgeros-site.sh` (which defines `dc`) as in [shell conventions](configuration-reference.md#shell-conventions). Run:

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

Complete the [chosen automatic-renewal test](dns-and-certificates.md#phase-9-test-dns-authorization-in-isolated-caddy-staging) and record actual renewal evidence under Phase 14. For production, from an approved client use the [Step 11 trusted health check](../deployment-manual.md#11-test-approved-clients) and inspect the served certificate with the [Phase 10.3 OpenSSL command](dns-and-certificates.md#103-verify-production-issuance-and-trusted-https) using the actual hostname/address. Record serial/expiry, inspect Caddy logs for renewal attempts, confirm TXT cleanup and alert before expiry (at least 14 days, earlier if needed). Monitor from another device; on expiry risk investigate promptly with DNS/Caddy owners rather than deleting production storage or bypassing trust. Monitor the certificate served to clients. Keep Caddy's configuration, DNS credential and persistent certificate data in its protected recovery set. Record zone ownership, project ID, target, CNAME and secure credential recovery location. Recheck production renewal and alerts after credential rotation. Use monitoring on another host so that a powered-off server is detected. Record the monitoring jobs, time zone, recipients and escalation contacts. Detect missing runs as well as explicit failures. Approve the schedules against the acceptable data loss and downtime in the worksheet.

Plan Ubuntu, kernel, Docker and container upgrades in maintenance windows. Do not automatically pull or deploy application image tags. After maintenance, check HTTPS, denied-network behavior and backup scheduling.

### Pause backups for maintenance

**Location:** Ubuntu / root. Before a recovery checkpoint, upgrade or planned shutdown, record whether the timer was enabled (`systemctl is-enabled ledgeros-backup.timer`), stop new scheduled backups and wait for any running job:

```bash
systemctl stop ledgeros-backup.timer
systemctl is-active ledgeros-backup.service
```

If the service reports `activating` or `active`, wait for it to finish and check its result. Do not terminate a working backup merely to proceed. If it is failed, investigate before taking the maintenance checkpoint. Continue when no backup is running.

After maintenance and validation, resume only a timer that was previously enabled. If it has not yet been enabled, leave scheduling to [13.6](backup-and-recovery.md#136-schedule-local-backups-and-verify-the-next-run):

```bash
systemctl start ledgeros-backup.timer
systemctl list-timers ledgeros-backup.timer --all
```

A catch-up run may start immediately. Resume the timer only after the maintenance checkpoint is complete and the service is ready.

### Stop and resume the application

**Location:** Ubuntu / root, owners informed. For planned shutdown, pause user activity and integrations, pause backups as above, wait for requests to finish, and take a verified checkpoint using [Phase 13.3](backup-and-recovery.md#133-capture-a-recovery-checkpoint). Then:

```bash
systemctl stop ledgeros.service
```

To resume after validation permits it:

```bash
systemctl start ledgeros.service
dc ps
```

Check HTTPS and denied-network behavior, then resume users/integrations and the backup timer. If you manually stopped containers with Compose while the unit still reports active, use `systemctl restart ledgeros.service` to bring its state back into agreement. Never unplug power as the normal shutdown method.
