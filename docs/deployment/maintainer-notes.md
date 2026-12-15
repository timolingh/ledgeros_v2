# Maintainer notes — Issue #53

[Return to the installation guide](../deployment-manual.md).

## Scope and source

This is a documentation-only proposal for `prod_readiness` (December 14, 2026). It replaces the previous monolithic `docs/deployment-manual.md` with a primary 14-step installation guide and task-oriented reference chapters. It preserves the architecture and protection/recovery requirements of the shipped manual. Use the files at their relative paths under `docs/` so that links work. No repository, production server, cloud project, DNS record or IAM policy was modified by preparing this revision.

- [Issue #53](https://github.com/timolingh/ledgeros_v2/issues/53): runbook clarity, reproducibility and independent validation (open).
- [Issue #52](https://github.com/timolingh/ledgeros_v2/issues/52): closed; shipped hostname configuration, generation, explicit change/adoption and preflight improvements are incorporated. Removed the earlier workaround and do not invent flags for private IP or DNS credentials.
- [Issue #49](https://github.com/timolingh/ledgeros_v2/issues/49): closed; delegated DNS architecture retained.
- [Source deployment manual](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/docs/deployment-manual.md), inspected blob `f7dc335a05d8e26a30f266486d5057376eb2d78e`; also consulted the prior Issue #53 full draft and operator feedback.
- [Installer](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/setup.py), [preflight](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/templates/preflight.py), [staging template](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/templates/staging.caddy), [boot unit](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/templates/systemd/ledgeros.service), [backup timer](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/templates/systemd/ledgeros-backup.timer), [deployment tests](https://github.com/timolingh/ledgeros_v2/blob/prod_readiness/deploy/ubuntu/tests/test_deployment.py).

The main guide keeps the existing repository README anchor names `install-boot-services` and `change-or-adopt-a-hostname` to preserve those inbound links. Review any other inbound links in repository docs and update to new reference paths when merging.

External technical references reviewed include [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/), [Caddy custom build integration](https://caddyserver.com/docs/build), [Cloud DNS pricing](https://cloud.google.com/dns/pricing), [Cloud billing](https://docs.cloud.google.com/billing/docs/how-to/modify-project), and [Google key policy](https://docs.cloud.google.com/iam/docs/best-practices-for-managing-service-account-keys). Console labels and pricing may change; owner approval and current provider documentation govern. Not every external link was re-opened.

## Editorial decisions

- Recommended fresh deployment uses the shipped setup and preflight, not a copy/pasted hostname substitution script. Existing adoption/change is separate. The shell helper contains only non-secret site values and short command wrappers; it reads the installed hostname.
- Keep the main path concise, with linked, self-contained cloud, Caddy, security and recovery procedures. One-time external approval steps cannot be automated by the application. Do not pretend Caddy, IP, DNS/IAM or network changes are managed by the installer.
- Preserve staging issuance and actual automatic renewal as separate checks. Observing the first production renewal instead of maintaining a second staging service is an explicitly proposed owner-approved alternative, not a default relaxation.
- Use a single progress record; no unobserved checks shown as passed. Reference examples use reserved domains and illustrative addresses, not private installation values.
- Keep all navigation in Markdown; no raw HTML anchors or generated interactive widgets. A consolidated Markdown edition is available for readers who want one file.

## Validation and limitations

Static checks passed for 133 Bash blocks, one embedded Python snippet and 109 internal links. The deployment test suite passed all 27 tests during review. A network-isolated Docker check used a generated alternate hostname, a shared Caddyfile with an unrelated site and a Caddy binary with Google Cloud DNS support. It verified that candidate preparation left live imports intact, both candidate and promoted routes passed preflight, the unrelated site was preserved and the staging check rejected a production CA URL. The test ran Caddy as the service user with fixture environment values in place of systemd. Ubuntu boot, live DNS, certificate issuance, renewal and independent operator acceptance remain pending.

Before closing #53:

1. Review links and source/installed template compatibility against the exact approved release; update inbound links from elsewhere in the repository. Run the repository's development-checkout deployment tests: `docker compose run --rm --no-deps web pytest deploy/ubuntu/tests`. Record actual output; never run development commands against the production volumes.
2. Independently execute a fresh Ubuntu installation and an existing Docker host scenario using a different hostname and IP. Safely exercise older Docker, wrong project ID, IAM/policy rejection, incorrect Caddy executable, stale import, hostname drift and Nginx 444. Use sandboxed failure scenarios or explicitly document limitations.
3. Test resume after interruption, Docker restart and Ubuntu reboot. Have an administrator other than the author follow only the guide and record confusing instructions, actual elapsed work and missing diagnostics.
4. Demonstrate real trust/renewal, approved and denied networks, encrypted off-host recovery and accounting reconciliation on the target installation; preserve pending items. Never claim production acceptance based on syntax tests or a staged certificate.
5. Generate the consolidated printable edition from the Markdown sources and inspect page breaks and code copyability. This deliverable does not include a PDF; PDF-specific visual inspection remains pending.

## Publication checklist

Markdown is the copyable source. If exporting PDF using an approved renderer, select monospaced code fonts, preserve whitespace, use legal shell continuations rather than inserting new line breaks, prevent orphan headings and split configuration blocks where possible, and add revision/date and page numbers. Review each long command and verify links/heading references. Avoid HTML anchors in the Markdown distributed for preview. Document any renderer limitation rather than implying visual QA was performed.
