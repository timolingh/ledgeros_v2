# LedgerOS Deployment Manual Rubric and Assessment

Reviewed 30 November 2026. This is the author's assessment of the [deployment manual](deployment-manual.md) for Docker Engine on Ubuntu Server, with internal HTTPS access at `forteresources.com`. The revised document scores **91/100**, matching the previous macOS edition's 91/100. This measures documentation quality at its stated draft scope, not completed server acceptance or authorization for production release.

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

The same rating scale, weights, formula, critical minimums and acceptance rules are retained. The former macOS-suitability slot is assessed as Ubuntu platform suitability at the same 10% weight and level of detail. Platform-specific terminology changes reflect the user's new target, not an easier scoring standard. The comparison baseline is the final reviewed macOS edition, not its earlier 74-point draft.

| Criterion | Previous rating | Previous points | Ubuntu rating | Ubuntu points |
|---|---:|---:|---:|---:|
| Technical accuracy | 4 | 16 | 4 | 16 |
| Reproducibility | 4 | 16 | 4 | 16 |
| HTTPS and network controls | 5 | 15 | 5 | 15 |
| Backup and recovery | 5 | 15 | 5 | 15 |
| Operations and upgrades | 5 | 10 | 5 | 10 |
| Platform suitability | 5 | 10 | 5 | 10 |
| Clarity and navigation | 5 | 5 | 5 | 5 |
| Verification evidence | 4 | 4 | 4 | 4 |
| **Total** | | **91/100** | | **91/100** |

## Revisions made

- Replaced Docker Desktop/macOS setup with Ubuntu Server 24.04 LTS, rootful Docker Engine, named sudo administration, SSH/console recovery, target-architecture images, time synchronization and monitored native storage.
- Moved the deployment to root-owned `/srv/ledgeros`, renamed the settings module/Compose file/project consistently, and documented Linux bind-mount UID permissions, GNU `stat` and `sha256sum`.
- Retained loopback-first startup and changed LAN enablement to the assigned private IPv4 rather than all interfaces.
- Added an iptables-backend `DOCKER-USER` restriction with conntrack original-destination/direction matching, upstream ACL coverage during restarts, and an explicit boundary for native nftables/direct-routing configurations. Explained why UFW host rules alone are insufficient.
- Added firewall and application systemd units, readiness-aware startup without boot-time migrations or image builds, mount/network prerequisites and reboot verification without interactive login except documented disk unlock.
- Added a root-run systemd backup service/timer with locking, UTC scheduling, missed-run catch-up, failure visibility and maintenance pause instructions. Encryption/off-host transfer remains a separately monitored stage.
- Preserved failure-safe backups, read-only recovery fingerprints, isolated restore, image retention and financial reconciliation. Added guidance for migrating existing macOS books through logical backup/restore rather than copying Docker VM files or reloading opening balances.

## Final rating rationale

**Technical accuracy 4/5.** Source and current official references support the architecture and Ubuntu-specific procedures. Settings, healthcheck, Linux preflight and backup examples were exercised with controlled fixtures. The production image, Nginx runtime, actual firewall and full restore have not been exercised on an Ubuntu server; 5 would overstate verification.

**Reproducibility 4/5.** The document supplies concrete files, ordered procedures, stop conditions and outcome checks, including systemd unit examples. Site inputs remain: actual address/CIDRs, reviewed image/version selections, DNS provider, certificate tooling and backup transfer/encryption tooling. The Docker installation follows the official signed-repository procedure rather than freezing a potentially stale apt-repository bootstrap command into the manual.

**HTTPS and network controls 5/5.** The design retains exact-name TLS, internal DNS, certificate renewal, proxy header replacement and unpublished application/database ports. It now adds private-interface publication, Docker forwarding restrictions and continuous upstream protection, with denied-network tests after daemon and server restart. This rates specified controls, not installed packet filtering. Database-superuser use in the minimal reference and current application authorization defects remain disclosed for deployment review.

**Backup and recovery 5/5.** The procedures now define failure-safe local completion, encryption/off-device handoff, restore isolation, concrete frozen-checkpoint comparisons, matching release/schema requirements and reconciliation after restoring older request records. The manual explicitly prevents destructive exploratory restore/reset instructions and does not equate archive readability with successful recovery.

