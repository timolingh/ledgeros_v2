# Legacy validator fixture

These two files are verbatim from repository commit `c26daec`, before hostname-aware validation. They reproduce the old installed validator/configuration pair that lacks `--running`, `--imported-site` and canonical hostname support. They are test data, not installable release tooling.

The candidate-upgrade test uses them alongside an installed configuration with hostname/staging files absent and a local Nginx customization. It verifies that preparation leaves live files and secrets untouched, renders current target paths, and produces a candidate accepted by current configuration preflight. This is not an end-to-end Ubuntu deployment test.
