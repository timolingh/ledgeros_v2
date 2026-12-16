# LedgerOS changelog

## v0.2.0 — 2026-12-15

This first tagged release packages the Ubuntu deployment tools and operator guides. It introduces no accounting model changes or database migrations.

- Configure a private hostname during installation and check the generated configuration before starting services.
- Serve private HTTPS through host Caddy with Google Cloud DNS validation and a containerized Nginx gateway.
- Follow the [installation guide](docs/deployment-manual.md) for setup, backup, recovery, upgrades and rollback.

Existing installations retain their generated files on rerun. Review the [upgrade procedure](docs/deployment/upgrade.md) before adopting the new templates.

Independent Ubuntu installation, live certificate issuance and renewal, off-host recovery and accounting reconciliation remain pending.
