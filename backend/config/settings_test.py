"""
Test settings for the Revisetech backend.

Run the test suite with::

    python manage.py test --settings=config.settings_test

The production and development settings use PostgreSQL (see ``settings.py``).
The application role may not own the ``CREATEDB`` privilege, which Django needs
to create its temporary test database. This module keeps the whole project
configuration and only swaps the database backend for an in-memory SQLite
database, so the test suite stays runnable on any workstation.

As soon as the PostgreSQL role is allowed to create databases
(``ALTER ROLE revisetech_user CREATEDB;``), the suite can also be run against
PostgreSQL with the default settings.
"""

from .settings import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}
