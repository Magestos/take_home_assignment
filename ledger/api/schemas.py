from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ledger.domain.models import AccountType, EntryType


class AccountCreate(BaseModel):
    name: str
    type: AccountType


class AccountResponse(AccountCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    balance: Decimal


class EntryRequest(BaseModel):
    account_id: UUID = Field(alias="accountId")
    type: EntryType
    amount: Decimal


class EntryResponse(EntryRequest):
    model_config = ConfigDict(from_attributes=True)

    account_id: UUID = Field(serialization_alias="accountId")


class TransactionCreate(BaseModel):
    description: str
    date: datetime
    entries: list[EntryRequest]


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    description: str
    date: datetime
    entries: tuple[EntryResponse, ...]
