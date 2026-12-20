# CivicFix

CivicFix is a mobile-first civic issue reporting and tracking app for Pune. Citizens can report potholes, water leaks, electrical faults, sanitation issues, and other civic problems; municipal staff verify, assign resources, complete, and track work.

## Features

- Four-step citizen report flow with photo compression, optional 4 MB video, category selection, live map location, and details
- Priority classification and estimated completion times
- Public ticket tracking, timeline, 30-second refresh, and before/after photos
- Staff login and department-scoped dashboards, maps, incident workflows, and resources
- Supabase Storage uploads and Supabase Postgres support
- Local SQLite fallback for development only

## Local setup

Requirements: Python 3.11.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
flask --app app init-db
flask --app app seed-demo
flask --app app run --debug
```

On PowerShell, load `.env` values before running commands, or set them in your environment.

## Environment variables

- `DATABASE_URL`: Supabase pooled Postgres connection string. Without it, local SQLite is used. If the password contains reserved URL characters (such as `@`, `:`, `/`, or `#`), percent-encode them before inserting the password into the URI.
- `SECRET_KEY`: long random value used to sign Flask sessions.
- `SUPABASE_URL`: Supabase project URL.
- `SUPABASE_SERVICE_KEY`: Supabase service-role key used for server-side uploads.

## Supabase setup

1. Create a Supabase project.
2. Create a public Storage bucket named `reports`.
3. Use the project's pooled connection string for `DATABASE_URL` (standard `postgresql://` and `postgres://` URLs are supported).
4. Use the project URL and service-role key for upload environment variables.
5. Run `flask --app app init-db` once, then `flask --app app seed-demo` locally.
6. Run `flask --app app check-db` with the same `DATABASE_URL` to check connectivity and confirm the tables exist. This command does not print the database credentials.

Do not run migrations or create tables at request time.

## Demo accounts

- `admin` / `admin123` - super admin
- `electricity` / `elec123`
- `water` / `water123`
- `roads` / `roads123`
- `sanitation` / `sanit123`

## Tests

```bash
pytest -q
```

## Vercel deployment

1. Set `DATABASE_URL`, `SECRET_KEY`, `SUPABASE_URL`, and `SUPABASE_SERVICE_KEY` in Vercel.
2. Initialize and seed the Supabase database locally against the cloud `DATABASE_URL`.
3. Deploy the repository with `vercel deploy`.
4. The included `vercel.json` routes server and static requests to the Flask app.

## Known limits

- Videos are limited to 4 MB because of serverless request limits.
- AI category detection is intentionally stubbed and will always return no suggestion until an external vision API is integrated.
