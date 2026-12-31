# Deploying Negade to Render

## Why the admin page and category navigation disappeared on Render

1. **Categories and the admin account live in your local SQLite file** (`db.sqlite3` in this folder).
   The navigation bar gets its category links from `store_category` (`store/context_processors.py`),
   and `/admin/` requires a superuser account plus a completed MFA challenge
   (`accounts/admin_site.py`, `accounts/middleware.py`). On Render, if the database is
   new/empty (typical when attaching a Render PostgreSQL database, or when SQLite's
   ephemeral filesystem is reset), there are **no categories** (so only *Home, All Products,
   Featured* appear) and **no superuser** to sign in with.
2. **SQLite on Render is ephemeral** on free web services. Your committed SQLite snapshot can
   disappear or be overwritten on restart/deploy, losing new users, orders, and sessions.
   Use the Render PostgreSQL database and set `DATABASE_URL`.
3. **Email MFA codes went to the console** by default: `EMAIL_BACKEND` was
   `django.core.mail.backends.console.EmailBackend`, so one-time codes were only printed to
   logs and never delivered. Configure SMTP (or use authenticator MFA for the admin).

## Quick setup on Render

The included `render.yaml` defines a web service + PostgreSQL database, with
`buildCommand: ./build.sh` and `startCommand: ./start.sh`.

If configuring manually in the Render dashboard:

| Setting | Value |
| --- | --- |
| Root Directory | `negadewbsite` |
| Build Command | `./build.sh` |
| Start Command | `./start.sh` |
| Health Check Path | `/health` |
| Python Version | 3.12+ (3.14 works) |

Required environment variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Render Postgres connection string (auto-set by Blueprint). Without it, local SQLite is used. |
| `DJANGO_SECRET_KEY` | Long random secret (generate with `python -c "import secrets; print(secrets.token_urlsafe(50))"`). |
| `DEBUG` | `false` on Render. Enables secure cookies, SSL redirect, HSTS. |
| `ALLOWED_HOSTS` | Your Render hostname, e.g. `.onrender.com,yourdomain.com`. |
| `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Creates the initial superuser on first start. |
| `ADMIN_MFA_METHOD` | `authenticator` (recommended) or `email`. |
| `ADMIN_MFA_TOTP_SECRET` | Fixed Base32 TOTP secret for the admin (optional; if omitted, one is generated and printed once to the start logs). |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_BACKEND`, `DEFAULT_FROM_EMAIL` | Needed for email MFA, shop approvals, and order emails. For Gmail use an **App Password**, not your account password. |
| `ADMIN_ALERT_EMAILS` | Optional comma-separated extra admin alert addresses. |
| `INITIAL_BLOCKED_IPS` | Optional comma-separated IPs to blacklist permanently. |

On every start, `python manage.py bootstrap` runs:
- `migrate` (creates all tables on the Render Postgres database)
- `seed_products` (creates the 6 categories and 18 products so the nav bar and catalogue work)
- creates the superuser + MFA profile only if none exists (never resets an existing admin)
- applies `INITIAL_BLOCKED_IPS`

Then sign in at `https://<your-app>.onrender.com/admin/login/` (or `/accounts/login/`,
`/login/`) with the admin credentials, complete MFA (Google Authenticator scan from the
provisioning URI printed at first start, or the emailed code), and open `/admin/`.

## Administrator pages

- `/admin/login/` — dedicated administrator sign-in page (custom UI, CAPTCHA + MFA).
- `/admin/` — custom administrator interface with its own dashboard UI: overview stats,
  shop approvals, payment verification, orders, products, categories, users, notifications,
  and the security/IP blacklist.
- `/django-admin/` — Django's original full admin interface (all model CRUD, stock
  Django templates and styling), reached through the custom MFA-protected login.
- `/control-panel/` — legacy administrator dashboard, kept for direct links.

> **If you already have a superuser on Render** with a different password, `bootstrap` will
> not overwrite it. Reset it with `python manage.py changepassword <username>` in the Render
> Shell, or set a new MFA method in the admin's `MfaProfile`.

## Sessions

Hardened in `negadewbsite/settings.py`:

- DB-backed sessions (`SESSION_ENGINE`) with JSON serialization and sliding expiry
  (`SESSION_SAVE_EVERY_REQUEST`).
- `SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE=Lax`, and `SESSION_COOKIE_SECURE`
  / `CSRF_COOKIE_SECURE` / `SECURE_SSL_REDIRECT` / HSTS when `DEBUG=false`.
- `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')` so Render's TLS proxy works.
- Tunable via `SESSION_COOKIE_AGE` (default 12 hours), `SESSION_EXPIRE_AT_BROWSER_CLOSE`,
  and `SESSION_ENGINE`.
- MFA enforcement still requires `mfa_verified` in the session before any protected page.

## Log files

Rotating files are written under `logs/` (configurable with `LOG_DIR`), plus stdout for
Render's log viewer:

- `logs/negade.log` — general application / Django logs
- `logs/security.log` — structured security events (`ip=`, `user=`, `event=`)
- `logs/errors.log` — ERROR and above

Rotation: `LOG_MAX_BYTES` (default 5 MB), `LOG_BACKUP_COUNT` (default 5).
`logs/` is gitignored. Note that on Render free web services files on disk reset on restart;
stdout is captured by Render's log stream.

## CAPTCHA

- Self-contained SVG CAPTCHA on **login** and **registration** (`/captcha/`), no external
  service or Pillow required.
- Answer is stored only as a signed, timestamped value in the session; single-use and expires
  after `CAPTCHA_TTL_SECONDS` (default 300s).
- Refresh button generates a new challenge.
- Disable for testing with `CAPTCHA_ENABLED=false` (not recommended in production).
- Configure `CAPTCHA_LENGTH` (default 5) if desired.

## IP blacklist & brute-force protection

- `SecurityBlocklistMiddleware` rejects blacklisted IPs with HTTP 403 and `Retry-After`
  (health endpoints stay accessible for Render health checks).
- Failed logins, bad CAPTCHAs, and bad MFA codes are recorded in `SecurityEvent` and
  `logs/security.log`. After `AUTH_FAILURE_LIMIT` (default 5) failures in
  `AUTH_FAILURE_WINDOW_MINUTES` (default 15), the IP is automatically added to `BlockedIP`
  for `AUTH_BAN_MINUTES` (default 30).
- Manage blacklist entries in `/django-admin/accounts/blockedip/` or in the **Security & IP
  blacklist** section of `/admin/` (block/unblock buttons). Permanent entries can also be seeded with
  `INITIAL_BLOCKED_IPS`.
- `TRUST_X_FORWARDED_FOR` defaults to `true` so Render's real client IP (from
  `X-Forwarded-For`) is used instead of Render's proxy IP. Set it to `false` only if the
  app is exposed directly without a trusted reverse proxy.
- Old security events / expired blocks are pruned daily-ish using
  `SECURITY_LOG_RETENTION_DAYS` (default 30).

## Local development

```bash
python manage.py migrate
python manage.py seed_products
python manage.py runserver
python manage.py test          # 30 tests covering auth, MFA, CAPTCHA, blacklist, sessions, custom admin UI
```
