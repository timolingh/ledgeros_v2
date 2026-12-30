# Deployment documentation sprint plan

Status: implementation started after approval, 23 December 2026. The consolidated runbook, development workflow and upgrade candidate tooling are implemented; see maintainer notes for executed checks and outstanding acceptance scenarios. This document is not a deployment procedure. No production commands were executed for this review.

## Outcome

An operator can complete a supported production installation, upgrade, recovery or deliberate reinstall by following one production runbook. DNS, Caddy and certificate provisioning may be a separate infrastructure module with explicit inputs, completion evidence and handoff points. Developers have a separate, runnable Nginx workflow that does not require production DNS or Cloud credentials.

Success is an independently executed procedure, not a readability score, valid Markdown or a healthy container alone. Do not publish the earlier chat reset commands as a verified procedure without testing their complete sequence.

## Review scope and findings

Reviewed the installation manual and deployment chapters, repository/package READMEs, release checklist, historical deployment assessment, maintainer notes and development entry points. Compared the procedures with the installer, installed configuration/preflight behavior, Compose wrapper and templates, service units, recovery snapshot and deployment tests. Historical documentation and Git history provide context for the previous Nginx deployment; they are not current runnable instructions.

| Finding | Evidence | Sprint consequence |
|---|---|---|
| The installation manual is an itinerary through required procedures rather than a complete procedure. | Steps 3, 6, 9, 10, 12, 13 and 14 hand execution to configuration, infrastructure, acceptance or recovery chapters. | Put required application, host, backup, restore and acceptance commands in the production runbook. Keep supporting references optional during normal execution. |
| Shell setup is a hidden prerequisite across tasks. | `/root/ledgeros-site.sh` is manually created in the configuration reference; many procedures source it. It combines application and Cloud/DNS values. | Define required application inputs and commands in each task's entry section; show creation before first use and reconnection instructions. Isolate infrastructure-only variables. |
| Updating Git does not update the installation. | `setup.py` uses `write_new` to preserve existing scripts and unit files. The operator's source was at `v0.2.0-alpha`, while installed preflight lacked the new flags and `ops/hostname` was absent. | Inventory source, running image and installed tooling separately. Define supported transitions and file-update steps before shutdown or migration. |
| Upgrade configuration changes are delegated to operator inference. | Upgrade says to review templates and apply changes as needed; adoption is a different section. | Supply explicit release-transition instructions, including rendered settings, paired validation modules, units and local customizations. Do not imply rerunning setup upgrades files. |
| Adoption is mixed with renaming and has no clear entry from a partial upgrade. | One section covers an existing corrected name and a new name, while the production preflight expects current files. | Separate compatibility adoption from DNS-name change. Add a recovery entry for a new image already running with old installed files; do not casually restart the procedure from the beginning. |
| Rollback is not a complete operator procedure. | Code-only rollback and database recovery are described primarily in prose and refer to recreation steps elsewhere. | Provide concrete, tested rollback branches with prerequisites, matching artifacts, accounting reconciliation and explicit stopping points. |
| Required writes-paused state is not made concrete for every phase. | Procedures stop containers for checkpoints but subsequently restart them and ask operators to keep users/integrations paused. | Document how access and external writers remain controlled through verification, login checks, migration and reconciliation. Test that control rather than assuming a running app is still frozen. |
| Exact whole-database fingerprints are not universally invariant across an upgrade. | `recovery_snapshot.py` hashes Accounting model rows and balances; schema/data migrations may legitimately alter the snapshot. | Distinguish unchanged-data comparisons from migration-specific expected changes and accountant signoff. Do not label every difference corruption or treat every migration difference as acceptable. |
| Restart requirements are ambiguous. | Upgrade links to acceptance tests that restart Docker and reboot the host; recent local edits make this conditional without a detailed applicability table. | Define mandatory routine checks and change-dependent reboot/restart tests, including shared-host effects. |
| Reinstall while retaining DNS/TLS is absent. | Fresh install rejects an existing checkout path; setup preserves installed files; no complete reset path exists in the manual. | Add a deliberately destructive reinstall branch with exact resource ownership, timer/service/drop-in handling and infrastructure preservation. |
| Infrastructure separation is incomplete. | The DNS chapter uses application phase numbering, generated files and helpers, and returns to the main guide repeatedly. | Establish a small explicit interface with new and existing infrastructure paths. Preserve detailed DNS/IAM/certificate lifecycle instructions. |
| Development Nginx is not an active runnable workflow. | Root `docker-compose.yml` runs Django `runserver`; the shipped Nginx template is a production gateway requiring the HTTPS forwarded header. | Provide a dedicated development Nginx configuration and instructions, validated with local settings and isolated volumes. Do not tell users to use the production configuration unchanged over HTTP. |
| Existing tests do not reproduce the observed legacy installation. | `test_adopt_legacy_and_detect_import_drift` generates current files and removes hostname/staging files; it does not install the older preflight/configuration pair. | Add actual older-release fixtures and end-to-end upgrade tests, including installed script and unit versions. |
| Review claims are not current usability evidence. | The assessment retains historical 95/100 ratings and no-known-error statements; maintainer notes acknowledge independent Ubuntu validation is pending. | Preserve dated historical evidence, clearly supersede current applicability claims and publish scenario-based validation results. |

