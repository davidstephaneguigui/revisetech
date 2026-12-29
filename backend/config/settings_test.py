"""
Test settings for the Revisetech backend.

Run the test suite with::

    python manage.py test --settings=config.settings_test

The application role may not own the ``CREATEDB`` privilege, which Django needs
to create its temporary test database. This module keeps the whole project
configuration and swaps two things:

- the database backend, for an in-memory SQLite database, so the suite stays
  runnable on any workstation;
- the password hashers, for MD5, so the ten users built by ``apps.testing``
  cost milliseconds instead of seconds.

MD5 is acceptable here only because the test data is thrown away; it must never
be used by ``settings.py``.
"""

from .settings import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    },
}

# WhiteNoise would scan a STATIC_ROOT that tests never build.
WHITENOISE_AUTOREFRESH = True
