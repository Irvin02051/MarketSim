"""Authenticated, explicitly confirmed paper orders and user-scoped history."""

import asyncio
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    field_serializer,
    field_validator,
    model_validator,
)

from app import order_database as db
from app.auth import VerifiedContext, auth_error, require_context
from app.market_data import QuoteError

DEADLINE = 20
PAGE_SIZE = 25
NY = ZoneInfo('America/New_York')
UNKNOWN = 'Confirmation outcome uncertain. Check this preview’s status before taking any further action.'
UNAVAILABLE = 'Paper trading unavailable.'
Context = Annotated[VerifiedContext, Depends(require_context)]
Symbol = Annotated[str, Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9.\-^/]{0,31}$')]
Money = Annotated[str, Field(pattern=r'^(0|[1-9][0-9]{0,15})\.[0-9]{2}$')]
Quantity = Annotated[int, Field(strict=True, ge=1, le=10000)]


def iso_timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
        r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})',
        value,
    ):
        raise ValueError
    return value


Timestamp = Annotated[AwareDatetime, BeforeValidator(iso_timestamp)]


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra='forbid')


class PreviewInput(StrictRecord):
    selection_ref: str = Field(pattern='^[0-9a-f]{32}$')
    symbol: Symbol
    side: Literal['buy', 'sell']
    quantity: Quantity


def expiry(day, fetched, created):
    latest = created.astimezone(NY).date()
    if (
        not 0 <= (latest - day).days <= 4
        or day > fetched.astimezone(NY).date()
        or not timedelta() <= created - fetched < timedelta(hours=6)
    ):
        raise ValueError
    return min(
        created + timedelta(seconds=120),
        fetched + timedelta(hours=6),
        datetime.combine(day + timedelta(days=5), time.min, NY),
    )


class Terms(StrictRecord):
    preview_id: UUID
    symbol: Symbol
    side: Literal['buy', 'sell']
    quantity: Quantity
    unit_price: str = Field(pattern=r'^(0|[1-9][0-9]{0,11})\.[0-9]{8}$')
    total: Money
    fees: Literal['0.00']
    trading_date: date
    fetched_at: Timestamp
    currency: Literal['USD']
    source: Literal['alpha_vantage']
    data_kind: Literal['end_of_day']

    @field_validator('trading_date', mode='before')
    @classmethod
    def iso_day(cls, value):
        if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            raise ValueError
        return value

    @model_validator(mode='after')
    def arithmetic(self):
        gross = (Decimal(self.unit_price) * self.quantity).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        if gross <= 0 or gross != Decimal(self.total):
            raise ValueError
        return self


class Order(Terms):
    instrument_type: Literal['Equity']
    region: Literal['United States']
    status: Literal['pending', 'executed', 'expired', 'insufficient_cash', 'insufficient_shares', 'overflow']
    created_at: Timestamp
    expires_at: Timestamp
    executed_at: Timestamp | None
    cash_after: Money | None

    @model_validator(mode='after')
    def decision(self):
        if self.expires_at != expiry(self.trading_date, self.fetched_at, self.created_at):
            raise ValueError
        if self.status == 'executed':
            if (
                self.cash_after is None
                or self.executed_at is None
                or not self.created_at <= self.executed_at < self.expires_at
            ):
                raise ValueError
        elif self.cash_after is not None or self.executed_at is not None:
            raise ValueError
        return self


class Trade(Terms):
    executed_at: Timestamp
    cash_after: Money

    @model_validator(mode='after')
    def valid_timing(self):
        expiry(self.trading_date, self.fetched_at, self.executed_at)
        return self


class Holding(StrictRecord):
    symbol: Symbol
    quantity: int = Field(strict=True, ge=1, le=2**63 - 1)
    updated_at: Timestamp

    @field_serializer('quantity')
    def exact_quantity(self, value: int) -> str:
        return str(value)


class HoldingsPage(StrictRecord):
    items: list[Holding]
    next_cursor: str | None


class TradesPage(StrictRecord):
    items: list[Trade]
    next_cursor: str | None


class OrderRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            try:
                if os.getenv('PAPER_TRADING_ENABLED') != 'true':
                    raise HTTPException(503, UNAVAILABLE)
                response = await asyncio.wait_for(handler(request), DEADLINE)
            except RequestValidationError:
                response = JSONResponse({'detail': 'Invalid paper order request.'}, status_code=422)
            except HTTPException as error:
                response = JSONResponse(
                    {'detail': error.detail}, status_code=error.status_code, headers=error.headers
                )
            except QuoteError as error:
                response = JSONResponse({'detail': error.detail}, status_code=error.status)
            except Exception:  # noqa: BLE001 - contain all driver errors at the HTTP boundary
                detail = UNKNOWN if getattr(request.state, 'confirming', False) else UNAVAILABLE
                response = JSONResponse({'detail': detail}, status_code=503)
            response.headers['Cache-Control'] = 'no-store'
            return response

        return bounded


router = APIRouter(route_class=OrderRoute)


def pool(request):
    if request.query_params:
        raise HTTPException(422, 'Unexpected query parameters.')
    if request.app.state.order_pool is None:
        raise HTTPException(503, UNAVAILABLE)
    return request.app.state.order_pool


