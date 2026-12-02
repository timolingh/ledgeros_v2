# LedgerOS

The [product requirements document](docs/PRD.md) describes current functionality, limitations, and desired behavior. It is the active product specification.

The [user manual](docs/user-manual.md) explains bookkeeping workflows, accounting controls, and period-end work. Its [rubric review](docs/user-manual-review.md) records the drafting assessment and verification limits.

The [Ubuntu deployment package](deploy/ubuntu/README.md) installs Docker configuration, scripts and service templates under `/srv/ledgeros`, generates secrets and preserves existing configuration. Follow the [deployment manual](docs/deployment-manual.md) for internal HTTPS at `ledgeros.forteresources.com` through shared Caddy, automatic TLS via Google Cloud DNS, systemd, network controls, backups and recovery. Its [rubric assessment](docs/deployment-manual-review.md) records the review and verification limits.

[Archived documentation](archived_docs/INDEX.md) · [Agent instructions](CLAUDE.md)

[Gap review and disposition status](archived_docs/reviews/2026-11-25/gap-review.md)
