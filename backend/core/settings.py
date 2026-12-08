"""Django settings for the Mutual Fund KYC Verification Backend."""

import os
import shutil
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-change-me-in-production",
)

DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in {"1", "true", "yes"}

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "corsheaders",
    "django_filters",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    # Local modular KYC apps
    "apps.accounts",
    "apps.applicants",
    "apps.documents",
    "apps.ocr",
    "apps.face_verification",
    "apps.name_matching",
    "apps.kyc",
    "apps.audit",
    "apps.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"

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

WSGI_APPLICATION = "core.wsgi.application"

# Database configuration (SQLite for local dev, PostgreSQL via DB_ENGINE=postgresql)
DB_ENGINE = os.getenv("DB_ENGINE", "sqlite3").lower()
if DB_ENGINE == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "mutual_fund_kyc"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("DB_NAME", "db.sqlite3"),
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# CORS
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if origin.strip()
]

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.getenv("THROTTLE_RATE_ANON", "30/minute"),
        "user": os.getenv("THROTTLE_RATE_USER", "120/minute"),
        "auth": os.getenv("THROTTLE_RATE_AUTH", "20/minute"),
        "verification": os.getenv("THROTTLE_RATE_VERIFICATION", "30/minute"),
    },
}

# JWT Settings
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "30"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.getenv("JWT_REFRESH_TOKEN_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# DRF Spectacular OpenAPI Settings
SPECTACULAR_SETTINGS = {
    "TITLE": "Mutual Fund KYC Verification API",
    "DESCRIPTION": (
        "Backend REST API for Mutual Fund KYC document intake, OCR field extraction, "
        "facial similarity checks (PAN vs Aadhaar, PAN vs Live, Aadhaar vs Live), "
        "name matching, officer review workflow, and audit logging. "
        "Note: OCR and facial similarity do not establish official PAN/Aadhaar authenticity "
        "or substitute for authorized KRA/UIDAI/NSDL verification or liveness detection."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "SECURITY": [{"bearerAuth": []}],
    "ENUM_NAME_OVERRIDES": {
        "VerificationMatchStatusEnum": "apps.face_verification.models.FaceComparison.ComparisonStatus",
    },
    "APPEND_COMPONENTS": {
        "securitySchemes": {
            "bearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
            }
        }
    },
}

# KYC Security, Storage, Retention & Verification Settings
KYC_ENCRYPTION_KEY = os.getenv("KYC_ENCRYPTION_KEY", SECRET_KEY)
KYC_DOCUMENT_RETENTION_DAYS = int(os.getenv("KYC_DOCUMENT_RETENTION_DAYS", "90"))
KYC_MAX_UPLOAD_SIZE_BYTES = int(os.getenv("KYC_MAX_UPLOAD_SIZE_MB", "5")) * 1024 * 1024
KYC_ALLOWED_IMAGE_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
KYC_ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
KYC_MIN_IMAGE_WIDTH = int(os.getenv("KYC_MIN_IMAGE_WIDTH", "200"))
KYC_MIN_IMAGE_HEIGHT = int(os.getenv("KYC_MIN_IMAGE_HEIGHT", "150"))

# Providers & Thresholds (0-100 scale)
KYC_OCR_PROVIDER = os.getenv("KYC_OCR_PROVIDER", "tesseract")
KYC_TESSERACT_CMD = os.getenv("KYC_TESSERACT_CMD", "") or shutil.which("tesseract") or ""
KYC_FACE_PROVIDER = os.getenv("KYC_FACE_PROVIDER", "opencv")
KYC_LIVENESS_PROVIDER = os.getenv("KYC_LIVENESS_PROVIDER", "none")

KYC_FACE_MATCH_THRESHOLD = float(os.getenv("KYC_FACE_MATCH_THRESHOLD", "70.0"))
KYC_FACE_MANUAL_REVIEW_THRESHOLD = float(os.getenv("KYC_FACE_MANUAL_REVIEW_THRESHOLD", "50.0"))
KYC_NAME_MATCH_THRESHOLD = float(os.getenv("KYC_NAME_MATCH_THRESHOLD", "85.0"))
KYC_NAME_MANUAL_REVIEW_THRESHOLD = float(os.getenv("KYC_NAME_MANUAL_REVIEW_THRESHOLD", "65.0"))
KYC_MIN_FACE_QUALITY_SCORE = float(os.getenv("KYC_MIN_FACE_QUALITY_SCORE", "35.0"))
KYC_MIN_BLUR_VARIANCE = float(os.getenv("KYC_MIN_BLUR_VARIANCE", "30.0"))

# Logging (never log raw document content or unmasked identifiers)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}
