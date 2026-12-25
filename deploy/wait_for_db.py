"""Wait until PostgreSQL accepts connections, then exit successfully."""

import os
import sys
import time

import psycopg


def main() -> int:
    params = {
        "dbname": os.getenv("DB_NAME", "revisetech_db"),
        "user": os.getenv("DB_USER", "revisetech_user"),
        "password": os.getenv("DB_PASSWORD"),
        "host": os.getenv("DB_HOST", "localhost"),
        "port": os.getenv("DB_PORT", "5432"),
        "connect_timeout": 3,
    }
    deadline = time.monotonic() + int(os.getenv("DB_WAIT_SECONDS", "60"))

    while True:
        try:
            with psycopg.connect(**params):
                return 0
        except Exception as exc:
            if time.monotonic() >= deadline:
                print(f"database unavailable: {exc}", file=sys.stderr)
                return 1
            time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
