# Development and local testing

Run these commands from the repository root on your development computer. Use the direct Django workflow below for normal local development. Nginx is optional, for proxy and static-file integration testing; it runs in Docker and does not need to be installed on your computer. Both use disposable local data; neither is a production installation. Application and test commands run inside Docker. For production use the [production runbook](../../../docs/admin/deployment-manual.md).

## Develop directly through Django (default)

This is the default local development workflow. It requires Docker with Compose v2 and Make, but no Nginx installation. The `docker-compose.yml` and Make targets start Django and PostgreSQL in containers. They use `.env`, publish the application port (default 8000) and database port 5432, and use different volumes from the Nginx development project. Keep this workflow on a trusted development machine; its default port mappings are not loopback-only.

Create `.env` only if it does not already exist:

```bash
test -e .env || cp .env.example .env
```

Review local values in `.env`; do not use production secrets. Then:

```bash
make build
make up
docker compose -f docker-compose.yml run --rm web python manage.py createsuperuser
```

Open <http://localhost:8000/admin/> (or the `WEB_PORT` selected in `.env`). Django serves development static assets directly. Run `make check`, `make test`, `make shell` or `make migrate` as needed. `make down` preserves data; **`make reset` deletes this development stack's volumes**. Never use these Make targets for the installed server.

## Test through Nginx (optional)

This standalone Compose file starts PostgreSQL, Django's development server and Nginx. Only Nginx publishes a port, on `127.0.0.1:8080`. It uses a separate project, database and static-file volume, and fixed local-only credentials. It requires neither `.env`, systemd, public DNS, certificates nor Caddy. Production settings and the production Nginx template are not changed.

Prerequisites: Docker with Compose v2, an available loopback port 8080, and a checkout of this revision. Define this convenience function in each terminal:

```bash
dev() { docker compose -f docker-compose.nginx-dev.yml "$@"; }
```

For a different port, set `export LEDGEROS_DEV_PORT=8081` before every Compose invocation in that terminal; substitute that port in browser/curl URLs. Run each command separately and stop on failure:

```bash
dev build web
dev up -d --wait db
dev run --rm web python manage.py migrate
dev run --rm web python manage.py collectstatic --noinput
dev run --rm web python manage.py createsuperuser
dev up -d --wait web gateway
dev ps
```

Create the admin once per fresh database. Expect healthy db/web and a running gateway. Open <http://localhost:8080/admin/>, log in, and verify styled pages and a protected save, such as changing your disposable admin password. This is HTTP on your development computer; no production credentials or accounting books belong here.

```bash
curl --fail --show-error http://localhost:8080/api/v1/health/
curl --fail --head http://localhost:8080/admin/login/
curl --fail --head http://localhost:8080/static/admin/css/base.css
dev exec gateway nginx -t
dev run --rm web python manage.py check
dev run --rm web python manage.py makemigrations --check --dry-run
dev run --rm web pytest
```

Expect health `{"status":"ok"}`, HTTP 200, successful Nginx/Django checks and passing tests. Source changes reload through Django. After changing static files, rerun collectstatic. After replacing the web container, recreate gateway so Nginx resolves its current address:

```bash
dev up -d --force-recreate --wait web
dev up -d --force-recreate gateway
```

For a repeatable HTTP smoke test on this disposable development database, run `dev exec web python scripts/smoke_nginx_development.py`. It creates and deletes a temporary admin and checks health, CSS, CSRF-protected login and password change through the gateway. It refuses production settings; never run it against real books.

Inspect, stop and resume:

```bash
dev logs --tail 100 gateway web db
dev down
dev up -d --wait
```

`down` preserves data. To deliberately erase only this development stack's database and collected assets, run `dev down --volumes`, then repeat migrations, collectstatic and admin creation. Do not substitute the production Compose wrapper into this reset command.

## Keep environments distinct

| Workflow | Compose entry | Storage/project |
|---|---|---|
| Nginx development | `docker-compose.nginx-dev.yml` | `ledgeros-dev-nginx` by default |
| Direct development | `docker-compose.yml` | Checkout-directory project by default |
| Installed production | `/srv/ledgeros/ops/compose.sh` | `ledgeros-server` |

An explicit `--project-name` overrides Compose's default project. Do not select a production project or attach production volumes during development. A local smoke test proves the developer workflow, not production TLS, backup, network or Ubuntu boot acceptance.
