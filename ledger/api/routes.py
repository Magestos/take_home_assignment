import json
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.routing import APIRoute

from ledger.api.schemas import (
    AccountCreate,
    AccountResponse,
    TransactionCreate,
    TransactionResponse,
)
from ledger.application.service import AccountBalance, LedgerService
from ledger.domain.models import Entry, Transaction


class DecimalRequest(Request):
    async def json(self) -> Any:
        if not hasattr(self, "_json"):
            self._json = json.loads(await self.body(), parse_float=Decimal)
        return self._json


class DecimalRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            return await handler(DecimalRequest(request.scope, request.receive))

        return handle


router = APIRouter(prefix="/api", route_class=DecimalRoute)


def get_service(request: Request) -> LedgerService:
    return request.app.state.ledger_service


Service = Annotated[LedgerService, Depends(get_service)]

# An explicit 4XX range suppresses FastAPI's generated 422 response.
VALIDATION_RESPONSES = {
    "4XX": {"description": "Client error"},
    400: {"description": "Validation error"},
}


@router.post(
    "/accounts", response_model=AccountResponse, status_code=201, responses=VALIDATION_RESPONSES
)
def create_account(payload: AccountCreate, service: Service) -> AccountBalance:
    return service.create_account(payload.name, payload.type)


@router.get("/accounts", response_model=list[AccountResponse])
def list_accounts(service: Service) -> list[AccountBalance]:
    return service.accounts()


@router.get(
    "/accounts/{account_id}", response_model=AccountResponse, responses=VALIDATION_RESPONSES
)
def get_account(account_id: UUID, service: Service) -> AccountBalance:
    return service.account(account_id)


@router.post(
    "/transactions",
    response_model=TransactionResponse,
    status_code=201,
    responses=VALIDATION_RESPONSES,
)
def create_transaction(payload: TransactionCreate, service: Service) -> Transaction:
    entries = tuple(Entry(item.account_id, item.type, item.amount) for item in payload.entries)
    return service.create_transaction(payload.description, payload.date, entries)


@router.get(
    "/transactions/{transaction_id}",
    response_model=TransactionResponse,
    responses=VALIDATION_RESPONSES,
)
def get_transaction(transaction_id: UUID, service: Service) -> Transaction:
    return service.transaction(transaction_id)


@router.get(
    "/accounts/{account_id}/transactions",
    response_model=list[TransactionResponse],
    responses=VALIDATION_RESPONSES,
)
def list_account_transactions(account_id: UUID, service: Service) -> list[Transaction]:
    return service.account_transactions(account_id)
