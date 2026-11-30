# Altair

Django application for Software Engineering F2026.

## Local development

Use Python 3.14, install `requirements.txt`, and copy `.env.example` to `.env`.
Set a random `SECRET_KEY` and Google OAuth credentials. With `DEBUG=true` and
no `DATABASE_URL`, local development uses SQLite. Developer login is disabled
by default; opting in requires `DEV_LOGIN_ENABLED=true` and debug mode, and is
never allowed on Render.

```sh
python -m pip install -r requirements.txt
python Altair/manage.py migrate
python Altair/manage.py runserver
```

## Render staging (prepared only; do not deploy yet)

Use the existing Render PostgreSQL database and its already configured
`DATABASE_URL`. Do not create another database or copy the local SQLite database.
Set the web service root directory to the repository root (leave Render's Root
Directory blank). Use Python 3.14 (`PYTHON_VERSION=3.14.7`).

Set these environment variables on the web service:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Keep the existing PostgreSQL connection URL; SSL is required with debug off. |
| `SECRET_KEY` | A new random secret of at least 50 characters; never commit it. |
| `DEBUG` | `false` |
| `DEV_LOGIN_ENABLED` | `false` |
| `GOOGLE_CLIENT_ID` | Staging Google OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | Staging Google OAuth client secret |
| `ALLOWED_HOSTS` | Comma-separated custom hostnames, if any (no schemes or wildcards). |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS custom origins, if any. |

Render supplies `RENDER=true`, `PORT`, and `RENDER_EXTERNAL_HOSTNAME`. The Render
hostname is automatically trusted for host and CSRF checks. Debug mode is rejected
on Render. HTTPS redirects, secure session/CSRF cookies, and one-year HSTS are
enabled when debug is off. Subdomain HSTS and preload are intentionally off.
Generate the secret locally with `python -c 'import secrets; print(secrets.token_urlsafe(64))'`.
Configure the Google OAuth authorized redirect URI as
`https://<staging-host>/accounts/google/login/callback/`; sign-in remains restricted
to verified `@bc.edu` accounts by the existing adapters.

Deployment commands, to configure when ready:

| Render setting | Command |
| --- | --- |
| Build Command | `bash build.sh` |
| Pre-Deploy Command | `python Altair/manage.py migrate --noinput && python Altair/manage.py load_interest_tags` |
| Start Command | `gunicorn --chdir Altair Altair.wsgi:application --bind 0.0.0.0:$PORT --access-logfile - --error-logfile -` |

Pre-deploy commands require a supported paid service. For a Free service, use
`bash build.sh && python Altair/manage.py migrate --noinput && python Altair/manage.py load_interest_tags` as the Build Command
and leave Pre-Deploy blank. Migrations never run in the Gunicorn start command.
See [Render's deployment lifecycle](https://render.com/docs/deploys) and
[Django deployment guide](https://render.com/docs/deploy-django).
Keep automatic deploys disabled until deployment is authorized.

### Fresh database, no demo data

The first authorized deployment applies migrations to the existing **empty**
PostgreSQL database. The pre-deploy command loads only the interest-tag reference catalog, matching by
name so existing IDs and profile selections are preserved. No demo seed commands,
user-data imports, automatic superusers, flushes, or database resets run. Django creates
its normal content-type and permission metadata, but no application accounts or
content. Existing data, if any, is not deleted: verify that the staging database
is empty before the first deployment. Do not run `seed_demo` or `loaddata` in staging.
No remote database operations are needed during preparation.

### Verification before deployment

With staging environment variables available, run:

```sh
python Altair/manage.py check --deploy
python Altair/manage.py collectstatic --noinput
```

For local tests, use a separate local database and local `.env` with `DEBUG=true`;
never point the test runner at staging credentials:

```sh
python Altair/manage.py test Altair.tests users landing
```

WhiteNoise serves collected, compressed, fingerprinted **static assets** through
Gunicorn. Uploaded media is separate: the current local filesystem upload backend
is ephemeral on Render and Django only serves media in debug mode. Persistent
uploads and production media delivery need object storage or a separately served
persistent disk before staging upload flows can work reliably.

### Missing interest tags on an existing staging deployment

After deploying the catalog loader, run `python Altair/manage.py load_interest_tags`
from the repository root in the Render Shell (or `python manage.py load_interest_tags`
if the shell opens in the inner `Altair` directory). This command is safe to repeat
and adds only missing catalog tags, without creating demo accounts or content.