@router.post('/api/paper-orders/preview')
async def preview(body: PreviewInput, request: Request, context: Context) -> Order:
    connection_pool = pool(request)
    state = request.app.state
    if not state.discovered_quotes_enabled:
        raise HTTPException(503, UNAVAILABLE)
    if (await state.paper_accounts.access(context, False)).account is None:
        raise HTTPException(409, 'Create a paper account first.')
    selection = state.stock_search.resolve(body.selection_ref, body.symbol)
    quote = await state.market_data.get_discovered_quote(selection)
    price = quote.execution_price
    try:
        if (
            (quote.symbol, quote.source, quote.data_kind, quote.currency)
            != (body.symbol, 'alpha_vantage', 'end_of_day', 'USD')
            or not isinstance(price, Decimal)
            or not price.is_finite()
            or not 0 < price < 10**12
            or price.as_tuple().exponent < -8
            or price * body.quantity < Decimal('0.005')
        ):
            raise ValueError
        expiry(quote.latest_trading_day, quote.fetched_at, datetime.now(timezone.utc))
    except ValueError:
        raise HTTPException(502, 'Quote unsuitable for a paper order.') from None

    raw = await db.execute(
        connection_pool,
        db.PREVIEW,
        context.user_id,
        body.symbol,
        body.side,
        Decimal(body.quantity),
        price,
        quote.latest_trading_day,
        quote.fetched_at,
    )
    order = Order.model_validate_json(raw)
    if (
        order.status != 'pending'
        or order.symbol != body.symbol
        or order.side != body.side
        or order.quantity != body.quantity
        or Decimal(order.unit_price) != price
        or order.trading_date != quote.latest_trading_day
        or order.fetched_at != quote.fetched_at
    ):
        raise HTTPException(503, UNAVAILABLE)
    return order


@router.post('/api/paper-orders/{preview_id}/confirm')
@router.get('/api/paper-orders/{preview_id}')
async def order_result(preview_id: UUID, request: Request, context: Context) -> Order:
    connection_pool = pool(request)
    if await request.body():
        raise HTTPException(422, 'No order parameters accepted.')
    request.state.confirming = request.method == 'POST'
    statement = db.CONFIRM if request.state.confirming else db.STATUS
    raw = await db.execute(connection_pool, statement, context.user_id, preview_id)
    if TypeAdapter(dict).validate_json(raw) == {'status': 'not_found'}:
        raise HTTPException(404, 'Preview not found.')
    order = Order.model_validate_json(raw)
    if order.preview_id != preview_id or (request.state.confirming and order.status == 'pending'):
        raise ValueError
    return order


def cursor_args(cursor, trades):
    if cursor is None:
        return {}, None
    try:
        if not trades:
            return {'after_symbol': TypeAdapter(Symbol).validate_python(cursor)}, cursor
        stamp, identifier = cursor.split('|')
        when = TypeAdapter(Timestamp).validate_python(stamp)
        ticket = UUID(identifier)
        if cursor != f'{when.isoformat()}|{ticket}':
            raise ValueError
        return {'before_time': stamp, 'before_id': identifier}, (when, ticket)
    except ValueError:
        raise HTTPException(422, 'Invalid page cursor.') from None


def money_text(value, places):
    if type(value) not in (int, Decimal) or not 0 <= value < 10**16:
        raise ValueError
    text = format(Decimal(value), f'.{places}f')
    if Decimal(text) != value:
        raise ValueError
    return text


async def page(request, context, *, trades):
    params = request.query_params
    if set(params) - {'cursor'} or len(params.getlist('cursor')) > 1 or await request.body():
        raise HTTPException(422, 'Supply only one optional cursor.')
    args, previous = cursor_args(params.get('cursor'), trades)
    accounts = request.app.state.paper_accounts
    if not accounts.config:
        raise HTTPException(503, UNAVAILABLE)
    root, key = accounts.config
    rpc = 'paper_trades_page' if trades else 'paper_holdings_page'
    response = await accounts.client.post(
        f'{root}/rest/v1/rpc/{rpc}',
        json=args,
        headers={
            'apikey': key,
            'Authorization': f'Bearer {context.token.get_secret_value()}',
        },
        params={
            'limit': PAGE_SIZE + 1,
            'order': 'executed_at.desc,preview_id.desc' if trades else 'symbol.asc',
        },
    )
    if response.status_code == 401:
        raise auth_error(401)
    if response.status_code == 403:
        raise HTTPException(403, 'Paper trading access denied.')
    if response.status_code != 200:
        raise HTTPException(503, UNAVAILABLE)
    rows = response.json(parse_float=Decimal)
    if not isinstance(rows, list) or len(rows) > PAGE_SIZE + 1:
        raise ValueError
    items = []
    for row in rows:
        if row.pop('user_id') != str(context.user_id):
            raise ValueError
        if trades:
            for field in ('unit_price', 'total', 'fees', 'cash_after'):
                row[field] = money_text(row[field], 8 if field == 'unit_price' else 2)
            item = Trade.model_validate(row)
            position = (item.executed_at, item.preview_id)
            if previous is not None and position >= previous:
                raise ValueError
        else:
            item = Holding.model_validate(row)
            position = item.symbol
            if previous is not None and position <= previous:
                raise ValueError
        previous = position
        items.append(item)
    cursor = None
    if len(items) > PAGE_SIZE:
        items.pop()
        last = items[-1]
        cursor = f'{last.executed_at.isoformat()}|{last.preview_id}' if trades else last.symbol
    return {'items': items, 'next_cursor': cursor}


@router.get('/api/paper-holdings')
async def holdings(request: Request, context: Context) -> HoldingsPage:
    return HoldingsPage(**await page(request, context, trades=False))


@router.get('/api/paper-trades')
async def trades(request: Request, context: Context) -> TradesPage:
    return TradesPage(**await page(request, context, trades=True))
