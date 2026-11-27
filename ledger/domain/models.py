from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, Inexact, Rounded, localcontext
from enum import StrEnum
from uuid import UUID

CENT = Decimal("0.01")
AMOUNT_LIMIT = Decimal("1e16")
NAME_LENGTH = 255
DESCRIPTION_LENGTH = 2000


class ValidationError(ValueError):
    pass


class AccountType(StrEnum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    REVENUE = "REVENUE"
    EXPENSE = "EXPENSE"

    @property
    def normal_side(self) -> "EntryType":
        if self in (AccountType.ASSET, AccountType.EXPENSE):
            return EntryType.DEBIT
        return EntryType.CREDIT


class EntryType(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


def _required_text(value: str, field: str, max_length: int) -> str:
    value = value.strip()
    if not value or len(value) > max_length or "\x00" in value:
        raise ValidationError(f"{field} must contain 1 to {max_length} characters without NUL")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValidationError(f"{field} must be valid Unicode text") from exc
    return value


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    name: str
    type: AccountType

    def __post_init__(self) -> None:
        if not isinstance(self.type, AccountType):
            raise ValidationError("Invalid account type")
        object.__setattr__(self, "name", _required_text(self.name, "Name", NAME_LENGTH))

    def balance(self, debits: Decimal, credits: Decimal) -> Decimal:
        # PostgreSQL SUM can grow beyond the precision of a single stored amount.
        with localcontext() as context:
            # Include whole digits implied by the exponent, cents, and a possible carry.
            context.prec = max(
                len(debits.as_tuple().digits) + 3,
                len(credits.as_tuple().digits) + 3,
                debits.adjusted() + 4,
                credits.adjusted() + 4,
            )
            debit_balance = (debits - credits).quantize(CENT)
            if self.type.normal_side == EntryType.DEBIT or not debit_balance:
                return debit_balance
            return -debit_balance


@dataclass(frozen=True, slots=True)
class Entry:
    account_id: UUID
    type: EntryType
    amount: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.type, EntryType):
            raise ValidationError("Invalid entry type")
        if not isinstance(self.amount, Decimal):
            raise ValidationError("Amount must be a Decimal")
        if not self.amount.is_finite() or not 0 < self.amount < AMOUNT_LIMIT:
            raise ValidationError("Amount must be a positive decimal below 10^16")
        with localcontext() as context:
            context.prec = 19
            # Compare after quantization so extra trailing zeros stay valid.
            context.traps[Inexact] = False
            context.traps[Rounded] = False
            amount = self.amount.quantize(CENT)
        if amount != self.amount:
            raise ValidationError("Amount must have at most two decimal places")
        object.__setattr__(self, "amount", amount)


@dataclass(frozen=True, slots=True)
class Transaction:
    id: UUID
    date: datetime
    description: str
    entries: tuple[Entry, ...]

    def __post_init__(self) -> None:
        description = _required_text(self.description, "Description", DESCRIPTION_LENGTH)
        object.__setattr__(self, "description", description)
        try:
            date = self.date
            if date.utcoffset() is None:
                date = date.replace(tzinfo=timezone.utc)
            object.__setattr__(self, "date", date.astimezone(timezone.utc))
        except (OverflowError, ValueError) as exc:
            raise ValidationError("Date is outside the supported UTC range") from exc

        object.__setattr__(self, "entries", tuple(self.entries))
        if len(self.entries) < 2:
            raise ValidationError("A transaction requires at least two entries")
        if any(not isinstance(entry, Entry) for entry in self.entries):
            raise ValidationError("A transaction requires validated entries")
        with localcontext() as context:
            context.prec = 18 + len(str(len(self.entries)))
            debit = sum((e.amount for e in self.entries if e.type == EntryType.DEBIT), Decimal(0))
            credit = sum((e.amount for e in self.entries if e.type == EntryType.CREDIT), Decimal(0))
        if not debit or not credit:
            raise ValidationError("A transaction requires both debit and credit entries")
        if debit != credit:
            raise ValidationError("Total debits must equal total credits")
