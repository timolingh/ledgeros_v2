# Deployment validation and maintenance

The [production runbook](deployment-manual.md) is the executable application document. [Infrastructure](dns-and-certificates.md) and [development](../../archived_docs/2026-12-30/docs/development.md) have separate entry points. Former application chapters retain compatibility headings and links only; update the runbook rather than reintroducing competing procedures.

## Release applicability

The consolidated runbook adds `deploy/ubuntu/prepare_upgrade.py`. It is not present in `v0.2.0-alpha`; publish it in a new reviewed release before directing an operator to use that upgrade path. A source checkout, installed ops directory and running image can be three different versions. Record all three. `setup.py` still preserves installed files and is not an upgrade command.

The candidate tool renders new scripts/settings/units in a private directory, retains existing runtime credentials and integration configuration, and leaves the live installation untouched. Review custom configuration before promotion. The tool deliberately does not automate service changes, schema migration, proxy activation or accounting reconciliation.

## Operator helper package — issue #57

This change adds installed application and infrastructure helpers and a separate, non-executable `ops/operator-site.env`. Setup preserves existing files. Upgrade preparation preserves the site settings and stages new helper code for review. The installed hostname remains the only hostname source. Older releases do not contain this package; use a reviewed release containing issue #57 and the runbook's [adoption procedure](deployment-manual.md#adopt-packaged-operator-helpers).

Legacy settings are transferred by operator review, without executing or overwriting the old `/root` helper files. Custom functions remain in those files for explicit review. Loading helpers and candidate/live validation do not activate Caddy or prepare missing infrastructure.

Package tests use temporary installation directories and a stubbed `systemd-run`, with the actual packaged preflight checking adapted Caddy JSON and the selected site fragment. This verifies selection and failure propagation, not real Ubuntu service behavior or certificate issuance. Independent Ubuntu/DNS/TLS and operator adoption acceptance remain pending.

Validation on 30 December 2026 used the issue57 working tree based on `ceecbd0`, temporary installer roots, and a new isolated `ledgeros-docs-qa` database. The full suite passed: 239 tests. The final deployment-only rerun passed: 48 tests. Django system checks passed and migration checks reported no changes with the QA database available. Six existing Django CheckConstraint deprecation warnings remain. No application behavior or database migrations changed.

Commands executed from the repository root:

```bash
docker compose -p ledgeros-docs-qa -f docker-compose.nginx-dev.yml run --rm web sh -c 'python manage.py check && python manage.py makemigrations --check --dry-run && pytest'
docker compose -f docker-compose.yml run --rm --no-deps web sh -c 'pytest deploy/ubuntu/tests -o addopts= -q && python scripts/check_deployment_docs.py'
```

The documentation checker passed with zero errors; it checks local links and Bash syntax without executing the procedures. Before live acceptance, an administrator must follow fresh setup or legacy adoption, reconnect and load each helper, validate the prepared candidate and live trees, and confirm that local values and unrelated shared infrastructure remain intact.

## Executed checks for the consolidation

Validation was run in the isolated `ledgeros-docs-qa` Compose project on Docker Desktop, with the new Nginx development file. It did not operate on docker-forte, shared Caddy, DNS or production books.

- Built the development image; initialized a new PostgreSQL database; applied migrations; collected 154 static files; started healthy database/web and the Nginx gateway.
- Django system checks and migration-drift checks passed.
- The full application/deployment pytest suite passed (216 tests). All 31 deployment tests also passed in a targeted rerun after the final directory-ownership guard. Six existing Django CheckConstraint deprecation warnings remain.
- Added candidate-preparation coverage using the actual pre-hostname validator/configuration pair from commit `c26daec`, absent hostname/staging files and a local Nginx customization. Checks cover untouched live files, retained credentials/registry, rendered target paths, successful candidate configuration preflight and rejected rename/missing-name/symlink inputs.
- Nginx configuration validation and the HTTP smoke test passed: health, collected CSS, CSRF login and protected password change. A Compose down/up cycle retained database/static storage and passed the smoke test again. The isolated QA containers and volumes were removed after validation.
- Bash syntax and local-link checks run through `scripts/check_deployment_docs.py` without executing documentation blocks.

The local Docker Engine is 25.0.3. It is suitable for these isolated development checks but does not meet this runbook's production Engine 28+ baseline. Installer tests use temporary paths and stub external Docker commands where appropriate. No real Ubuntu systemd, host firewall, DNS issuance or renewal result is implied by these tests.

## Reproduce local validation

From a development checkout, use a unique disposable project; do not reuse production project names or volumes. Run the development guide's build/migration/collectstatic/start sequence with `docker compose -p YOUR_QA_PROJECT -f docker-compose.nginx-dev.yml` in place of `dev`. Then run in its web container:

```bash
python scripts/check_deployment_docs.py
python manage.py check
python manage.py makemigrations --check --dry-run
pytest
python scripts/smoke_nginx_development.py
```

The smoke script requires a running gateway and disposable Nginx-development settings. It checks health, CSS, login and a CSRF-protected password change with a temporary admin that is deleted afterwards. It must not be pointed at production data.

## Validation and limitations

These required scenarios remain separate from local test success:

| Scenario | Remaining evidence |
|---|---|
| Fresh Ubuntu install | Independent operator follows runbook from empty host/storage; real service units, private access and production prerequisites verified |
| Existing DNS/Caddy reuse | Application install and deliberate reinstall preserve actual certificates, credentials and unrelated shared sites |
| Real upgrade with books | Full supported old-to-new release transition, image retention, custom unit/settings merge, migrations and accounting reconciliation |
| Legacy mixed installation | End-to-end upgrade from old installed scripts/new source on Ubuntu; fixture preparation checks alone do not certify promotion/recovery |
| Failed/interrupted upgrade and rollback | Failure before/after migration, reconnect checkpoints, schema-compatible rollback and separate incompatible-schema restore/cutover |
| Host recovery | Actual Docker restart and Ubuntu reboot, disk unlock, mount/network timing and shared-workload recovery |
| Network and TLS | Independent approved/denied client paths, normal DNS, trusted HTTPS and observed renewal or explicit acceptance-policy decision |
| Recovery | Encrypted off-host receipt, retrieval/decrypt, restored nonempty books, accountant comparison and measured RPO/RTO |
| Operator usability | A second administrator completes supported tasks without chat-only instructions; every clarification becomes a documented correction |

Do not mark the sprint's production acceptance complete until the applicable scenarios are observed. The [sprint plan](../../archived_docs/2026-12-30/docs/deployment/documentation-sprint-plan.md) supplies the broader acceptance matrix. Historical rubric ratings in [the prior assessment](../../archived_docs/2026-12-30/docs/deployment-manual-review.md) are superseded as current evidence.

## Keeping the runbook usable

- Keep required application commands in one document. References may explain fields; they must not hide required steps.
- Define inputs, files and helpers before first use, including reconnection and interrupted-run behavior.
- Keep new/reused infrastructure explicit. Never turn a routine application verification into an unannounced Caddy reload or certificate issuance.
- Preserve both direct Django and Nginx development workflows; test proxy/static/login behavior when settings or templates change.
- Revalidate external provider procedures against current primary documentation when changing those instructions. Existing provider UI/pricing material retains its original review dates; this consolidation did not reverify those external facts.
- Preserve historical inbound links or update every known reference when moving headings. Run the documentation checker in the development container.
