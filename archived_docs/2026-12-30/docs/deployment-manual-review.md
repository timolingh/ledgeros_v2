# LedgerOS Deployment Manual Rubric and Assessment

**Historical assessment, superseded for the current runbook.** The ratings and statements below describe earlier revisions. Operator experience exposed missing helper/hostname prerequisites and mixed installed/source tooling during upgrades. They do not certify the consolidated runbook or its new upgrade tool. Current executed checks and remaining Ubuntu/operator acceptance work are recorded in [maintainer notes](../../../docs/admin/maintainer-notes.md); retain the historical record without treating its scores as current evidence.

## Shared Caddy verification

The [current deployment manual](../../../docs/admin/deployment-manual.md) covers a fresh Ubuntu installation behind a separately managed Caddy service. Django system and migration checks passed against disposable PostgreSQL, and the Docker suite passed all 199 tests. Caddy with the Google Cloud DNS module parsed the production site's private listener, hostname and DNS-01 policy. In a local smoke test with a trusted test certificate, Caddy returned HTTP 200 for health, Admin login and Admin CSS through the packaged gateway, including requests that supplied an incorrect forwarded scheme.

Google Cloud DNS issuance, renewal and target-host network and boot acceptance remain pending. The assessments below cover the earlier Ubuntu package that terminated TLS in Nginx.

## Readability review — 1 December 2026

The revised [deployment manual](../../../docs/admin/deployment-manual.md) is assessed at **4/5 for readability** against the practical standard established by its rewritten Configuration and command convention section. This supersedes the historical 5/5 clarity rating below. The earlier review placed too much weight on coverage and too little on whether a reader could execute each procedure without filling in missing steps.

This review covers the document and its agreement with the repository scripts. It is not a new live deployment test or a recalculation of the historical overall score. The prior 95/100 score and recorded runtime tests below describe the earlier assessment, not new evidence from this revision.

### Readability standard and result

A rating of 4 means an Ubuntu administrator unfamiliar with LedgerOS can follow the main procedures, with explicit handoffs for site-specific DNS, network, certificate and accounting decisions. A rating of 5 would additionally require observed use by a representative administrator and complete, tested site-specific provider procedures.

| Criterion | Rating | Evidence in the revised manual |
|---|---:|---|
| Command context | 4/5 | Identifies Ubuntu versus client commands, root shell, working directory rules, temporary helpers and reconnection steps |
| Actionable sequence | 4/5 | Separates setup, build, migrations and startup; installs boot/firewall services before client access; adds maintenance and upgrade commands |
| Plain language | 4/5 | Explains service names, CIDR, A/AAAA, CA/SAN, migrations and normal service completion; separates technical details from actions |
| Results and failures | 4/5 | Gives expected outputs/statuses, stop conditions, backup result checks, checksum checks and snapshot comparison outcomes |
| Navigation and required inputs | 4/5 | Provides an installation worksheet, ordered contents, provider responsibilities, acceptance evidence and a handoff record |

### Corrections and verification

- Replaced the repository URL placeholder with the actual HTTPS URL and explained private-repository authentication and the SSH alternative.
- Replaced undefined `LEDGEROS_ROOT` references with explicit standard installation paths.
- Added unique private checkpoint directories and explained how to associate their snapshots with the selected completed dump.
- Defined the backup/checkpoint variables and the separate restore helper, including what must be repeated in a new shell.
- Added checks for an unused restore project before creating its database.
- Replaced stale certificate cross-references with actual paths and a link to the helper definition.
- Explained timer pauses, successful backup-service completion, restart/reboot checks, release selection, image building and service-state recovery.

Verification for this revision: all Bash command blocks were checked with `bash -n` without executing deployment commands; local file links and heading/explicit-anchor targets were checked; `git diff --check` passed. Commands were compared with `setup.py`, the Compose wrapper/configuration, backup/firewall scripts, Dockerfile and systemd templates. No runtime code changed and no installation, firewall, service, database or network operation was executed.

Remaining limits: certificate-provider commands, network policy implementation, off-host encryption/transfer and specialized application acceptance tests require the site's authorized administrators. The manual identifies those handoffs and requires recorded evidence. Live Ubuntu startup, restart filtering, renewal, restore and operator usability remain to be demonstrated. These limits are why the readability rating is 4/5 rather than 5/5.

## Historical assessment — 30 November 2026

The following rubric, scores and executed checks are retained as historical evidence. Its 5/5 clarity rating is superseded by the review above.

