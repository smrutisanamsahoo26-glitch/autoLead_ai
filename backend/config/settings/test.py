"""Test settings for AutoLead AI (PostgreSQL-backed)."""

import os

from config.settings.base import *  # noqa: F401, F403

DEBUG = False
_env_secret = os.environ.get("SECRET_KEY", "")
SECRET_KEY = _env_secret if len(_env_secret.encode("utf-8")) >= 32 else "test-only-secret-key-not-for-production-32bytes"
SIMPLE_JWT["SIGNING_KEY"] = SECRET_KEY  # noqa: F405
DEMO_SEEDING_ALLOWED = True

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]
