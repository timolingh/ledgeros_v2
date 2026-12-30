# Documentation archive

Historical material retained for reference; it does not specify current product behavior. Original hashes before link repair are in [manifest.json](manifest.json). Application code, migrations, tests, configuration, data, and build/deployment tooling were retained.

## Earlier specifications and implementation records

The [30 December 2026 reorganization archive](2026-12-30/README.md) contains reviews, planning, development/release references, and superseded deployment chapter pages, with a move manifest. Active documentation is organized into the [Administrator document set](../docs/admin/README.md), [General-user document set](../docs/user/README.md), and [PRD](../docs/PRD.md).

- [README_EPIC_01_IMPLEMENTATION.md](README_EPIC_01_IMPLEMENTATION.md)
- [README_EPIC_02_IMPLEMENTATION.md](README_EPIC_02_IMPLEMENTATION.md)
- [README_EPIC_03_IMPLEMENTATION.md](README_EPIC_03_IMPLEMENTATION.md)
- [README_EPIC_04_IMPLEMENTATION.md](README_EPIC_04_IMPLEMENTATION.md)
- [README_EPIC_05_IMPLEMENTATION.md](README_EPIC_05_IMPLEMENTATION.md)
- [accounting-core-invariants.md](accounting-core-invariants.md)
- [api-auth-idempotency.md](api-auth-idempotency.md)
- [api-client-config-schema.md](api-client-config-schema.md)
- [epic-01-accounting-core.md](epic-01-accounting-core.md)
- [epic-02-ar-ap.md](epic-02-ar-ap.md)
- [epic-03-banking-reconciliation.md](epic-03-banking-reconciliation.md)
- [epic-04-reporting-tax-periods.md](epic-04-reporting-tax-periods.md)
- [epic-05-api-contract.md](epic-05-api-contract.md)
- [epic-05-api-integration.md](epic-05-api-integration.md)
- [epic-05-open-decisions.md](epic-05-open-decisions.md)
- [epic-06-ui-permissions-deploy.md](epic-06-ui-permissions-deploy.md)
- [epic-implementation-guardrails.md](epic-implementation-guardrails.md)
- [ledgeros_accounting_module_prd.md](ledgeros_accounting_module_prd.md)
- [reporting-invariants.md](reporting-invariants.md)

## Documentation present before this review

- [README.md](pre-production/README.md)
- [docs/ai-agent-guidance.md](pre-production/docs/ai-agent-guidance.md)
- [docs/epic-09.md](pre-production/docs/epic-09.md)
- [docs/feature-roadmap.md](pre-production/docs/feature-roadmap.md)
- [docs/technical-spec.md](pre-production/docs/technical-spec.md)
- [docs/user-manual.md](pre-production/docs/user-manual.md)

## Scripts and supporting artifacts

The repository contains one standalone shell script: [scripts/check.sh](../scripts/check.sh). It is the active automated validation entry point and remains in place. No standalone demo/test shell scripts or supporting binary artifacts were found. Historical embedded shell/Python examples remain with their source documents; repository-root command paths still apply.

Active engineering instructions remain in [CLAUDE.md](../CLAUDE.md) and [AI agent guidance](../docs/ai-agent-guidance.md). Their historical reference paths have been repaired.

## Production documentation review

[Requirements comparison and dispositions](reviews/2026-11-25/gap-review.md), with isolated reproduction artifacts and the original requirement-ID inventory. Seven documentation dispositions are applied in the [active PRD](../docs/PRD.md); 17 code findings are linked to high-priority public issues and 9 other dispositions remain pending. The initial comparison is preserved beside the republished gap review.