## Target document structure

Keep the number of operator entry points small. A table of contents and internal section links provide navigation within the production runbook; avoid mandatory excursions to other application documents.

| Document | Responsibility |
|---|---|
| `docs/deployment-manual.md` | Authoritative production runbook: task selection, supported releases, host prerequisites, installation, existing-infrastructure reuse, verification, boot, backup/restore, acceptance, operations, upgrades, rollback, reinstall and task-specific troubleshooting. |
| `docs/deployment/dns-and-certificates.md` | Infrastructure module: private/public DNS, delegation, Cloud IAM, Caddy ownership/configuration/storage, issuance, renewal, infrastructure recovery and reuse. Self-contained inputs and commands; no dependency on an application shell helper. |
| `docs/development.md` (new) | Developer setup: existing direct Django workflow plus a complete Nginx workflow, local configuration, migrations/admin, assets, tests, logs, stop/start and deliberate reset. No production Cloud DNS requirement. |
| `docs/deployment/configuration-reference.md` | Optional detailed field/path/reference material. No mandatory command or prerequisite available only here. |
| `docs/deployment/maintainer-notes.md` and assessment | Maintainer validation evidence, supported scenarios, known limitations and release checks, clearly distinct from operator instructions. |
| `README.md` and `deploy/ubuntu/README.md` | Short task routing and package implementation reference. No competing deployment recipe. |

Move necessary content from prerequisites, upgrade, operations, backup/recovery, production acceptance and troubleshooting into the production runbook. Replace former execution sections with clear pointers after checking inbound links; retain compatibility headings where needed. Do not leave two authoritative copies of the same procedure. A separate evidence form may be optional, but its required acceptance criteria remain in the runbook.

A longer complete runbook is preferable to a short guide that makes the operator assemble their own procedure. Do not introduce a documentation generator unless duplication proves impossible to maintain without it.

## Infrastructure handoff

The application runbook owns the hostname selection, Nginx backend, application readiness and end-to-end client checks. The infrastructure module owns DNS records, public/private addressing policy, Caddy, credentials, certificate storage and renewal.

Define two explicit entry paths:

1. New infrastructure: provision and validate DNS/Caddy prerequisites, then return recorded connection details. When the application's backend is ready, perform the explicit site-activation handoff and return to application acceptance. Record these dependencies rather than promising infrastructure checks that require an unstarted application.
2. Existing infrastructure: verify the selected hostname, upstream address, effective route and certificate state. Preserve working DNS, Caddy storage, credentials and unrelated sites. Site changes use the infrastructure change procedure only if actually required.

The handoff records hostname, private IP, upstream, actual imported fragment/admin endpoint, infrastructure owner, trust/renewal status and outstanding items. No secret values belong in the record. Application helpers must not require a Cloud project ID just to run Compose.

The existing baseline requires observed automatic renewal for full production acceptance. Surface that timing constraint early; do not silently waive it as an editorial simplification. Valid existing evidence can be reused when its applicability is verified; a new credential or changed challenge path needs its own verification.

## Ordered implementation work

### 1. Establish the supported scenarios and compatibility baseline

- Inventory every required command, input, file, service, role and expected result across current docs. Record where each file/function is created and which step first consumes it.
- Identify supported source-to-target releases and installed tooling formats from repository history; reproduce the observed old-installed-files/new-source case in a disposable environment.
- Define fresh, current upgrade, legacy adoption, rename, rollback, interrupted upgrade, reinstall preserving infrastructure, and development entry conditions.
- Choose concrete write-pause and resumption behavior. Distinguish reference-platform commands from site-owned network/backup actions.
- Resolve tooling gaps before promising runnable prose. Any installer, version-reporting or upgrade-support change must be explicit, tested and released; do not document nonexistent flags or imply it exists in `v0.2.0-alpha`.

Deliverable: scenario/compatibility matrix and a dependency map for the replacement runbook.

### 2. Separate infrastructure responsibilities and establish development Nginx

- Refactor the infrastructure module around its lifecycle rather than phase numbers from the application guide.
- Provide self-contained infrastructure inputs, an existing-installation verification branch and explicit activation handoff.
- Recover relevant earlier Nginx instructions/configuration from history, then adapt and test them against the current application.
- Add a separately named development Compose configuration or override with Nginx, suitable local HTTP or development TLS behavior, static assets and explicit isolated project/storage names.
- Keep the existing direct Django workflow available. Test Nginx login, assets and a protected save; account for proxy headers, cookies and CSRF without weakening production settings.

Deliverable: independently runnable infrastructure and development modules.

### 3. Rewrite the production installation and reinstall paths

