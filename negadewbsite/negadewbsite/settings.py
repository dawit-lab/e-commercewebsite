"""
Django settings for negadewbsite project.

Configuration is environment-driven so the same codebase works locally (SQLite,
DEBUG on) and on Render (PostgreSQL, DEBUG off, secure cookies, file + console
logs). See DEPLOYMENT.md for the full list of environment variables.
"""

import os
from pathlib import Path
from urllib.parse import unquote, urlparse

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in {'1', 'true', 'yes', 'on'}


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _database_config():
    """Parse DATABASE_URL (PostgreSQL or SQLite), falling back to local SQLite."""
    url = os.environ.get('DATABASE_URL', '').strip()
    if not url:
        return {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }

    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme in ('postgres', 'postgresql'):
        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': unquote(parsed.path).lstrip('/'),
            'USER': unquote(parsed.username or ''),
            'PASSWORD': unquote(parsed.password or ''),
            'HOST': parsed.hostname or 'localhost',
            'PORT': parsed.port or 5432,
            'CONN_MAX_AGE': _env_int('DB_CONN_MAX_AGE', 60),
        }
    if scheme == 'sqlite':
        return {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': unquote(parsed.path) if parsed.path else (BASE_DIR / 'db.sqlite3'),
        }
    raise ValueError(f'Unsupported DATABASE_URL scheme: {scheme}')


# SECURITY WARNING: set DJANGO_SECRET_KEY in production!
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-6k9cs#u3atai*&(i_a5!b229hypdu#14nas!byi(jem34k0a@0')

# DEBUG is off by default whenever a hosted database / Render is detected.
DEBUG = _env_bool('DEBUG', not (bool(os.environ.get('DATABASE_URL')) or _env_bool('RENDER')))

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1,testserver,.onrender.com').split(',')
    if host.strip()
]


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.forms',
    'accounts',
    'store',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'accounts.middleware.SecurityBlocklistMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'accounts.middleware.MfaEnforcementMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'negadewbsite.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'store.context_processors.global_nav',
                'accounts.context_processors.notification_badge',
            ],
        },
    },
]

WSGI_APPLICATION = 'negadewbsite.wsgi.application'
# Use the project TEMPLATES (including DIRS) for custom form widget templates.
FORM_RENDERER = 'django.forms.renderers.TemplatesSetting'


# Database (PostgreSQL via DATABASE_URL on Render, SQLite locally)
DATABASES = {'default': _database_config()}


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'home'


# ---------------------------------------------------------------------------
# Session & transport security
# Render terminates TLS at its proxy and forwards X-Forwarded-Proto: https.
# ---------------------------------------------------------------------------
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = not DEBUG and _env_bool('SECURE_SSL_REDIRECT', True)
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = _env_int('SESSION_COOKIE_AGE', 12 * 60 * 60)
SESSION_EXPIRE_AT_BROWSER_CLOSE = _env_bool('SESSION_EXPIRE_AT_BROWSER_CLOSE', False)
SESSION_SAVE_EVERY_REQUEST = _env_bool('SESSION_SAVE_EVERY_REQUEST', True)
SESSION_ENGINE = os.environ.get('SESSION_ENGINE', 'django.contrib.sessions.backends.db')
SESSION_SERIALIZER = 'django.contrib.sessions.serializers.JSONSerializer'
if not DEBUG:
    SECURE_HSTS_SECONDS = _env_int('SECURE_HSTS_SECONDS', 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', True)
    SECURE_HSTS_PRELOAD = _env_bool('SECURE_HSTS_PRELOAD', True)


# ---------------------------------------------------------------------------
# Logging: rotating files on disk (logs/) plus stdout for Render's log viewer.
# ---------------------------------------------------------------------------
LOG_DIR = Path(os.environ.get('LOG_DIR', BASE_DIR / 'logs'))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_MAX_BYTES = _env_int('LOG_MAX_BYTES', 5 * 1024 * 1024)
LOG_BACKUP_COUNT = _env_int('LOG_BACKUP_COUNT', 5)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{asctime} [{levelname}] {name} {message}',
            'style': '{',
        },
        'security': {
            'format': '{asctime} [{levelname}] SECURITY ip={ip} user={user} event={event} {message}',
            'style': '{',
            'defaults': {'ip': '-', 'user': '-', 'event': '-'},
        },
    },
    'filters': {
        'require_debug_false': {'()': 'django.utils.log.RequireDebugFalse'},
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
        'file_general': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'negade.log'),
            'maxBytes': LOG_MAX_BYTES,
            'backupCount': LOG_BACKUP_COUNT,
            'formatter': 'verbose',
            'encoding': 'utf-8',
        },
        'file_security': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'security.log'),
            'maxBytes': LOG_MAX_BYTES,
            'backupCount': LOG_BACKUP_COUNT,
            'formatter': 'security',
            'encoding': 'utf-8',
        },
        'file_errors': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'errors.log'),
            'maxBytes': LOG_MAX_BYTES,
            'backupCount': LOG_BACKUP_COUNT,
            'formatter': 'verbose',
            'level': 'ERROR',
            'encoding': 'utf-8',
        },
        'mail_admins': {
            'class': 'django.utils.log.AdminEmailHandler',
            'level': 'ERROR',
            'filters': ['require_debug_false'],
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file_general', 'file_errors'],
            'level': os.environ.get('DJANGO_LOG_LEVEL', 'INFO'),
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console', 'file_general', 'file_errors', 'mail_admins'],
            'level': 'ERROR',
            'propagate': False,
        },
        'security': {
            'handlers': ['console', 'file_security', 'file_errors'],
            'level': 'INFO',
            'propagate': False,
        },
        'accounts': {
            'handlers': ['console', 'file_general'],
            'level': 'INFO',
            'propagate': False,
        },
    },
    'root': {
        'handlers': ['console', 'file_general', 'file_errors'],
        'level': 'WARNING',
    },
}


