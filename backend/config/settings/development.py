"""Development settings for AutoLead AI."""

import os

from config.settings.base import *  # noqa: F401, F403

DEBUG = True
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-fallback-key-change-me")
SIMPLE_JWT["SIGNING_KEY"] = SECRET_KEY  # noqa: F405
DEMO_SEEDING_ALLOWED = True
