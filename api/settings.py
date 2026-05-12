"""Django settings for the TeamSec Financial Adapter API."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "corsheaders",
    "api.apps.core",
    "warehouse",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "api.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "frontend" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

WSGI_APPLICATION = "api.wsgi.application"

# ── Two databases ─────────────────────────────────────────────────────────────
_pg = {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
    "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    "USER": os.environ.get("POSTGRES_USER", "teamsec"),
    "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
}

DATABASES = {
    "default": {**_pg, "NAME": os.environ.get("METADATA_DB_NAME", "metadata_db")},
    "warehouse": {**_pg, "NAME": os.environ.get("WAREHOUSE_DB_NAME", "warehouse_db")},
}

DATABASE_ROUTERS = ["api.db_router.WarehouseRouter"]

# ── DRF ───────────────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["api.auth.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 100,
}

# ── JWT ───────────────────────────────────────────────────────────────────────
JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-secret")
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256")
JWT_ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# ── CORS ──────────────────────────────────────────────────────────────────────
CORS_ALLOW_ALL_ORIGINS = DEBUG

# ── Static files ──────────────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Bank Simulator endpoints ──────────────────────────────────────────────────
BANK001_URL = os.environ.get("BANK001_URL", "http://bank001:8001")
BANK001_API_KEY = os.environ.get("BANK001_API_KEY", "bank001-secret-key")
BANK002_URL = os.environ.get("BANK002_URL", "http://bank002:8002")
BANK002_API_KEY = os.environ.get("BANK002_API_KEY", "bank002-secret-key")
BANK003_URL = os.environ.get("BANK003_URL", "http://bank003:8003")
BANK003_API_KEY = os.environ.get("BANK003_API_KEY", "bank003-secret-key")

# ── Tenant API keys (used by the Django login endpoint to issue JWTs) ─────────
BANK_API_KEYS = {
    "BANK001": os.environ.get("BANK001_TENANT_KEY", "tenant-bank001-key"),
    "BANK002": os.environ.get("BANK002_TENANT_KEY", "tenant-bank002-key"),
    "BANK003": os.environ.get("BANK003_TENANT_KEY", "tenant-bank003-key"),
}
