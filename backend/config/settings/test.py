"""Test settings for AutoLead AI (PostgreSQL-backed)."""

import os

from config.settings.base import *  # noqa: F401, F403

DEBUG = False
SECRET_KEY = os.environ.get("SECRET_KEY", "test-only-secret-key-not-for-production")
SIMPLE_JWT["SIGNING_KEY"] = SECRET_KEY  # noqa: F405

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]
