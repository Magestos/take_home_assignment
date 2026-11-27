from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from ledger.domain.models import DESCRIPTION_LENGTH, NAME_LENGTH, AccountType, EntryType


class Base(DeclarativeBase):
    pass


class AccountRow(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("name", name="uq_accounts_name"),
        CheckConstraint("length(btrim(name)) > 0", name="ck_accounts_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    type: Mapped[AccountType] = mapped_column(
        Enum(AccountType, native_enum=False, create_constraint=True, name="ck_accounts_type")
    )


class TransactionRow(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("length(btrim(description)) > 0", name="ck_transactions_description"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    description: Mapped[str] = mapped_column(String(DESCRIPTION_LENGTH))
    entries: Mapped[list["EntryRow"]] = relationship(order_by="EntryRow.position", lazy="raise")


class EntryRow(Base):
    __tablename__ = "transaction_entries"
    __table_args__ = (
        CheckConstraint("amount > 0 AND amount < 10000000000000000", name="ck_entries_amount"),
        CheckConstraint("position >= 0", name="ck_entries_position"),
    )

    transaction_id: Mapped[UUID] = mapped_column(ForeignKey("transactions.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", name="fk_entries_account"), index=True
    )
    type: Mapped[EntryType] = mapped_column(
        Enum(EntryType, native_enum=False, create_constraint=True, name="ck_entries_type")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
