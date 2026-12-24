# Production upgrades, hostname changes and rollback

[Return to the installation guide](../deployment-manual.md).

## Upgrade and roll back

Use this procedure to deploy a new production application release while keeping the existing hostname. Follow the steps in order during an approved maintenance window. If you need to change or adopt a hostname, use [Change or adopt a hostname](#change-or-adopt-a-hostname) separately.

**Where:** Use a separate staging/development environment for release testing and the production Ubuntu root shell for deployment. The production commands below assume the [operator helper](configuration-reference.md#shell-conventions) is loaded and `dc` is available.

**Before starting:** Select an approved release, test it in staging, agree on a rollback plan, and identify the owners who will pause and resume users, integrations, and backups. Keep the existing hostname and database volumes. Stop on a failed command or unexpected result and investigate before continuing.

Shared Caddy has its own release and reload procedure. If the LedgerOS site fragment changes, have the proxy administrator merge, validate and reload it separately. Retain the previous site fragment with the protected recovery set.

### 1. Prepare and test the release

Use a separate staging environment to test the approved source, dependencies, migrations, HTTPS, static files and integrations. Run the repository's container tests from a development checkout. Review known application defects before scheduling the upgrade.

On production, record the old Git commit and the current `LEDGEROS_APP_IMAGE` value from the protected configuration. Retain the old image and recovery set. Record all base-image digests and package versions used by the release. Preserve image archives or protected registry copies; a tag in the server's disposable image cache is insufficient.

To archive an image, replace both placeholders with the actual protected destination and image tag:

```bash
docker image save --output /protected/path/release-image.tar ledgeros-server:APPROVED_RELEASE_ID
sha256sum /protected/path/release-image.tar
```

Encrypt and transfer the archive and checksum with the recovery set. To load a retained archive, use `docker image load --input /protected/path/release-image.tar` with its actual path. An image archive does not contain database volumes or runtime settings.

### 2. Stop writes and select the new source

Schedule downtime. Pause users, integrations and the backup timer; wait for active requests and backups. Capture a [verified recovery checkpoint](backup-and-recovery.md#133-capture-a-recovery-checkpoint). Keep `db` running and `gateway`/`web` stopped.

Fetch the approved release. Replace the revision placeholder before running:

```bash
git -C /srv/ledgeros/release status --short
git -C /srv/ledgeros/release fetch --tags origin
git -C /srv/ledgeros/release checkout YOUR_APPROVED_REVISION
git -C /srv/ledgeros/release rev-parse HEAD
```

Run the status command first. If it shows uncommitted changes, stop and resolve them before checkout; do not discard them. After checkout, record the commit printed by `rev-parse`. Review the release’s deployment changes and update installed files as needed; see [Review deployment changes](#review-deployment-changes).

### 3. Build and check the new image

Open `nano /srv/ledgeros/ops/runtime.env` and set `LEDGEROS_APP_IMAGE` to a new release tag, for example `ledgeros-server:release-20261201-1`. Use a different tag for every different build. Preserve the old value in the upgrade record.

```bash
dc config --quiet
dc build web
dc run --rm --no-deps web pip freeze
python3 /srv/ledgeros/ops/preflight.py
```

The build must succeed. Retain the package-version output with the release record, archive the new image, and resolve preflight findings. `pip freeze` reports installed package versions, not environment secrets. Avoid publishing environment dumps.

### 4. Apply reviewed migrations and restart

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

### 5. Verify production and resume operations

Keep users, integrations and other writers paused throughout these checks. Stop on a failed command or unexpected result; keep writes paused and follow [application rollback](#roll-back-an-application-release). Record the results and involve the accounting and network owners.

**Ubuntu root shell:** load the operator helper if necessary, then verify the running services and active HTTPS route. Run the commands separately; stop if one fails.

```bash
. /root/ledgeros-site.sh
dc ps
dc port gateway 8080
python3 /srv/ledgeros/ops/preflight.py --running \
  --imported-site /etc/caddy/sites/ledgeros.caddy
systemctl is-active caddy.service
set -o pipefail
curl --fail --silent --show-error http://localhost:2019/config/ |
  python3 /srv/ledgeros/ops/preflight.py --config-only --caddy-json \
    --imported-site /etc/caddy/sites/ledgeros.caddy
curl --fail --show-error --resolve "$APP_HOST:443:$SERVER_IP" \
  "https://$APP_HOST/api/v1/health/"
```

Expect healthy `db` and `web`, running `gateway`, a `127.0.0.1:18080` mapping, `Preflight passed`, Caddy `active`, `Configuration checks passed` and `{"status":"ok"}`. The helper supplies the actual `APP_HOST` and `SERVER_IP`. Do not bypass certificate validation. If the Caddy admin API is configured differently, obtain equivalent approved active-configuration evidence from its owner. These checks do not require enabling, reloading or restarting Caddy.

**Approved LAN and VPN clients:** on each client, replace the example with the actual hostname and use normal DNS:

```bash
APP_HOST='ledgeros.example.net'
dig +short A "$APP_HOST"
dig +short AAAA "$APP_HOST"
curl --fail --show-error "https://$APP_HOST/api/v1/health/"
curl --head "https://$APP_HOST/admin/login/"
curl --head "https://$APP_HOST/static/admin/css/base.css"
curl --fail --show-error -H 'X-Forwarded-Proto: http' \
  "https://$APP_HOST/api/v1/health/"
```

Expect the assigned private IPv4, no unintended IPv6, health `{"status":"ok"}` for both requests and HTTP 200 for login and CSS. In a browser, open `https://YOUR_HOSTNAME/admin/` with the actual hostname; verify trusted HTTPS, styled login, and successful login and logout. Do not enter trial transactions into live books.

**Network owner and independent clients:** on the server inspect `ss -lntup` and `docker ps --format 'table {{.Names}}\t{{.Ports}}'`. On an approved Mac, substitute the actual server address and run:

```bash
SERVER_IP='192.168.50.20'
for port in 80 443 18080 2019 18443 8000 5432; do
  nc -G 3 -zv "$SERVER_IP" "$port"
done
```

On Linux use `nc -w 3 -zv` instead. On the dedicated reference host, only 443 should succeed remotely; document authorized unrelated-service exceptions on a shared host. Have the network owner check denied LAN, guest, VPN and outside paths, including actual public NAT, IPv6 and tunnel routes. A denied-source connection to LedgerOS is a blocker. Record sources, destinations and results; see [network path details](production-acceptance.md#121-test-host-listeners-and-independent-network-paths).

**Reconcile the existing books:** with writes still paused, use the recorded directory for the verified pre-upgrade checkpoint from step 2. Replace the placeholder with that directory. Snapshot output contains confidential accounting data; keep it in the protected checkpoint directory.

```bash
export LEDGEROS_CHECKPOINT_DIR=/srv/ledgeros/backups/checkpoint-REPLACE_WITH_RECORDED_NAME
test -r "$LEDGEROS_CHECKPOINT_DIR/after.json"
umask 077
dc run --rm -T \
  -v /srv/ledgeros/ops/recovery_snapshot.py:/tmp/recovery_snapshot.py:ro \
  web python /tmp/recovery_snapshot.py > "$LEDGEROS_CHECKPOINT_DIR/post-upgrade.json"
diff -u "$LEDGEROS_CHECKPOINT_DIR/after.json" "$LEDGEROS_CHECKPOINT_DIR/post-upgrade.json"
```

Require a successful snapshot and a `diff` exit status of 0 with no differences. Investigate any difference or error before proceeding, including changes from reviewed data migrations. Have the accountant compare recent source references, period states and control balances against the checkpoint records and approve the reconciliation. A matching snapshot alone does not prove the original accounting was correct.

Docker restart and full host reboot tests are **not required for every application-only upgrade**. Perform the [restart recovery tests](production-acceptance.md#phase-12-test-denied-paths-and-restart-recovery) when required by the approved change or acceptance plan, with their maintenance, owner notification, backup and console-access prerequisites. Repeat health and network checks after each restart.

If manual Compose operations have left the service unit active, bring it back into agreement during the maintenance window:

```bash
systemctl restart ledgeros.service
dc ps
```

Recheck HTTPS and service health. Once all checks and reconciliation pass and the responsible owner authorizes resumption, resume users/integrations and any previously enabled backup timer using [Pause backups for maintenance](operations.md#pause-backups-for-maintenance). Retain logs, release identifiers, images and the checkpoint.

### Review deployment changes

Review changes with `git -C /srv/ledgeros/release diff OLD_APPROVED_COMMIT NEW_APPROVED_COMMIT -- deploy/ubuntu`, substituting the actual commits. Compare changed templates with installed files in `/srv/ledgeros/ops` and apply reviewed changes explicitly. Compare specific non-secret files with `diff -u` locally, accounting for rendered paths. Do not diff or publish runtime secrets. Repeat the shipped preflight and `check_ledgeros_site live` for unchanged proxy settings.

If the proxy configuration changes, prepare a [candidate tree](dns-and-certificates.md#65-prepare-the-site-fragment-and-main-caddyfile) and follow Phase 10 for promotion. For pre-#52 installations, follow [hostname adoption](#change-or-adopt-a-hostname) first. Do not overwrite installed files with templates containing unrendered paths; rerunning setup does not update existing files. Local edits to scripts need to be reviewed and merged; ordinary site-specific settings are configuration, not script edits.

### Roll back an application release

If the old application remains compatible with the current database schema and data, a code-only rollback may be possible. Confirm this against the tested migration plan. Select the old source and compatible installed settings, restore the old `LEDGEROS_APP_IMAGE` value, ensure its retained image is loaded, and recreate/validate services as above without applying new migrations.

If compatibility is uncertain or a migration changed data incompatibly, use the verified pre-upgrade backup in a fresh recovery environment with the matching old image/configuration. Reconcile transactions accepted since that backup before reopening writes. Do not run reverse migrations on the live books without a reviewed recovery plan.

Do not select an older PostgreSQL major-version image against an existing data directory. Major database upgrades need a separate planned migration and restore rehearsal.

## Change or adopt a hostname

**Where:** Ubuntu root, Caddy/DNS and accounting owners. This procedure adopts a manually corrected existing installation (including one with no `ops/hostname`) or changes an installed hostname. It is not a fresh setup. A pre-Caddy installation terminating TLS in Nginx needs a separate migration. The current repository procedure is the basis; confirm your selected release implements these options. Keep the same database project and volumes.

### Prepare the recovery point

Record old name, release, DNS, proxy and client URLs. Arrange a maintenance window and pause users, integrations and scheduled backups. If the old installation has no helper, define `dc` first with `dc() { /srv/ledgeros/ops/compose.sh "$@"; }`. [Capture a frozen recovery checkpoint](backup-and-recovery.md#133-capture-a-recovery-checkpoint). Keep `db` running, `web` and `gateway` stopped. Select the approved release containing the Issue #52 installer. Save the current files before adoption:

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

Verify the proposed DNS name **before** changing the installation. For adoption enter the working, manually corrected name. For a rename keep the old records available for rollback. Use the [internal DNS](prerequisites.md#phase-4-configure-internal-dns-and-network-access) and [public delegation](dns-and-certificates.md#phase-5-establish-public-certificate-validation-and-authorize-caddy) procedures to prepare the approved records. The normal helper reads the old name or fails on a legacy installation. Use the following independent variables for these checks, substituting your actual worksheet values.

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

Create or update the [operator helper](configuration-reference.md#shell-conventions) with the approved DNS parameters and the current two-mode `check_ledgeros_site` function, then reload it. Confirm the newly derived challenge owner and target before proceeding.

```bash
. /root/ledgeros-site.sh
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

Require healthy web, successful Nginx test and `Preflight passed`. If changing the name or credential, coordinate the isolated [staging issuance test](dns-and-certificates.md#phase-9-test-dns-authorization-in-isolated-caddy-staging) with fresh isolated test storage, preserving old evidence and avoiding concurrent challenge writers. Follow [production activation](../deployment-manual.md#10-activate-trusted-https) for the reviewed reload/restart. Verify trusted HTTPS, browser login, assets, actual DNS, approved/denied access and accounting checkpoint. Update integration URLs, bookmarks and monitoring; retire old DNS only with owner approval after cutover. Resume writes and backups only when the operator/accounting owner approves.

### Roll back a hostname change

Keep writes paused. Restore the prior release and the saved ops directory as a complete set (move failed directory aside rather than overwriting the only copy); restore saved imported fragment or withdraw the newly created site if previously absent. Restore changed units, DNS/environment, operator helper and client URLs. Recreate web then gateway with prior reviewed configuration and image. Have the shared Caddy owner validate and reload/restart as appropriate; check old trusted URL, approved/denied paths and original books/checkpoint before reopening. The hostname change itself does not alter database data, so a database restore is not normally needed; investigate independently if reconciliation fails.