# ---------------------------------------------------------------------------
# Email (MFA codes, shop approval, order & payment notifications)
# Console backend locally; configure SMTP_* / EMAIL_* in production.
# ---------------------------------------------------------------------------
EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend'
)
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_USE_TLS = _env_bool('EMAIL_USE_TLS', True)
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.environ.get(
    'DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'Negade <noreply@negade.local>'
)
ADMIN_ALERT_EMAILS = [
    address.strip()
    for address in os.environ.get('ADMIN_ALERT_EMAILS', '').split(',')
    if address.strip()
]


# ---------------------------------------------------------------------------
# Multi-Factor Authentication (email OTP / Google Authenticator TOTP)
# ---------------------------------------------------------------------------
MFA_ISSUER_NAME = os.environ.get('MFA_ISSUER_NAME', 'Negade')
MFA_CODE_VALIDITY_SECONDS = _env_int('MFA_CODE_VALIDITY_SECONDS', 300)
MFA_MAX_ATTEMPTS = _env_int('MFA_MAX_ATTEMPTS', 5)


# ---------------------------------------------------------------------------
# CAPTCHA (self-contained SVG challenge, no third-party service required)
# ---------------------------------------------------------------------------
CAPTCHA_ENABLED = _env_bool('CAPTCHA_ENABLED', True)
CAPTCHA_LENGTH = _env_int('CAPTCHA_LENGTH', 5)
CAPTCHA_TTL_SECONDS = _env_int('CAPTCHA_TTL_SECONDS', 300)


# ---------------------------------------------------------------------------
# Brute-force protection / IP blacklist
# ---------------------------------------------------------------------------
# Render forwards the visitor's real IP in X-Forwarded-For; set to False only
# when the app is directly exposed to the internet without a trusted proxy.
TRUST_X_FORWARDED_FOR = _env_bool('TRUST_X_FORWARDED_FOR', True)
AUTH_FAILURE_LIMIT = _env_int('AUTH_FAILURE_LIMIT', 5)
AUTH_FAILURE_WINDOW_MINUTES = _env_int('AUTH_FAILURE_WINDOW_MINUTES', 15)
AUTH_BAN_MINUTES = _env_int('AUTH_BAN_MINUTES', 30)
SECURITY_LOG_RETENTION_DAYS = _env_int('SECURITY_LOG_RETENTION_DAYS', 30)
BLACKLIST_EXEMPT_PATHS = ('/health', '/v1/models')

# ---------------------------------------------------------------------------
# Bank / Telebirr payment destinations shown at checkout
# ---------------------------------------------------------------------------
PAYMENT_BANK_NAME = os.environ.get('PAYMENT_BANK_NAME', 'Commercial Bank of Ethiopia')
PAYMENT_BANK_ACCOUNT_NAME = os.environ.get('PAYMENT_BANK_ACCOUNT_NAME', 'Negade Marketplace PLC')
PAYMENT_BANK_ACCOUNT_NUMBER = os.environ.get('PAYMENT_BANK_ACCOUNT_NUMBER', '1000123456789')
PAYMENT_TELEBIRR_NUMBER = os.environ.get('PAYMENT_TELEBIRR_NUMBER', '+251 91 000 0000')
PAYMENT_TELEBIRR_NAME = os.environ.get('PAYMENT_TELEBIRR_NAME', 'Negade Marketplace')

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
