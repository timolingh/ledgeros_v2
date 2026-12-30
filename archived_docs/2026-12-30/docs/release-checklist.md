# Release checklist

1. Fetch tags and confirm the proposed version is unused. Update the version in `pyproject.toml` and add release notes to [CHANGELOG.md](../../../CHANGELOG.md).
2. In a development Docker project with an isolated database, run `make check`, `make migrate` and `make test`. Confirm the Ubuntu installer tests run without skips.
   Also run `python scripts/check_deployment_docs.py` inside the development web container. Exercise the [Nginx development workflow](development.md) and the changed production scenarios in the [validation matrix](../../../docs/admin/maintainer-notes.md). Record source and installed tooling versions; a Markdown check is not production acceptance. Releases containing the new candidate tool must include `deploy/ubuntu/prepare_upgrade.py` and its tests before the new upgrade instructions can be used.
3. Merge the reviewed pull request into `main` with a merge commit. Fetch the result and verify its tree matches the tested tree. Repeat checks if the contents changed.
4. Create an annotated tag such as `v0.2.0` on the verified merge commit. Push only that tag and verify the remote tag resolves to the same commit.
5. Publish the changelog entry as a GitHub Release. Fix published versions with a new release and leave existing tags in place.
6. Record the deployed commit and [production acceptance](deployment/production-acceptance.md) results separately for each installation.