- Start with a task selector and site worksheet. Include supported platform checks and existing Docker workload inspection in the same document.
- Put helper creation before use, or use explicit executable paths. Make reconnection/resume a documented action.
- Include generated-file checks, release/image identity, local initialization, systemd setup, infrastructure handoff, client/network checks, backup/restore rehearsal, monitoring and acceptance inline.
- Add a reset branch for an explicitly disposable LedgerOS database on an existing host. Inventory actual mounts/volumes and unit/drop-in ownership before mutation; handle stale candidate directories and helper files. Retire old application settings without accidentally preserving them as active settings.
- Preserve DNS, Caddy certificates and shared host workloads during an application reinstall. Explain downtime and how old backups/configuration are retained or retired.
- Handle already-existing checkout directories and interrupted setup deliberately. Distinguish recreating empty storage from changing credentials on an existing PostgreSQL volume.

Deliverable: fresh and reinstall workflows usable without conversational instructions.

### 4. Rewrite upgrades, adoption and rollback as complete tasks

- Inspect current runtime, installed tools and source before changing any of them. Preserve the old image, settings, service definitions and recovery checkpoint as one recoverable set.
- Put legacy adoption in the selected upgrade path, with a clear supported transition. Do not send an operator back to fresh initialization or casually combine adoption with a partially completed upgrade.
- Specify how each installed file is upgraded or preserved, including custom configuration, validator dependencies, rendered paths and systemd overrides.
- Define migration review, static collection, web/gateway recreation, health checks, data reconciliation and reopening writes in execution order.
- Provide a concrete restart applicability table for application-only, deployment-template, host/runtime and infrastructure changes.
- Document rollback before/after migration, failure while replacing configuration, and recovery after reconnecting. Schema-incompatible rollback must use a separately restored environment and verified matching artifacts.
- Handle expected snapshot changes using release-specific reconciliation evidence.

Deliverable: a tested upgrade and rollback chapter, including the old-preflight/missing-hostname case.

### 5. Consolidate navigation and evidence

- Update README, package README, release checklist, cross-references and historical assessment headers.
- Remove obsolete competing instructions after migration; retain historical evidence explicitly as history.
- Mark documentation and tooling applicability to a release/commit. A newer guide must not quietly rely on tooling absent from the deployed tag.
- Reassess the existing uncommitted edits to `upgrade.md` as draft material within this redesign, not a completed fix.

Deliverable: one authoritative entry point per task and no misleading current validation claims.

### 6. Run operator acceptance and repair the procedures

Run application checks in containers. Use disposable Ubuntu environments for actual systemd/startup/reboot tests. Do not use the production books or shared host as the destructive test fixture.

| Scenario | Required evidence |
|---|---|
| Fresh Ubuntu and empty application storage | Follow only the production runbook plus the explicit infrastructure module; get trusted client access, assets, boot, backup, restore and acceptance results. |
| Fresh app with working DNS/Caddy already present | Correct backend/site and client checks; preserved certificate storage, credentials and unrelated site behavior. |
| Deliberate reinstall | Only selected application resources reset; new empty database and credentials; no accidental restore or infrastructure reset. |
| Current supported upgrade | Nonempty books preserved, installed files/image/source identified, schema and balances correct, backups resumed appropriately. |
| Legacy upgrade | Real older installed validator/configuration and missing hostname file transition successfully; custom settings handled deliberately. |
| Interrupted or failed upgrade | Resume at a recorded checkpoint; exercise failed build, configuration check, migration and health check, with appropriate rollback or restore. |
| Rollback | Demonstrate code-compatible rollback and the separate schema-incompatible recovery path with matching artifacts. |
| Developer direct and Nginx workflows | Fresh checkout starts; Admin login, CSS, protected save, tests and stop/reset commands work with separate storage and no production DNS credentials. |
| Host restart and external access | Actual Ubuntu service recovery and approved/denied network evidence; container syntax tests do not substitute for this. |

Check Bash syntax, local links/anchors and command flags against the selected release, but do not confuse those checks with execution. Use separate checkout/test fixtures for destructive scenarios. Verify internal and external DNS/certificate provider instructions against current primary documentation during implementation; this review did not revalidate provider consoles or prices.

Have an administrator other than the author follow the supported paths without chat assistance. Record every point requiring an explanation; fix the document and repeat the affected steps. Record real renewal and off-host backup evidence separately from local simulations.

## Definition of done

- The operator selects a task once and stays in the production runbook except for explicit DNS/Caddy infrastructure work.
- No helper, variable, installed script option or file is used before its creation or verified prerequisite.
- Every action identifies location, required state, expected output, normal nonzero results, failure response and resume point.
- Fresh deployment, existing-infrastructure reuse, upgrade, rollback and reinstall are distinct executable paths with tested ownership boundaries.
- The observed legacy installation case is covered by a real older-release fixture, not only current files with one marker removed.
- Nginx development instructions and their configuration are runnable and discoverable from the README.
- Required backup, restore, accounting and access checks remain in scope; shortening the guide does not remove them.
- Actual validation evidence names the source/tooling versions and distinguishes passed, failed and unexecuted scenarios. Historical scores do not certify the replacement guide.

## Scope limits

This sprint changes documentation and any explicitly identified deployment/development tooling required to make the documented paths work. It does not change ledger accounting behavior, move existing release tags, perform a production reset, or silently relax production acceptance policy. No server work is implied by this planning document.