Reviewed 30 November 2026 against base revision `d16d431` plus this working tree. This is the author's assessment of the [deployment manual](../../../docs/admin/deployment-manual.md) and [packaged workflow](../../../deploy/ubuntu/README.md) for Docker Engine on Ubuntu Server, with internal HTTPS at `ledgeros.forteresources.com`. The revised score is **95/100**, up from the previous 91/100. It measures the documented, tested deployment workflow, not acceptance of a particular live Ubuntu server.

## Rubric

Rate each criterion from 1 to 5: 1 means inadequate, 3 means usable with material gaps, and 5 means complete for the stated documentation scope with supporting review evidence. Ratings 2 and 4 represent intermediate performance. Weighted points equal rating divided by 5 times weight.

Acceptance requires at least 90/100, ratings of at least 4 for technical accuracy, HTTPS/network controls and backup/recovery, and no known destructive or misleading instruction. Site-specific values and unexecuted acceptance tests must be identified rather than treated as completed work.

| Criterion | Weight | Standard for full credit |
|---|---:|---|
| Technical accuracy | 20% | Architecture, settings, commands and examples agree with LedgerOS and the selected platform. Current capability is distinguished from proposed configuration. |
| Reproducibility | 20% | Required inputs, files, permissions, command context, execution order, stop conditions and expected results are explicit. Placeholders cannot silently pass as a completed installation. |
| HTTPS and network controls | 15% | Exact hostname, internal DNS, trusted TLS, certificate lifecycle, proxy trust, port isolation and permitted/denied network tests are specified. Initial exposure is controlled. |
| Backup and recovery | 15% | Failure handling, complete recovery scope, off-device protection, isolated restore, data comparison and source-system reconciliation are actionable. Destructive shortcuts are excluded. |
| Operations and upgrades | 10% | Startup, health, monitoring, backup scheduling, ownership, maintenance, image retention, rollback and incident escalation have usable procedures. |
| Platform suitability | 10% | Addresses the selected host's runtime, filesystem/UID access, resources, storage, security and startup dependencies. For Ubuntu this includes Docker Engine, systemd, Linux permissions and Docker-aware firewall rules. |
| Clarity and navigation | 5% | Defines essential terms, organizes tasks in execution order and separates commands, site decisions, checks and recovery actions. |
| Verification evidence | 5% | Records meaningful executed checks and their limits, distinguishes simulation from live acceptance and provides explicit pending checks. |

## Comparison with the previous edition

The same rating scale, weights, formula, critical minimums and acceptance rules are retained. Platform suitability remains a 10% criterion assessed for Ubuntu. The baseline is the previous 91-point Ubuntu manual, which required administrators to construct deployment files manually. Repository packaging and a tested installer address that reproducibility gap; remaining site inputs and acceptance tests remain explicit.

| Criterion | Previous rating | Previous points | Ubuntu rating | Ubuntu points |
|---|---:|---:|---:|---:|
| Technical accuracy | 4 | 16 | 4 | 16 |
| Reproducibility | 4 | 16 | 5 | 20 |
| HTTPS and network controls | 5 | 15 | 5 | 15 |
| Backup and recovery | 5 | 15 | 5 | 15 |
| Operations and upgrades | 5 | 10 | 5 | 10 |
| Platform suitability | 5 | 10 | 5 | 10 |
| Clarity and navigation | 5 | 5 | 5 | 5 |
| Verification evidence | 4 | 4 | 4 | 4 |
| **Total** | | **91/100** | | **95/100** |

## Revisions made

The current revision implements the installation rather than asking administrators to assemble it. `deploy/ubuntu/setup.py` installs the packaged configuration/scripts/units into ROOT/ops, creates protected directories and generates independent random secrets. It preserves existing configuration, secrets, certificates and backups on repeat runs, rejects unsafe destinations and conflicting inputs, and starts no services. `--install-systemd` copies but never enables units. The manual now starts with cloning and running setup, then follows the generated workflow; embedded duplicate configuration/script listings were removed in favor of maintained source files.

The package adds a Compose wrapper to prevent caller environment overrides, strict data-only configuration parsing, certificate SAN/key/expiry checks, failure-safe backup/checksum handling, and automated installation/failure-path tests. The image and full Nginx/Gunicorn/PostgreSQL workflow were exercised in a separate stack. The previous Ubuntu conversion also supplied:

