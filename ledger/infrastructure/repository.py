from collections.abc import Callable
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ledger.application.service import AccountTotals, DuplicateAccountError, NotFoundError
from ledger.domain.models import Account, Entry, EntryType, Transaction
from ledger.infrastructure.models import AccountRow, EntryRow, TransactionRow


class SqlLedgerRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def add_account(self, account: Account) -> None:
        try:
            with self.session_factory() as session, session.begin():
                session.add(AccountRow(id=account.id, name=account.name, type=account.type))
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                == "uq_accounts_name"
            ):
                raise DuplicateAccountError("An account with that name already exists") from exc
            raise

    def account_totals(self, account_id: UUID | None = None) -> list[AccountTotals]:
        debit = func.coalesce(func.sum(EntryRow.amount).filter(EntryRow.type == EntryType.DEBIT), 0)
        credit = func.coalesce(
            func.sum(EntryRow.amount).filter(EntryRow.type == EntryType.CREDIT), 0
        )
        query = (
            select(AccountRow, debit, credit)
            .outerjoin(EntryRow, EntryRow.account_id == AccountRow.id)
            .group_by(AccountRow.id, AccountRow.name, AccountRow.type)
            .order_by(AccountRow.name, AccountRow.id)
        )
        if account_id is not None:
            query = query.where(AccountRow.id == account_id)
        with self.session_factory() as session:
            return [
                (Account(row.id, row.name, row.type), Decimal(debits), Decimal(credits))
                for row, debits, credits in session.execute(query)
            ]

    def existing_accounts(self, account_ids: set[UUID]) -> set[UUID]:
        with self.session_factory() as session:
            return set(session.scalars(select(AccountRow.id).where(AccountRow.id.in_(account_ids))))

    def add_transaction(self, transaction: Transaction) -> None:
        row = TransactionRow(
            id=transaction.id,
            date=transaction.date,
            description=transaction.description,
            entries=[
                EntryRow(
                    position=position,
                    account_id=entry.account_id,
                    type=entry.type,
                    amount=entry.amount,
                )
                for position, entry in enumerate(transaction.entries)
            ],
        )
        try:
            with self.session_factory() as session, session.begin():
                session.add(row)
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "fk_entries_account":
                raise NotFoundError("A referenced account no longer exists") from exc
            raise

    def transactions(
        self,
        *,
        transaction_id: UUID | None = None,
        account_id: UUID | None = None,
    ) -> list[Transaction]:
        query = (
            select(TransactionRow)
            .options(joinedload(TransactionRow.entries))
            .order_by(TransactionRow.date, TransactionRow.id)
        )
        if transaction_id is not None:
            query = query.where(TransactionRow.id == transaction_id)
        if account_id is not None:
            query = query.where(TransactionRow.entries.any(EntryRow.account_id == account_id))
        with self.session_factory() as session:
            return [
                Transaction(
                    row.id,
                    row.date,
                    row.description,
                    tuple(
                        Entry(entry.account_id, entry.type, entry.amount) for entry in row.entries
                    ),
                )
                for row in session.scalars(query).unique()
            ]
