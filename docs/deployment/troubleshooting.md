# Troubleshooting

[Return to the installation guide](../deployment-manual.md).

## Troubleshoot

Start with inspection. Preserve the books and logs; do not reset or reinitialize storage to see whether it helps. Run server commands in the Ubuntu root shell with [operator helper](configuration-reference.md#shell-conventions) loaded.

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

For DNS diagnosis only, an approved client can bypass DNS while retaining certificate verification. Set actual APP_HOST and SERVER_IP on the client as in [Phase 4](prerequisites.md#phase-4-configure-internal-dns-and-network-access), then run:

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

The running check requires the application to be running. If it fails, start with the named setting or component. See [preflight scope](configuration-reference.md#what-preflight-verifies). Through Step 9 use `--imported-site /etc/ledgeros-candidate/sites/ledgeros.caddy` in the checks above and run `check_ledgeros_site candidate` after loading the helper. After promotion use `check_ledgeros_site live` for the production files. For Caddy failure isolate the current invocation; see [certificate diagnostics](dns-and-certificates.md#92-validate-and-start-the-transient-service). Never post complete environment variables, credentials, secret-bearing JSON or accounting snapshots in public issues.
