from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID, uuid4

from ledger.domain.models import Account, AccountType, Entry, Transaction


class NotFoundError(LookupError):
    pass


class DuplicateAccountError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class AccountBalance:
    id: UUID
    name: str
    type: AccountType
    balance: Decimal


AccountTotals = tuple[Account, Decimal, Decimal]


class LedgerRepository(Protocol):
    def add_account(self, account: Account) -> None: ...
    def account_totals(self, account_id: UUID | None = None) -> list[AccountTotals]: ...
    def existing_accounts(self, account_ids: set[UUID]) -> set[UUID]: ...
    def add_transaction(self, transaction: Transaction) -> None: ...
    def transactions(
        self,
        *,
        transaction_id: UUID | None = None,
        account_id: UUID | None = None,
    ) -> list[Transaction]: ...


class LedgerService:
    def __init__(self, repository: LedgerRepository) -> None:
        self.repository = repository

    def create_account(self, name: str, account_type: AccountType) -> AccountBalance:
        account = Account(uuid4(), name, account_type)
        self.repository.add_account(account)
        return self._balance(account, Decimal(0), Decimal(0))

    @staticmethod
    def _balance(account: Account, debits: Decimal, credits: Decimal) -> AccountBalance:
        return AccountBalance(
            account.id, account.name, account.type, account.balance(debits, credits)
        )

    def accounts(self) -> list[AccountBalance]:
        return [self._balance(*row) for row in self.repository.account_totals()]

    def account(self, account_id: UUID) -> AccountBalance:
        rows = self.repository.account_totals(account_id)
        if not rows:
            raise NotFoundError(f"Account {account_id} not found")
        return self._balance(*rows[0])

    def create_transaction(
        self,
        description: str,
        date: datetime,
        entries: tuple[Entry, ...],
    ) -> Transaction:
        transaction = Transaction(uuid4(), date, description, entries)
        account_ids = {entry.account_id for entry in transaction.entries}
        missing = account_ids - self.repository.existing_accounts(account_ids)
        if missing:
            raise NotFoundError(f"Accounts not found: {', '.join(sorted(map(str, missing)))}")
        self.repository.add_transaction(transaction)
        return transaction

    def transaction(self, transaction_id: UUID) -> Transaction:
        rows = self.repository.transactions(transaction_id=transaction_id)
        if not rows:
            raise NotFoundError(f"Transaction {transaction_id} not found")
        return rows[0]

    def account_transactions(self, account_id: UUID) -> list[Transaction]:
        if not self.repository.existing_accounts({account_id}):
            raise NotFoundError(f"Account {account_id} not found")
        return self.repository.transactions(account_id=account_id)
