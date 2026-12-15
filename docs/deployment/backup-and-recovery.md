# Backup, restore and incident recovery

[Return to the installation guide](../deployment-manual.md).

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

In the Ubuntu root shell, verify no backup is running with `systemctl is-active ledgeros-backup.service` and the maintenance coordination in [Operations](operations.md#pause-backups-for-maintenance). An inactive/unstarted unit is normal before scheduling. This command is the manual online backup procedure; for the initial acceptance rehearsal use the frozen checkpoint in 13.3 instead of taking an unrelated dump. Run only when no other backup is running:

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

Use this procedure for the initial restore rehearsal and before an upgrade. First pause users and integrations, pause the backup timer using [Pause backups for maintenance](operations.md#pause-backups-for-maintenance) and wait for any job to finish. Confirm that no other process can write to the database; stop external writers with their owners. Record whether the timer was enabled; on an initial install it should not yet be enabled. Leave `db` running.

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

**Gate 13:** verified checkpoint, encrypted off-host copy and recovered dump, isolated restore/reconciliation, timer and receipt/alert evidence. Return to [Step 14](../deployment-manual.md#14-sign-off-before-live-books).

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
