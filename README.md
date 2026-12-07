# Altair

[Open Altair](https://altair-staging-ss0b.onrender.com/)

Altair is a campus platform for Boston College students, built for the Fall 2026 Software Engineering course and deployed on Render. Sign in with a verified `@bc.edu` Google account and complete your student profile to discover events, join clubs, connect with classmates, and trade on the campus marketplace.

## What students can do

| Area | Features |
| --- | --- |
| Home | Browse personalized event, club, and marketplace recommendations and view the campus event calendar. |
| Profiles and connections | Add majors, class year, interests, a profile photo, and a banner. Find classmates, send connection requests, and manage connections. |
| Clubs | Discover and create clubs, manage membership requests, post announcements, share events, and chat with members. |
| Events | Browse upcoming events, see who’s going, RSVP or join a waitlist, and sign up to bring requested items. Hosts can add a photo and choose who can attend. |
| Marketplace | List items for sale or for free, message sellers about a listing, reserve items, and confirm a sale. |
| Messaging | Send direct messages to connections, follow up on marketplace inquiries, and participate in club group chats. |

## Run locally

From the repository root, create a Python 3.14 virtual environment and install the dependencies.

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Set a random `SECRET_KEY` in `.env` and supply `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` for Google sign-in. Register `http://127.0.0.1:8000/accounts/google/login/callback/` on the local OAuth client. Keep `DEBUG=true` and leave `DATABASE_URL` unset to use SQLite.

```sh
cd Altair
python manage.py migrate
python manage.py load_interest_tags
python manage.py runserver
```

Open [Altair locally](http://127.0.0.1:8000/). For local testing with demo accounts, set `DEV_LOGIN_ENABLED=true` and run `python manage.py seed_demo` against your local database. The landing page then offers a demo student login.

To run the full test suite from the directory containing `manage.py`, use:

```sh
python manage.py test
```

## Production deployment

The live application runs Django under Gunicorn on Render with PostgreSQL. WhiteNoise serves the collected static assets. User uploads use Cloudinary when its three credentials are configured.

| Release step | Command from the repository root |
| --- | --- |
| Build and collect static files | `bash build.sh` |
| Apply database migrations and load the interest catalog | `python Altair/manage.py migrate --noinput && python Altair/manage.py load_interest_tags` |
| Start the web service | `gunicorn --chdir Altair Altair.wsgi:application --bind 0.0.0.0:$PORT --access-logfile - --error-logfile -` |

The interest catalog loader can run on every release. It adds missing tags and preserves existing student selections. On a service without a separate pre-deploy step, append the migration and catalog commands to the build command with `&&`.

| Production setting | Configuration |
| --- | --- |
| Django | Set `DEBUG=false`, `DEV_LOGIN_ENABLED=false`, and a random `SECRET_KEY` of at least 50 characters. |
| Database | Set `DATABASE_URL` to the PostgreSQL connection URL. |
| Google sign-in | Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Register `https://altair-staging-ss0b.onrender.com/accounts/google/login/callback/` as the authorized redirect URI. |
| Hostnames | Django reads `RENDER_EXTERNAL_HOSTNAME` automatically. For custom domains, add the hostname to `ALLOWED_HOSTS` and its HTTPS origin to `CSRF_TRUSTED_ORIGINS`. |
| Uploaded images | Set `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET` together for persistent media. Cloudinary delivery URLs are public to anyone who has the URL. |
