# Financial Ledger API

A double-entry ledger built with FastAPI, SQLAlchemy, and PostgreSQL. It records balanced journal transactions and computes account balances from their entries.

## Run with Docker Compose

Use Docker Desktop with Linux containers on Windows or macOS, or Docker Engine
with Compose v2 and access to the daemon on Linux. Run the commands from the
project directory. The first build requires access to the container registry and PyPI.

```sh
docker compose up --build
```

Compose starts PostgreSQL, runs `alembic upgrade head`, and starts the API after the migration succeeds. Open [Swagger UI](http://localhost:8000/docs) for the interactive API. PostgreSQL and the API bind to localhost. The Compose credentials are for local development.

If a host port is already in use, set `LEDGER_DB_PORT` or `LEDGER_API_PORT`
in a project-local `.env` file before running Compose. Use the new port in
your browser or local database URL.

## Run with Poetry

Use Python 3.11 or later, Poetry 2, and PostgreSQL. The commands below use the Compose database. If you already have a PostgreSQL instance, set `DATABASE_URL` to its connection URL and omit the first command.

```sh
docker compose up -d --wait db
poetry install
export DATABASE_URL=postgresql+psycopg://ledger:ledger@localhost:5432/ledger
poetry run alembic upgrade head
poetry run uvicorn ledger.api.main:app
```

In PowerShell, use `$env:DATABASE_URL = 'postgresql+psycopg://ledger:ledger@localhost:5432/ledger'`
in place of the `export` command.

## API

| Method | Endpoint | Success |
| --- | --- | --- |
| POST | `/api/accounts` | 201 with the created account and its zero balance |
| GET | `/api/accounts` | 200 with all accounts and current balances |
| GET | `/api/accounts/{id}` | 200 with the account and its current balance |
| POST | `/api/transactions` | 201 with the complete transaction |
| GET | `/api/transactions/{id}` | 200 with the transaction and all its entries |
| GET | `/api/accounts/{id}/transactions` | 200 with complete matching transactions, ordered by date and ID |

Create two accounts with bodies such as `{"name":"Cash","type":"ASSET"}` and `{"name":"Sales","type":"REVENUE"}`. Use their returned UUIDs in a transaction.

```json
{
  "description": "Record a cash sale",
  "date": "2024-01-15T10:30:00Z",
  "entries": [
    {"accountId": "<cash UUID>", "type": "DEBIT", "amount": "100.25"},
    {"accountId": "<sales UUID>", "type": "CREDIT", "amount": "100.25"}
  ]
}
```

The API accepts decimal strings and JSON numbers for amounts. It returns amounts and balances as decimal strings so clients can preserve precision. Invalid input returns HTTP 400, an unknown resource or account reference returns 404, and a duplicate account name returns 409.

## Architecture

- `ledger/domain` defines immutable accounts, entries, and transactions. It enforces positive amounts, required text, and double-entry rules. Assets and expenses use debit minus credit. Liabilities and revenue use credit minus debit.
- `ledger/application` implements ledger use cases against a repository protocol. It checks that all referenced accounts exist before posting.
- `ledger/infrastructure` implements the repository with SQLAlchemy. A database transaction commits the journal header and its entries together. PostgreSQL enforces foreign keys, unique names, valid types, and amount constraints. A single aggregate query retrieves debit and credit totals for account balances. The account-history query returns each transaction once, in its entirety, even if several entries match.
- `ledger/api` handles HTTP, request and response schemas, and error translation. Incoming fractional JSON values are parsed directly as decimals. Alembic owns schema changes.

## Assumptions and improvements

The ledger uses a single currency, two decimal places, and up to 16 whole digits per entry. Amounts requiring rounding are rejected. Account names are trimmed and compared case-sensitively. Names and descriptions have limits of 255 and 2,000 characters. Offset-free dates are interpreted as UTC. Balances include all posted entries, and negative balances are allowed.

Transactions are append-only through the API. The service assumes it is the sole writer. For a deployment with other writers, enforce journal-wide integrity in PostgreSQL as well. For a public deployment, add authentication and authorization. For clients that automatically retry POST requests, add idempotency keys.

## Tests

To run the full suite in Docker, including the PostgreSQL integration tests:

```sh
docker compose run --build --rm verify
```

With Poetry and a PostgreSQL connection:

```sh
poetry run pytest tests/unit
docker compose up -d --wait db
TEST_DATABASE_URL=postgresql+psycopg://ledger:ledger@localhost:5432/ledger poetry run pytest
```

Integration tests require permission to create a schema. Each test creates a unique schema in the configured database, applies the migration, checks it against the ORM metadata, and removes the schema at teardown. Without `TEST_DATABASE_URL`, Pytest skips the integration suite. The dependency-free domain tests can also run with `python3 -m unittest discover -s tests/unit`.

In PowerShell, set `$env:TEST_DATABASE_URL` before running `poetry run pytest`.

## Lint and formatting

```sh
docker compose run --build --rm --no-deps verify ruff check .
docker compose run --build --rm --no-deps verify ruff format --check .
```

With Poetry:

```sh
poetry install --with lint
poetry run ruff check .
poetry run ruff format --check .
```
