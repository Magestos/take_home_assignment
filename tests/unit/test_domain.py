from datetime import datetime, timedelta, timezone
from decimal import Decimal, Inexact, Rounded, localcontext
from types import SimpleNamespace
from unittest import TestCase
from uuid import uuid4

from ledger.domain.models import (
    Account,
    AccountType,
    Entry,
    EntryType,
    Transaction,
    ValidationError,
)


class LedgerDomainTests(TestCase):
    def setUp(self) -> None:
        self.asset = Account(uuid4(), " Cash ", AccountType.ASSET)
        self.revenue = Account(uuid4(), "Sales", AccountType.REVENUE)

    def transaction(self, *entries: Entry, description: str = "Sale") -> Transaction:
        return Transaction(uuid4(), datetime(2024, 1, 15), description, entries)

    def test_multi_line_transaction_uses_exact_decimal_arithmetic(self) -> None:
        debit = Entry(self.asset.id, EntryType.DEBIT, Decimal("0.30"))
        credits = [
            Entry(self.revenue.id, EntryType.CREDIT, Decimal("0.10")),
            Entry(self.revenue.id, EntryType.CREDIT, Decimal("0.20")),
        ]
        with localcontext() as context:
            context.prec = 1
            transaction = self.transaction(debit, *credits)
        self.assertEqual(transaction.entries, (debit, *credits))
        self.assertEqual(transaction.date, datetime(2024, 1, 15, tzinfo=timezone.utc))

    def test_aware_dates_normalize_to_utc(self) -> None:
        debit = Entry(self.asset.id, EntryType.DEBIT, Decimal("10"))
        credit = Entry(self.revenue.id, EntryType.CREDIT, Decimal("10"))
        date = datetime(2024, 1, 15, 10, tzinfo=timezone(timedelta(hours=4)))
        transaction = Transaction(uuid4(), date, "Sale", (debit, credit))
        self.assertEqual(transaction.date.isoformat(), "2024-01-15T06:00:00+00:00")

    def test_invalid_transaction_shapes_and_totals(self) -> None:
        debit = Entry(self.asset.id, EntryType.DEBIT, Decimal("10"))
        credit = Entry(self.revenue.id, EntryType.CREDIT, Decimal("10.01"))
        for entries, message in [
            ((), "at least two"),
            ((debit,), "at least two"),
            ((credit, credit), "both debit and credit"),
            ((debit, credit), "must equal"),
        ]:
            with self.subTest(entries=entries), self.assertRaisesRegex(ValidationError, message):
                self.transaction(*entries)

    def test_invalid_amounts(self) -> None:
        for amount in ("0", "-1", "0.001", "NaN", "Infinity", "1e16", "9999999999999999.999"):
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                Entry(self.asset.id, EntryType.DEBIT, Decimal(amount))

    def test_amount_validation_is_independent_of_decimal_rounding_traps(self) -> None:
        with localcontext() as context:
            context.traps[Inexact] = True
            context.traps[Rounded] = True
            entry = Entry(self.asset.id, EntryType.DEBIT, Decimal("1.230"))
            self.assertEqual(str(entry.amount), "1.23")
            with self.assertRaisesRegex(ValidationError, "at most two decimal places"):
                Entry(self.asset.id, EntryType.DEBIT, Decimal("1.231"))

    def test_transaction_requires_validated_entries(self) -> None:
        # These total equally but bypass the Entry constructor's amount invariant.
        debit = SimpleNamespace(
            account_id=self.asset.id, type=EntryType.DEBIT, amount=Decimal("-10")
        )
        credit = SimpleNamespace(
            account_id=self.revenue.id, type=EntryType.CREDIT, amount=Decimal("-10")
        )
        with self.assertRaisesRegex(ValidationError, "validated entries"):
            self.transaction(debit, credit)  # type: ignore[arg-type]

    def test_blank_text_is_rejected_and_names_are_trimmed(self) -> None:
        self.assertEqual(self.asset.name, "Cash")
        with self.assertRaisesRegex(ValidationError, "Name"):
            Account(uuid4(), " \t ", AccountType.ASSET)
        with self.assertRaisesRegex(ValidationError, "Description"):
            self.transaction(description=" \n ")

    def test_each_account_type_has_correct_normal_balance(self) -> None:
        for account_type, expected in [
            (AccountType.ASSET, "7.75"),
            (AccountType.EXPENSE, "7.75"),
            (AccountType.LIABILITY, "-7.75"),
            (AccountType.REVENUE, "-7.75"),
        ]:
            with self.subTest(account_type=account_type):
                account = Account(uuid4(), "Example", account_type)
                self.assertEqual(
                    account.balance(Decimal("10.25"), Decimal("2.50")), Decimal(expected)
                )
                self.assertEqual(str(account.balance(Decimal(0), Decimal(0))), "0.00")

    def test_text_rejects_unpaired_unicode_surrogates(self) -> None:
        with self.assertRaisesRegex(ValidationError, "Name must be valid Unicode"):
            Account(uuid4(), "\ud800", AccountType.ASSET)
        with self.assertRaisesRegex(ValidationError, "Description must be valid Unicode"):
            self.transaction(description="Sale\udfff")

    def test_large_balance_is_exact(self) -> None:
        credits = Decimal("999999999999999999999999999999999.99")
        balance = self.revenue.balance(Decimal("0.01"), credits)
        self.assertEqual(balance, Decimal("999999999999999999999999999999999.98"))

    def test_balance_preserves_cents_with_scientific_notation_totals(self) -> None:
        with localcontext() as context:
            context.prec = 1
            balance = self.asset.balance(Decimal("1E+16"), Decimal("0.01"))
        self.assertEqual(balance, Decimal("9999999999999999.99"))
