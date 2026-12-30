# LedgerOS changelog

## Unreleased

- Consolidate production installation, upgrades, rollback, reinstall, backups and acceptance into one runbook, with a separate DNS/Caddy infrastructure module.
- Add target-release upgrade candidate preparation that preserves credentials and leaves live configuration untouched for review, including legacy installations without a hostname file. This tool is not available in earlier tags.
- Add an isolated local Nginx development workflow and HTTP smoke test while retaining the original direct Django workflow.
- Add documentation link/shell checks and tests using the older installed validator pair. No accounting model changes or database migrations.

## v0.2.0 — 2026-12-15

This first tagged release packages the Ubuntu deployment tools and operator guides. It introduces no accounting model changes or database migrations.

- Configure a private hostname during installation and check the generated configuration before starting services.
- Serve private HTTPS through host Caddy with Google Cloud DNS validation and a containerized Nginx gateway.
- Follow the [installation guide](docs/admin/deployment-manual.md) for setup, backup, recovery, upgrades and rollback.

Existing installations retain their generated files on rerun. Review the [upgrade procedure](archived_docs/2026-12-30/docs/deployment/upgrade.md) before adopting the new templates.

Independent Ubuntu installation, live certificate issuance and renewal, off-host recovery and accounting reconciliation remain pending.
