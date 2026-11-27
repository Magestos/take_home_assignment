"""Create the ledger tables."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "ASSET",
                "LIABILITY",
                "REVENUE",
                "EXPENSE",
                native_enum=False,
                create_constraint=True,
                name="ck_accounts_type",
            ),
            nullable=False,
        ),
        sa.UniqueConstraint("name", name="uq_accounts_name"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_accounts_name"),
    )
    op.create_table(
        "transactions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.CheckConstraint("length(btrim(description)) > 0", name="ck_transactions_description"),
    )
    op.create_table(
        "transaction_entries",
        sa.Column("transaction_id", sa.Uuid(), sa.ForeignKey("transactions.id"), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", name="fk_entries_account"),
            nullable=False,
        ),
        sa.Column(
            "type",
            sa.Enum(
                "DEBIT", "CREDIT", native_enum=False, create_constraint=True, name="ck_entries_type"
            ),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.CheckConstraint("amount > 0 AND amount < 10000000000000000", name="ck_entries_amount"),
        sa.CheckConstraint("position >= 0", name="ck_entries_position"),
    )
    op.create_index("ix_transaction_entries_account_id", "transaction_entries", ["account_id"])


def downgrade() -> None:
    op.drop_table("transaction_entries")
    op.drop_table("transactions")
    op.drop_table("accounts")
