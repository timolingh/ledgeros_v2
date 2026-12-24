# LedgerOS

The [product requirements document](docs/PRD.md) describes current functionality, limitations, and desired behavior. It is the active product specification.

The [user manual](docs/user-manual.md) explains bookkeeping workflows, accounting controls, and period-end work. Its [rubric review](docs/user-manual-review.md) records the drafting assessment and verification limits.

Choose your workflow:

- [Development and testing](docs/development.md): start locally through Nginx or use the existing direct Django workflow.
- [Production runbook](docs/deployment-manual.md): installation, upgrade, rollback, deliberate reinstall, backups and acceptance in one document.
- [DNS, Caddy and certificates](docs/deployment/dns-and-certificates.md): provision or reuse the separate infrastructure layer.

The [Ubuntu deployment package](deploy/ubuntu/README.md) supplies the installer and templates. Setup preserves installed files; switching source revisions does not upgrade them. The new upgrade preparation tool requires a release containing it and is not available in `v0.2.0-alpha`. See [validation evidence and remaining work](docs/deployment/maintainer-notes.md).

[Archived documentation](archived_docs/INDEX.md) · [Agent instructions](CLAUDE.md)

[Gap review and disposition status](archived_docs/reviews/2026-11-25/gap-review.md)
