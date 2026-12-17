"""User-scoped virtual USD account. Only the database can initialize funds."""
import asyncio
import os
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, BaseModel, Field, field_serializer

from app.auth import VerifiedContext, auth_error, project_configuration, require_context

DEADLINE = 10.0
Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2, allow_inf_nan=False)]


class Funding(BaseModel):
    amount: Money
    created_at: AwareDatetime

    @field_serializer('amount')
    def serialize_amount(self, amount: Decimal) -> str:
        return format(amount, '.2f')


class Account(BaseModel):
    currency: Literal['USD'] = 'USD'
    cash: Money
    created_at: AwareDatetime
    opening_funding: Funding

    @field_serializer('cash')
    def serialize_cash(self, cash: Decimal) -> str:
        return format(cash, '.2f')


class AccountResult(BaseModel):
    account: Account | None


def unavailable():
    return HTTPException(503, 'Paper account unavailable. Refresh before attempting creation again.')


class AccountRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            try:
                response = await asyncio.wait_for(handler(request), DEADLINE)
            except asyncio.TimeoutError:
                response = JSONResponse({'detail': unavailable().detail}, status_code=503)
            except HTTPException as error:
                response = JSONResponse({'detail': error.detail}, status_code=error.status_code, headers=error.headers)
            response.headers['Cache-Control'] = 'no-store'
            return response

        return bounded


def parse_account(row, owner: UUID) -> Account:
    # Both primary keys are user_id: PostgREST embeds the one-to-one row as an object.
    funding = row['paper_opening_funding']
    for record, field in ((row, 'cash'), (funding, 'amount')):
        if (record['user_id'] != str(owner) or type(record[field]) not in (Decimal, int)
                or not isinstance(record['created_at'], str)):
            raise ValueError
    if funding['amount'] != Decimal('100000.00'):
        raise ValueError
    return Account(cash=row['cash'], created_at=row['created_at'],
                   opening_funding=Funding(amount=funding['amount'], created_at=funding['created_at']))


class PaperAccounts:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.config = project_configuration(os.getenv('SUPABASE_URL', ''), os.getenv('SUPABASE_PUBLISHABLE_KEY', ''))

    async def access(self, context: VerifiedContext, create: bool) -> AccountResult:
        if not self.config:
            raise unavailable()
        url, key = self.config
        root = url + '/rest/v1/'
        headers = {'apikey': key, 'Authorization': f'Bearer {context.token.get_secret_value()}'}

        def check(response, expected):
            if response.status_code == 401:
                raise auth_error(401)
            if response.status_code == 403:
                raise HTTPException(403, 'Paper account access denied.')
            if response.status_code not in expected:
                raise unavailable()

        try:
            if create:
                result = await self.client.post(root + 'rpc/initialize_paper_account', headers=headers, json={})
                check(result, (200, 204))
            result = await self.client.get(root + 'paper_accounts', headers=headers, params={
                'user_id': f'eq.{context.user_id}',
                'select': 'user_id,cash,created_at,paper_opening_funding(user_id,amount,created_at)',
            })
            check(result, (200,))
            rows = result.json(parse_float=Decimal)
            if rows == [] and not create:
                return AccountResult(account=None)
            if not isinstance(rows, list) or len(rows) != 1:
                raise unavailable()
            return AccountResult(account=parse_account(rows[0], context.user_id))
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ArithmeticError):
            raise unavailable() from None


router = APIRouter(route_class=AccountRoute)


@router.get('/api/paper-account', response_model=AccountResult)
@router.post('/api/paper-account', response_model=AccountResult)
async def paper_account(request: Request, context: Annotated[VerifiedContext, Depends(require_context)]):
    if request.query_params or await request.body():
        raise HTTPException(422, 'No account parameters accepted.')
    return await request.app.state.paper_accounts.access(context, request.method == 'POST')