- Replaced Docker Desktop/macOS setup with Ubuntu Server 24.04 LTS, rootful Docker Engine, named sudo administration, SSH/console recovery, target-architecture images, time synchronization and monitored native storage.
- Moved the deployment to root-owned `/srv/ledgeros`, renamed the settings module/Compose file/project consistently, and documented Linux bind-mount UID permissions, GNU `stat` and `sha256sum`.
- Retained loopback-first startup and changed LAN enablement to the assigned private IPv4 rather than all interfaces.
- Added an iptables-backend `DOCKER-USER` restriction with conntrack original-destination/direction matching, upstream ACL coverage during restarts, and an explicit boundary for native nftables/direct-routing configurations. Explained why UFW host rules alone are insufficient.
- Added firewall and application systemd units, readiness-aware startup without boot-time migrations or image builds, mount/network prerequisites and reboot verification without interactive login except documented disk unlock.
- Added a root-run systemd backup service/timer with locking, UTC scheduling, missed-run catch-up, failure visibility and maintenance pause instructions. Encryption/off-host transfer remains a separately monitored stage.
- Preserved failure-safe backups, read-only recovery fingerprints, isolated restore, image retention and financial reconciliation. Added guidance for migrating existing macOS books through logical backup/restore rather than copying Docker VM files or reloading opening balances.

The hostname revision uses `[appname].forteresources.com`, specifically `ledgeros.forteresources.com`, throughout Nginx, Django allowed hosts/CSRF origins, the Compose healthcheck, certificate validation and client commands. The manual supplies a maintenance procedure for existing installations, since setup preserves installed files. Certificate tests reject the bare domain and another application subdomain. The rubric and **95/100** score are unchanged.

## Final rating rationale

**Technical accuracy 4/5.** The actual production image built, ran as UID 10001, applied migrations and collected static files. Nginx served verified-name HTTPS health/login/CSS requests, and a real PostgreSQL restore matched the source fingerprint. Actual Ubuntu boot, filtering, renewal and off-host recovery acceptance remain pending; 5 would overstate target-platform verification.

**Reproducibility 5/5.** The repository package now creates the documented layout, scripts, configuration, secrets and unit templates through one installer. Tests prove first installation, repeat-run preservation, conflict/symlink rejection, private permissions and explicit unit copying. The installed wrapper fixes the Compose file/project and neutralizes caller interpolation overrides. The administrator supplies explicit site IP/CIDR, DNS, certificate, approved image references and off-host backup integration; those are identified configuration inputs, not missing files to author. Upgrades preserve site edits and require explicit template review.

**HTTPS and network controls 5/5.** The design retains exact-name TLS, internal DNS, certificate renewal, proxy header replacement and unpublished application/database ports. It now adds private-interface publication, Docker forwarding restrictions and continuous upstream protection, with denied-network tests after daemon and server restart. This rates specified controls, not installed packet filtering. Database-superuser use in the minimal reference and current application authorization defects remain disclosed for deployment review.

**Backup and recovery 5/5.** The procedures now define failure-safe local completion, encryption/off-device handoff, restore isolation, concrete frozen-checkpoint comparisons, matching release/schema requirements and reconciliation after restoring older request records. The manual explicitly prevents destructive exploratory restore/reset instructions and does not equate archive readability with successful recovery.

**Operations and upgrades 5/5.** Boot services, UTC backup scheduling, failed/missed-run monitoring, Docker/firewall ordering limits, data mounts, disk unlock, maintenance timer pauses, image retention and schema-dependent rollback are documented. Startup does not run migrations or silently rebuild a release. Service-state checks are distinguished from continuous application health.

**Platform suitability 5/5.** Guidance targets native Ubuntu Server and Docker Engine throughout. It covers rootful-daemon administration, root ownership, UID 10001 file access, GNU tools, AppArmor troubleshooting boundaries, systemd, Docker iptables versus native nftables, and recovery without desktop-login dependencies. References to macOS are confined to migration and image-architecture cautions.

**Clarity and navigation 5/5.** Linked contents, a phase sequence, service definitions, site inputs, ordered procedures, expected results and symptom-based troubleshooting support an administrator unfamiliar with LedgerOS. Reference configurations remain clearly identified as proposed files.

**Verification evidence 4/5.** Repository safety tests, regression checks, production build, real internal HTTPS smoke and nonempty-database restore comparison provide executable evidence. Live Ubuntu systemd/network/renewal acceptance is not simulated away and remains clearly pending.

## Checks executed

