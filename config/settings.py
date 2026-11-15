"""
Django settings for asgipos-python.

Rebuild of asgipos-go (Service POS & Booking SaaS backend) on Django + DRF.
See docs/ARCHITECTURE.md for the mapping from the Go modules to these apps.
"""

from datetime import timedelta
from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config("SECRET_KEY", default="django-insecure-change-me-in-prod")
DEBUG = config("DEBUG", default=True, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "django_filters",
    "apps.core",
    "apps.business",
    "apps.outlet",
    "apps.member",
    "apps.customer",
    "apps.team",
    "apps.catalog",
    "apps.appointment",
    "apps.checkout",
    "apps.wallet",
    "apps.stock",
    "apps.records",
    "apps.reminder",
    "apps.expense",
    "apps.attendance",
    "apps.audit",
    "apps.report",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Resolves the active business from the JWT / X-Business-ID header and
    # sets `SET LOCAL app.business_id` for the request's DB transaction so
    # PostgreSQL Row-Level Security (mirrors asgipos-go's RLS policies) applies.
    "apps.core.middleware.TenantMiddleware",
    "apps.core.middleware.IdempotencyMiddleware",
    "apps.core.observability.RequestIDMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Two roles, same database (mirrors asgipos-go's docker-compose: migrations
# run as the owner role, the API serves requests as a restricted role with
# neither SUPERUSER nor BYPASSRLS so Row-Level Security is actually
# enforced). DB_ROLE=owner only for `manage.py migrate`/`makemigrations`.
_DB_ROLE = config("DB_ROLE", default="app")
_DB_USER, _DB_PASSWORD = (
    (config("DB_OWNER_USER"), config("DB_OWNER_PASSWORD"))
    if _DB_ROLE == "owner"
    else (config("DB_APP_USER"), config("DB_APP_PASSWORD"))
)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="asgipos"),
        "USER": _DB_USER,
        "PASSWORD": _DB_PASSWORD,
        "HOST": config("DB_HOST", default="127.0.0.1"),
        "PORT": config("DB_PORT", default="5432"),
        "ATOMIC_REQUESTS": True,
    }
}

AUTH_USER_MODEL = "core.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.core.authentication.BusinessScopedJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
        "apps.core.guard.Guarded",
    ),
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.CursorPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": ("django_filters.rest_framework.DjangoFilterBackend",),
    "EXCEPTION_HANDLER": "apps.core.exceptions.error_envelope_exception_handler",
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    # Layered rate limiting (PRD section 9): per-IP on auth endpoints
    # (opt-in via throttle_classes there), per-business and per-user on
    # everything else, both using the business's plan limit.
    "DEFAULT_THROTTLE_CLASSES": (
        "apps.core.throttling.BusinessRateThrottle",
        "apps.core.throttling.UserPlanRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {"auth": "20/min"},
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
}

# App-level constants (asgipos-go's "code, not tables" decision — see PRD section 7).
RECORD_RETENTION_MONTHS = 60
ATTENDANCE_MAX_SESSIONS_PER_DAY = 3
ATTENDANCE_AUTO_CLOSE_HOURS = 16
ATTENDANCE_MAX_EVENT_AGE_HOURS = 12
IDEMPOTENCY_RECORD_TTL_HOURS = 72
IMPORT_MAX_ROWS = 5000

DATA_ENCRYPTION_KEY = config("DATA_ENCRYPTION_KEY", default="")

STORAGE_DRIVER = config("STORAGE_DRIVER", default="local")  # "local" or "s3"
STORAGE_DIR = config("STORAGE_DIR", default=str(BASE_DIR / "storage"))
STORAGE_S3_ENDPOINT = config("STORAGE_S3_ENDPOINT", default="")  # blank = real AWS
STORAGE_S3_REGION = config("STORAGE_S3_REGION", default="")
STORAGE_S3_BUCKET = config("STORAGE_S3_BUCKET", default="")
STORAGE_S3_ACCESS_KEY = config("STORAGE_S3_ACCESS_KEY", default="")
STORAGE_S3_SECRET_KEY = config("STORAGE_S3_SECRET_KEY", default="")
STORAGE_S3_PATH_STYLE = config("STORAGE_S3_PATH_STYLE", default=False, cast=bool)  # MinIO/R2-style

METRICS_TOKEN = config("METRICS_TOKEN", default="")

# PRD section 9: "Log aplikasi: struktur, selalu membawa request_id dan
# business_id, tanpa data pribadi mentah." apps.core.observability.
# RequestIDMiddleware logs one "request" line per request with both.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "apps.core.observability.RequestIDLogFilter"},
    },
    "formatters": {
        "structured": {"()": "apps.core.observability.JSONFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_id"],
            "formatter": "structured",
        },
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "apps.core.request": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
