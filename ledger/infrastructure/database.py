import os

DEFAULT_DATABASE_URL = "postgresql+psycopg://ledger:ledger@localhost:5432/ledger"


def database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