Unit/regression checks ran in the repository's development `web` container. A separate `ledgeros-package-qa` stack and `ledgeros-package-restore` database used temporary installation files, separate named volumes, a test CA and no published host ports. The restore fixture was a disposable 123.45 posted cash/revenue journal created through domain services. No live books, public/internal DNS, host firewall or host service configuration were changed.

| Check | Result and scope |
|---|---|
| Contents, local links and table structure | Passed, including the explicit PRD integration fragment |
| Installer and script safety | All 17 deployment tests passed in the complete suite: first setup, rerun preservation, invalid networks, conflicts/symlinks, unit preservation, env override prevention, permissions, real test-certificate checks including encrypted/mismatched keys and rejection of bare-domain/other-app certificates, backup dump/archive/checksum failures, firewall repeatability |
| YAML and architecture assertions | Passed: private DB network, no app/database publication, loopback default, and healthy-web dependency |
| systemd templates | Installer tests rendered/parsed four units and proved existing custom units are preserved; actual Ubuntu unit verification/startup remains pending |
| Deployment settings | Loaded the proposed module; verified exact host/origin, secure cookies, HTTPS redirect and static root; confirmed short-key rejection. The hostname smoke check verified `ledgeros.forteresources.com` host/origin and secure cookies, and Django rejected the old bare-domain Host with HTTP 400 |
| Linux preflight | Installed standard-library validator passed config/TLS fixture checks and rejected unsafe permissions, invalid binds, encrypted keys and mismatched certificate/key; CA trust still needs client acceptance |
| Firewall script | Stub execution checked original-destination/direction/CIDR arguments, one insertion across two runs, and failure when the Docker user chain is absent |
| Backup dump failure | Injected failure returned nonzero, printed no completion message and produced no completed `.dump` artifact |
| Backup archive-validation failure | Injected failure returned nonzero, printed no completion message and produced no completed `.dump` artifact |
| Backup success | Fixture run produced the expected completed dump, checksum file and completion message |
| Application healthcheck | Local HTTP fixture verified exact path, Host and scheme headers; accepted `ok` and rejected a non-ok response |
| Production build and initialization | Built Gunicorn image; verified nonroot UID and absent `/app/.env`; applied PostgreSQL migrations and collected 154 static files |
| Real HTTPS | Original packaging smoke passed; a fresh `ledgeros-hostname-qa` stack also served health, Admin login and CSS with HTTP 200 at `ledgeros.forteresources.com`, with its test certificate explicitly trusted and hostname verification enabled. Nginx rejected the old bare-domain Host |
| Real dump and restoration | Custom-format archive restored into fresh separate PostgreSQL volume with exit-on-error; all Accounting table fingerprints and account balances matched, including the nonempty posted journal fixture |
| Regression checks | Django system check and migration drift check passed; **202 tests passed** in the hostname revision's complete Docker run, including all 17 deployment safety cases; six existing Django deprecation warnings remain |

The test host uses Docker Desktop to run Linux containers; it is not a booted Ubuntu server. Safety tests stub external Docker/firewall commands where mutation is inappropriate, while OpenSSL certificate tests use actual temporary certificates. The original integration stack exercised PostgreSQL dump/restore and the recovery script against a nonempty database; this recovery evidence predates the hostname revision. A checksum adapter on the macOS QA host provided the same SHA-256 digest for that archive; native GNU checksum behavior is covered in Linux tests. The new hostname smoke used a fresh disposable database/static volume and the existing production application image with current deployment templates; it published no host ports and changed no site DNS. The test CA/private Docker hostname alias does not prove organizational/public trust or site DNS. No unit was enabled on the host and no real iptables rule was changed. Actual Ubuntu unit verification/boot, timer behavior, network denial across restarts, certificate renewal and encrypted off-host restoration remain required.

## Evidence sources

Repository review covered [production settings](../../../config/settings/production.py), [base settings](../../../config/settings/base.py), [runtime dependencies](../../../pyproject.toml), [model exports](../../../apps/accounting/models/__init__.py), [account balance selection](../../../apps/accounting/selectors/balances.py) and the active [deployment and quality specification](../../../docs/PRD.md#quality). Official Docker, Django, Nginx, certificate and PostgreSQL references are linked at their point of use in the manual.

## Acceptance result

The packaged Ubuntu workflow scores **95/100** under the same rubric, exceeding the previous 91/100. All critical ratings remain at least 4/5. No known material documentation error remains after review. This score does not certify target-server production readiness; complete the site's acceptance checklist and review unresolved application limitations in the PRD.
