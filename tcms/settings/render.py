# pylint: disable=wildcard-import, unused-wildcard-import

"""
Django production settings tuned for Render.com deployment.
"""

import importlib.util
import os
import pathlib
from urllib.parse import urlparse

from tcms.settings.product import *  # noqa: F401,F403
from tcms.utils.secrets import get_secret

BASE_DIR = pathlib.Path(__file__).resolve().parents[2]

DEBUG = os.environ.get("DEBUG", "False").lower() == "true"

SECRET_KEY = os.environ.get("SECRET_KEY") or get_secret("KIWI_SECRET_KEY", "change-me-on-render")

RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()

ALLOWED_HOSTS = ["127.0.0.1", "localhost", ".onrender.com", "*"]
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.insert(0, RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = ["https://*.onrender.com"]
if RENDER_EXTERNAL_HOSTNAME:
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")
extra_csrf = os.environ.get("CSRF_TRUSTED_ORIGINS", "").strip()
if extra_csrf:
    CSRF_TRUSTED_ORIGINS.extend(
        origin.strip() for origin in extra_csrf.split(",") if origin.strip()
    )

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "True").lower() == "true"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = (
    os.environ.get("COOKIE_SECURE", "True").lower() == "true"
)


def _database_from_url(database_url: str) -> dict:
    if importlib.util.find_spec("dj_database_url") is not None:
        import dj_database_url  # pylint: disable=import-outside-toplevel

        return dj_database_url.parse(
            database_url,
            conn_max_age=600,
            ssl_require=database_url.startswith(("postgres://", "postgresql://")),
        )

    parsed = urlparse(database_url)
    scheme = (parsed.scheme or "").lower()
    if scheme in ("postgres", "postgresql"):
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path.lstrip("/"),
            "USER": parsed.username or "",
            "PASSWORD": parsed.password or "",
            "HOST": parsed.hostname or "",
            "PORT": str(parsed.port or "5432"),
            "CONN_MAX_AGE": 600,
            "OPTIONS": {"sslmode": "require"},
        }
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": parsed.path or str(BASE_DIR / "kiwi.render.sqlite3"),
    }


DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL:
    DATABASES = {"default": _database_from_url(DATABASE_URL)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("SQLITE_DB_PATH", str(BASE_DIR / "kiwi.render.sqlite3")),
        }
    }

STATIC_ROOT = str(BASE_DIR / "staticfiles")
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", str(BASE_DIR / "uploads"))

if importlib.util.find_spec("whitenoise") is not None:
    if "whitenoise.middleware.WhiteNoiseMiddleware" not in MIDDLEWARE:
        sec_idx = (
            MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1
            if "django.middleware.security.SecurityMiddleware" in MIDDLEWARE
            else 0
        )
        MIDDLEWARE.insert(sec_idx, "whitenoise.middleware.WhiteNoiseMiddleware")
    STORAGES["staticfiles"]["BACKEND"] = (
        "whitenoise.storage.CompressedStaticFilesStorage"
    )

if not os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

LOGGING["loggers"]["django.request"] = {
    "handlers": ["console"],
    "level": os.environ.get("DJANGO_LOG_LEVEL", "ERROR"),
    "propagate": False,
}