**Operations and upgrades 5/5.** Boot services, UTC backup scheduling, failed/missed-run monitoring, Docker/firewall ordering limits, data mounts, disk unlock, maintenance timer pauses, image retention and schema-dependent rollback are documented. Startup does not run migrations or silently rebuild a release. Service-state checks are distinguished from continuous application health.

**Platform suitability 5/5.** Guidance targets native Ubuntu Server and Docker Engine throughout. It covers rootful-daemon administration, root ownership, UID 10001 file access, GNU tools, AppArmor troubleshooting boundaries, systemd, Docker iptables versus native nftables, and recovery without desktop-login dependencies. References to macOS are confined to migration and image-architecture cautions.

**Clarity and navigation 5/5.** Linked contents, a phase sequence, service definitions, site inputs, ordered procedures, expected results and symptom-based troubleshooting support an administrator unfamiliar with LedgerOS. Reference configurations remain clearly identified as proposed files.

**Verification evidence 4/5.** Meaningful syntax, configuration and behavior checks passed in Docker. Complete target-server acceptance remains pending and is stated clearly; a fully verified deployment would require that additional evidence.

## Checks executed

Validation ran in the repository's Docker `web` service using temporary fixtures. It did not modify application code, live accounting records, DNS, certificate configuration, firewall rules or published service ports.

| Check | Result and scope |
|---|---|
| Contents, local links and table structure | Passed, including the explicit PRD integration fragment |
| Python and shell syntax | Both Python blocks and all 16 Bash blocks parsed successfully |
| YAML and architecture assertions | Passed: private DB network, no app/database publication, loopback default, and healthy-web dependency |
| systemd examples | Four INI blocks parsed; checked script paths, firewall startup dependency, no-build startup and persistent backup timer linkage |
| Deployment settings | Loaded the proposed module; verified exact host/origin, secure cookies, HTTPS redirect and static root; confirmed short-key rejection |
| Linux preflight | Fixture run passed using real GNU `stat`; unresolved placeholders and unsafe environment-file permissions caused nonzero exits without success messages |
| Firewall script | Stub execution checked original-destination/direction/CIDR arguments, one insertion across two runs, and failure when the Docker user chain is absent |
| Backup dump failure | Injected failure returned nonzero, printed no completion message and produced no completed `.dump` artifact |
| Backup archive-validation failure | Injected failure returned nonzero, printed no completion message and produced no completed `.dump` artifact |
| Backup success | Fixture run produced the expected completed dump, checksum file and completion message |
| Application healthcheck | Local HTTP fixture verified exact path, Host and scheme headers; accepted `ok` and rejected a non-ok response |

Nine validation groups passed in the existing project container. It is a Linux container, not a booted Ubuntu Server. Backup/preflight tests used stub Docker/certificate commands and fixture files, not actual certificate validation or `pg_dump`/`pg_restore`. Firewall tests substituted only the iptables executable path with a stub; no host packet filtering changed. Unit INI checks are not `systemd-analyze verify` or boot acceptance. The recovery snapshot was syntax-checked against model/selector interfaces, not run against a database. Actual Ubuntu permissions, unit verification/startup, timer operation, Docker publication, certificate/DNS, denied-network, reboot, production image-build and full restore acceptance remain pending on the target server.

## Evidence sources

Repository review covered [production settings](../config/settings/production.py), [base settings](../config/settings/base.py), [runtime dependencies](../pyproject.toml), [model exports](../apps/accounting/models/__init__.py), [account balance selection](../apps/accounting/selectors/balances.py) and the active [deployment and quality specification](PRD.md#quality). Official Docker, Django, Nginx, certificate and PostgreSQL references are linked at their point of use in the manual.

## Acceptance result

The Ubuntu rewrite scores **91/100**, meeting the user's requirement to equal or exceed the previous 91/100 under the same weighted rubric. All critical ratings are at least 4/5. No known material documentation error remains after review. Production readiness remains conditional on the actual-server acceptance checklist and unresolved application limitations in the PRD. Reassess affected sections when platform versions, deployment choices or application behavior change.
