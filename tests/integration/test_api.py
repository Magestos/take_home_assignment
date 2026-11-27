import os
from collections.abc import Iterator
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from ledger.api.main import create_app
from ledger.application.service import NotFoundError
from ledger.domain.models import Entry, EntryType, Transaction
from ledger.infrastructure.repository import SqlLedgerRepository


@pytest.fixture
def database() -> Iterator[str]:
    value = os.getenv("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    url = make_url(value)
    if url.get_backend_name() != "postgresql":
        pytest.fail("TEST_DATABASE_URL must point to PostgreSQL")
    schema = f"ledger_test_{uuid4().hex}"
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        test_url = url.update_query_dict({"options": f"-csearch_path={schema}"})
        rendered_url = test_url.render_as_string(hide_password=False)
        config = Config("alembic.ini")
        config.attributes["database_url"] = rendered_url
        command.upgrade(config, "head")
        command.check(config)
        yield rendered_url
        command.downgrade(config, "base")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


@pytest.fixture
def client(database: str) -> Iterator[TestClient]:
    with TestClient(create_app(database)) as client:
        yield client


def create_account(client: TestClient, account_type: str = "ASSET") -> str:
    response = client.post("/api/accounts", json={"name": uuid4().hex, "type": account_type})
    assert response.status_code == 201, response.text
    assert response.json()["balance"] == "0.00"
    return response.json()["id"]


def transaction_payload(debit: str, credit: str, amount: str = "10.00") -> dict:
    return {
        "description": "Ledger posting",
        "date": "2024-01-15T10:30:00",
        "entries": [
            {"accountId": debit, "type": "DEBIT", "amount": amount},
            {"accountId": credit, "type": "CREDIT", "amount": amount},
        ],
    }


def test_create_read_and_list_accounts(client: TestClient) -> None:
    empty = client.get("/api/accounts")
    assert empty.status_code == 200
    assert empty.json() == []
    account = create_account(client)
    response = client.get(f"/api/accounts/{account}")
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "ASSET"
    assert data["balance"] == "0.00"
    listing = client.get("/api/accounts")
    assert listing.status_code == 200
    assert listing.json() == [data]
    duplicate = client.post("/api/accounts", json={"name": f" {data['name']} ", "type": "EXPENSE"})
    assert duplicate.status_code == 409
    assert client.post("/api/accounts", json={"name": " \t ", "type": "ASSET"}).status_code == 400
    assert client.post("/api/accounts", json={"name": "Cash", "type": "INVALID"}).status_code == 400


def test_create_and_read_full_transactions_and_calculate_balances(client: TestClient) -> None:
    cash = create_account(client)
    revenue = create_account(client, "REVENUE")
    expenses = create_account(client, "EXPENSE")
    posts = [
        transaction_payload(cash, revenue, "100.10"),
        transaction_payload(expenses, cash, "20.05"),
    ]
    # Two entries on the same account must still produce one transaction in its history.
    posts[0]["entries"][0]["amount"] = "100.00"
    posts[0]["entries"].append({"accountId": cash, "type": "DEBIT", "amount": "0.10"})
    # Post a backdated transaction last so insertion order differs from history order.
    posts.append(transaction_payload(cash, revenue, "1.00"))
    posts[2]["date"] = "2024-01-14T10:30:00"

    created = []
    for payload in posts:
        response = client.post("/api/transactions", json=payload)
        assert response.status_code == 201, response.text
        data = response.json()
        assert data["entries"] == payload["entries"]
        expected_date = datetime.fromisoformat(payload["date"]).replace(tzinfo=timezone.utc)
        assert datetime.fromisoformat(data["date"]) == expected_date
        result = client.get(f"/api/transactions/{data['id']}")
        assert result.status_code == 200
        assert result.json() == data
        created.append(data)

    balances = {item["id"]: item["balance"] for item in client.get("/api/accounts").json()}
    assert balances[cash] == "81.05"
    assert balances[revenue] == "101.10"
    assert balances[expenses] == "20.05"
    assert client.get(f"/api/accounts/{cash}").json()["balance"] == "81.05"
    history = client.get(f"/api/accounts/{cash}/transactions")
    assert history.status_code == 200
    expected_history = sorted(
        created, key=lambda item: (datetime.fromisoformat(item["date"]), UUID(item["id"]))
    )
    assert history.json() == expected_history
    assert client.get(f"/api/accounts/{revenue}/transactions").json() == [created[2], created[0]]


def test_reject_invalid_transaction_without_persisting_rows(
    client: TestClient, database: str
) -> None:
    cash = create_account(client)
    revenue = create_account(client, "REVENUE")
    payload = transaction_payload(cash, revenue)
    payload["entries"][1]["amount"] = "10.01"
    engine = create_engine(database)
    try:
        with engine.connect() as connection:
            before = connection.scalar(text("SELECT count(*) FROM transactions"))
            assert client.post("/api/transactions", json=payload).status_code == 400
            assert connection.scalar(text("SELECT count(*) FROM transactions")) == before
    finally:
        engine.dispose()
    assert client.get(f"/api/accounts/{cash}/transactions").json() == []
    assert client.get(f"/api/accounts/{cash}").json()["balance"] == "0.00"


def test_missing_resources_and_malformed_request(client: TestClient) -> None:
    cash = create_account(client)
    missing = str(uuid4())
    assert (
        client.post("/api/transactions", json=transaction_payload(cash, missing)).status_code == 404
    )
    assert client.get(f"/api/accounts/{missing}").status_code == 404
    assert client.get(f"/api/accounts/{missing}/transactions").status_code == 404
    assert client.get(f"/api/transactions/{missing}").status_code == 404
    assert client.get("/api/accounts/not-a-uuid").status_code == 400
    malformed = client.post(
        "/api/transactions", content=b"{", headers={"Content-Type": "application/json"}
    )
    assert malformed.status_code == 400


@pytest.mark.parametrize(
    "invalid_case", ["one entry", "only debits", "zero amount", "blank description"]
)
def test_transaction_validation_returns_400(client: TestClient, invalid_case: str) -> None:
    cash = create_account(client)
    revenue = create_account(client, "REVENUE")
    payload = transaction_payload(cash, revenue)
    if invalid_case == "one entry":
        payload["entries"].pop()
    elif invalid_case == "only debits":
        payload["entries"][1]["type"] = "DEBIT"
    elif invalid_case == "zero amount":
        payload["entries"][0]["amount"] = "0.00"
    else:
        payload["description"] = " "

    response = client.post("/api/transactions", json=payload)
    assert response.status_code == 400, response.text
    assert client.get(f"/api/accounts/{cash}/transactions").json() == []


def test_json_numbers_preserve_cents_at_storage_limit(client: TestClient) -> None:
    import json

    cash = create_account(client)
    revenue = create_account(client, "REVENUE")
    amount = "9999999999999999.99"
    payload = json.dumps(transaction_payload(cash, revenue, amount)).replace(f'"{amount}"', amount)
    result = client.post(
        "/api/transactions", content=payload, headers={"Content-Type": "application/json"}
    )
    assert result.status_code == 201, result.text
    assert result.json()["entries"][0]["amount"] == amount
    assert client.get(f"/api/accounts/{cash}").json()["balance"] == amount


def test_openapi_documents_validation_and_transaction_field_names(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    operations = [operation for path in schema["paths"].values() for operation in path.values()]
    assert len(operations) == 6
    for operation in operations:
        if "requestBody" in operation or "parameters" in operation:
            assert "400" in operation["responses"]
            assert "422" not in operation["responses"]

    schemas = schema["components"]["schemas"]
    assert set(schemas["TransactionCreate"]["required"]) == {"description", "date", "entries"}
    assert set(schemas["EntryRequest"]["required"]) == {"accountId", "type", "amount"}
    assert set(schemas["EntryResponse"]["properties"]) == {"accountId", "type", "amount"}


def test_liability_balance_and_request_field_validation(client: TestClient) -> None:
    cash = create_account(client)
    liability = create_account(client, "LIABILITY")
    payload = transaction_payload(cash, liability, "25.50")
    entry = payload["entries"][0]
    entry["account_id"] = entry.pop("accountId")
    assert client.post("/api/transactions", json=payload).status_code == 400
    assert client.get(f"/api/accounts/{liability}/transactions").json() == []

    assert (
        client.post(
            "/api/transactions", json=transaction_payload(cash, liability, "25.50")
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/transactions", json=transaction_payload(liability, cash, "5.25")
        ).status_code
        == 201
    )
    response = client.get(f"/api/accounts/{liability}")
    assert response.status_code == 200
    assert response.json()["balance"] == "20.25"


def test_foreign_key_failure_rolls_back_header_and_entries(
    client: TestClient, database: str
) -> None:
    cash = UUID(create_account(client))
    transaction = Transaction(
        uuid4(),
        datetime(2024, 1, 15, tzinfo=timezone.utc),
        "Rollback check",
        (
            Entry(cash, EntryType.DEBIT, Decimal("10.00")),
            Entry(uuid4(), EntryType.CREDIT, Decimal("10.00")),
        ),
    )
    engine = create_engine(database)
    try:
        repository = SqlLedgerRepository(sessionmaker(engine))
        with pytest.raises(NotFoundError):
            repository.add_transaction(transaction)
        with engine.connect() as connection:
            for table, id_column in (
                ("transactions", "id"),
                ("transaction_entries", "transaction_id"),
            ):
                assert (
                    connection.scalar(
                        text(f"SELECT count(*) FROM {table} WHERE {id_column} = :id"),
                        {"id": transaction.id},
                    )
                    == 0
                )
        assert client.get(f"/api/accounts/{cash}").json()["balance"] == "0.00"
    finally:
        engine.dispose()
