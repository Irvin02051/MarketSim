"""Synthetic transport fixtures. No database or external services required."""

import asyncio
import json
import os
import ssl
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import asyncpg
import httpx
from fastapi.testclient import TestClient
from test_market_data import payload
from test_paper_account import ROW
from test_stock_search import body, row
from test_watchlist import KEY, OTHER, STAMP, URL, USER

from app import order_database as db
from app.main import app
from app.paper_orders import NY

ROOT = '/api/paper-orders/'
PREVIEW = ROOT + 'preview'
TICKET = str(uuid4())
STATUS = ROOT + TICKET
CONFIRM = STATUS + '/confirm'
HEADERS = {'Authorization': 'Bearer SYNTHETIC'}
ENV = {
    'SUPABASE_URL': URL,
    'SUPABASE_PUBLISHABLE_KEY': KEY,
    'STOCK_SEARCH_ENABLED': 'true',
    'DISCOVERED_QUOTES_ENABLED': 'true',
    'ALPHA_VANTAGE_API_KEY': 'SENTINEL',
    'PAPER_TRADING_ENABLED': 'true',
}
SYMBOL = 'New/A'


def fixture(status='executed'):
    now = datetime.now(timezone.utc)
    return {
        'preview_id': TICKET,
        'symbol': SYMBOL,
        'side': 'buy',
        'quantity': 3,
        'unit_price': '205.00500000',
        'total': '615.02',
        'fees': '0.00',
        'trading_date': now.astimezone(NY).date().isoformat(),
        'fetched_at': now.isoformat(),
        'created_at': now.isoformat(),
        'expires_at': (now + timedelta(seconds=120)).isoformat(),
        'region': 'United States',
        'instrument_type': 'Equity',
        'currency': 'USD',
        'source': 'alpha_vantage',
        'data_kind': 'end_of_day',
        'status': status,
        'executed_at': now.isoformat() if status == 'executed' else None,
        'cash_after': '99384.98' if status == 'executed' else None,
    }


class Transport:
    def __init__(self):
        self.owner = USER
        self.calls = []
        self.account = True
        self.price = '205.00500000'
        self.rows = []
        self.page_bytes = None
        self.day = datetime.now(NY).date()
        self.provider_error = None

    async def respond(self, request):
        path = request.url.path
        self.calls.append(request)
        if path == '/auth/v1/user':
            return httpx.Response(200, json={'id': self.owner})
        if path == '/rest/v1/paper_accounts':
            account = ROW | {
                'user_id': self.owner,
                'paper_opening_funding': ROW['paper_opening_funding'] | {'user_id': self.owner},
            }
            return httpx.Response(200, json=[account] if self.account else [])
        if path.startswith('/rest/v1/rpc/paper_'):
            if self.page_bytes is not None:
                return httpx.Response(200, content=self.page_bytes)
            return httpx.Response(200, json=self.rows)
        if request.url.params['function'] == 'SYMBOL_SEARCH':
            return httpx.Response(200, content=body(row(SYMBOL)))
        if self.provider_error:
            return self.provider_error
        data = payload(SYMBOL)
        data['Global Quote'].update({'05. price': self.price, '07. latest trading day': self.day.isoformat()})
        return httpx.Response(200, json=data)


def discover(client):
    result = client.get('/api/stocks/search', params={'q': 'synthetic'}).json()
    return {'selection_ref': result['selection_ref'], 'symbol': SYMBOL, 'side': 'buy', 'quantity': 3}


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()

        async def respond(_, request):
            return await self.transport.respond(request)

        for ctx in [
            patch.dict(os.environ, ENV, clear=True),
            patch('httpx.AsyncHTTPTransport.handle_async_request', respond),
        ]:
            ctx.start()
            self.addCleanup(ctx.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.assertIsNone(app.state.order_pool)
        self.pool = app.state.order_pool = object()
        self.order = fixture()
        mock = patch('app.order_database.execute', return_value=json.dumps(self.order))
        self.execute = mock.start()
        self.addCleanup(mock.stop)
        self.input = discover(self.client)
        self.transport.calls.clear()

    def call(self, path, expected=200, **kwargs):
        method = 'POST' if path in (PREVIEW, CONFIRM) else 'GET'
        if path == PREVIEW:
            kwargs.setdefault('json', self.input)
        result = self.client.request(method, path, headers=kwargs.pop('headers', HEADERS), **kwargs)
        self.assertEqual(result.headers['cache-control'], 'no-store')
        self.assertNotIn('SENTINEL', result.text)
        self.assertEqual(result.status_code, expected, result.text)
        return result.json()

    def test_auth_disabled_and_configuration(self):
        for path in [PREVIEW, CONFIRM, STATUS, '/api/paper-holdings', '/api/paper-trades']:
            self.call(path, 401, headers={})
            with patch.dict(os.environ, {'PAPER_TRADING_ENABLED': 'TRUE'}):
                self.call(path, 503)
        self.assertFalse(self.transport.calls)
        app.state.order_pool = None
        self.call(PREVIEW, 503)
        self.call(CONFIRM, 503)
        self.execute.assert_not_called()
        self.assertEqual([r.url.path for r in self.transport.calls], ['/auth/v1/user'] * 2)

    def test_invalid_input_and_preconditions(self):
        for change in [{'quantity': q} for q in [True, 0, -1, 10001, 1.5, '1']] + [
            {'side': 'short'},
            {'user_id': OTHER},
            {'price': 1},
            {'symbol': 'SENTINEL!'},
        ]:
            self.call(PREVIEW, 422, json=self.input | change)
        self.call(PREVIEW, 422, params={'owner': OTHER})
        self.call(CONFIRM, 422, json={'price': 1})
        self.call(CONFIRM, 422, params={'quantity': 1})
        self.call(ROOT + 'SENTINEL', 422)
        self.call(PREVIEW, 409, json=self.input | {'symbol': SYMBOL.upper()})
        self.call(PREVIEW, 409, json=self.input | {'selection_ref': 'f' * 32})
        self.transport.account = False
        self.call(PREVIEW, 409)
        self.transport.account = True
        app.state.stock_search.clock = lambda: float('inf')
        self.call(PREVIEW, 409)
        self.assertFalse(any(r.url.path == '/query' for r in self.transport.calls))
        self.execute.assert_not_called()

    def test_exact_decimal_shared_cache_and_binding(self):
        def result(pool, statement, actor, symbol, side, quantity, price, day, fetched):
            self.assertEqual(
                (pool, statement, actor, symbol, side), (self.pool, db.PREVIEW, UUID(USER), SYMBOL, 'buy')
            )
            self.assertIsInstance(price, Decimal)
            self.assertEqual(price.as_tuple(), Decimal(self.transport.price).as_tuple())
            self.assertEqual(quantity, 3)
            return json.dumps(fixture('pending') | {'fetched_at': fetched.isoformat()})

        self.execute.side_effect = result
        public = self.client.get(
            '/api/stocks/discovered/quote', params={k: self.input[k] for k in ('selection_ref', 'symbol')}
        ).json()
        self.assertIsInstance(public['price'], float)
        self.assertNotIn('execution_price', public)
        pending = self.call(PREVIEW)
        self.assertEqual(pending['total'], '615.02')
        self.assertEqual(pending['fetched_at'], public['fetched_at'])
        self.assertEqual(sum(r.url.path == '/query' for r in self.transport.calls), 1)
        self.execute.side_effect = None
        self.execute.return_value = json.dumps(fixture('pending') | {'symbol': 'OTHER'})
        self.call(PREVIEW, 503)

    def test_unsafe_or_stale_quote(self):
        self.transport.price = '205.123456789'
        self.call(PREVIEW, 502)
        app.state.market_data.cache.clear()
        self.transport.price = '205'
        self.transport.day -= timedelta(days=5)
        self.call(PREVIEW, 502)
        self.transport.day += timedelta(days=5)
        app.state.market_data.cache.clear()
        app.state.market_data.utcnow = lambda: datetime.now(timezone.utc) + timedelta(hours=1)
        self.call(PREVIEW, 502)
        self.execute.assert_not_called()

    def test_confirm_deadline_cancels_once_and_directs_to_status(self):
        async def stall(*args):
            await asyncio.sleep(2)

        self.execute.side_effect = stall
        with patch('app.paper_orders.DEADLINE', 0.1):
            self.assertIn('status', self.call(CONFIRM, 503)['detail'])
        self.execute.assert_awaited_once()

    def test_status_lock_timeout_is_unavailable_then_original_receipt_can_be_read(self):
        self.execute.side_effect = [asyncpg.LockNotAvailableError('SENTINEL'), json.dumps(self.order)]
        self.assertEqual(self.call(STATUS, 503), {'detail': 'Paper trading unavailable.'})
        self.execute.assert_awaited_once_with(self.pool, db.STATUS, UUID(USER), UUID(TICKET))
        self.assertEqual(self.call(STATUS)['status'], 'executed')
        self.assertEqual(self.execute.await_count, 2)

    def test_quote_precision_beyond_float_roundtrip(self):
        data = payload(SYMBOL)
        data['Global Quote'].update(
            {
                '03. high': '999999999999',
                '05. price': '987654321012.12345678',
                '07. latest trading day': self.transport.day.isoformat(),
            }
        )
        self.transport.provider_error = httpx.Response(200, json=data)
        self.execute.side_effect = TimeoutError()
        self.call(PREVIEW, 503)
        self.assertEqual(self.execute.await_args.args[6], Decimal('987654321012.12345678'))

    def test_provider_failure_no_retry(self):
        for status in (429, 502):
            self.transport.provider_error = httpx.Response(status, text='SENTINEL')
            self.call(PREVIEW, status)
        self.assertEqual(sum(r.url.path == '/query' for r in self.transport.calls), 2)
        self.execute.assert_not_called()

    def test_repeat_status_terminal_and_owner_binding(self):
        first = self.call(CONFIRM)
        self.assertEqual(first, self.call(CONFIRM))
        self.assertEqual(first, self.call(STATUS))
        self.execute.assert_awaited_with(self.pool, db.STATUS, UUID(USER), UUID(TICKET))
        for status in ['expired', 'insufficient_shares', 'insufficient_cash', 'overflow']:
            self.execute.return_value = json.dumps(fixture(status))
            self.assertEqual(self.call(CONFIRM)['status'], status)
        self.transport.owner = OTHER
        self.execute.return_value = '{"status":"not_found"}'
        self.assertEqual(self.call(STATUS, 404), self.call(CONFIRM, 404))
        self.execute.assert_awaited_with(self.pool, db.CONFIRM, UUID(OTHER), UUID(TICKET))
        self.assertEqual([r.url.path for r in self.transport.calls], ['/auth/v1/user'] * 9)

    def test_commit_uncertainty_and_invalid_receipts(self):
        for change in [
            {'total': '3.33'},
            {'unit_price': 205.005},
            {'status': 'pending'},
            {'preview_id': str(uuid4())},
            {'cash_after': '-1.00'},
            {'source': 'demo'},
            {'trading_date': '12345678'},
            {'executed_at': '1970-01-01T00:00:00Z'},
        ]:
            self.execute.return_value = json.dumps(self.order | change)
            self.assertIn('uncertain', self.call(CONFIRM, 503)['detail'])
        for error in (TimeoutError('SENTINEL'), ConnectionError('SENTINEL')):
            self.execute.side_effect = error
            self.assertIn('uncertain', self.call(CONFIRM, 503)['detail'])
        self.assertEqual(self.execute.await_count, 10)

    def test_holding_cursor_and_user_scoped_reads(self):
        path = '/api/paper-holdings'
        self.transport.rows = [
            {'user_id': USER, 'symbol': f'X/{i:02}', 'quantity': 2**63 - 1, 'updated_at': STAMP}
            for i in range(26)
        ]
        page = self.call(path)
        self.assertEqual(len(page['items']), 25)
        self.assertEqual(page['items'][0]['quantity'], str(2**63 - 1))
        self.assertEqual(page['next_cursor'], 'X/24')
        self.transport.rows = self.transport.rows[-1:]
        self.assertIsNone(self.call(path, params={'cursor': 'X/24'})['next_cursor'])
        req = self.transport.calls[-1]
        self.assertEqual(req.headers['authorization'], HEADERS['Authorization'])
        self.assertEqual(req.headers['apikey'], KEY)
        self.assertEqual(json.loads(req.content), {'after_symbol': 'X/24'})
        self.transport.rows[0]['user_id'] = OTHER
        self.call(path, 503)
        for params in [{'cursor': 'bad '}, {'owner': OTHER}, [('cursor', 'a'), ('cursor', 'b')]]:
            self.call(path, 422, params=params)
        self.execute.assert_not_called()

    def test_trade_cursor_and_precision(self):
        path = '/api/paper-trades'
        trade = {
            k: v
            for k, v in self.order.items()
            if k not in ('instrument_type', 'region', 'status', 'created_at', 'expires_at')
        }
        trade.update(user_id=USER, total=615.02, cash_after=9999999999999999, unit_price=205.005, fees=0)
        self.transport.rows = [trade | {'preview_id': str(UUID(int=i))} for i in range(26, 0, -1)]
        page = self.call(path)
        self.assertEqual(page['items'][0]['unit_price'], '205.00500000')
        self.assertEqual(page['items'][0]['cash_after'], '9999999999999999.00')
        self.assertNotIn('user_id', page['items'][0])
        self.transport.rows = self.transport.rows[-1:]
        self.assertIsNone(self.call(path, params={'cursor': page['next_cursor']})['next_cursor'])
        self.assertEqual(json.loads(self.transport.calls[-1].content)['before_id'], str(UUID(int=2)))
        self.transport.rows[0]['fees'] = True
        self.call(path, 503)
        self.call(path, 422, params={'cursor': 'bad'})
        self.assertFalse(any(r.url.path == '/query' for r in self.transport.calls))


class DatabaseTests(unittest.IsolatedAsyncioTestCase):
    def test_pooler_ca_extends_default_tls_context(self):
        env = ENV | {
            'PAPER_ORDER_DB_HOST': 'aws-0-us-east-1.pooler.supabase.com',
            'PAPER_ORDER_DB_PASSWORD': 'SENTINEL',
            'PAPER_ORDER_DB_CA_FILE': '/test/supabase-ca.crt',
        }
        context = ssl.create_default_context()
        flags = context.verify_flags
        with (
            patch.dict(os.environ, env, clear=True),
            patch('ssl.create_default_context', return_value=context) as default,
            patch.object(context, 'load_verify_locations') as load,
        ):
            settings = db.connection_settings()
        default.assert_called_once_with()
        load.assert_called_once_with(cafile=env['PAPER_ORDER_DB_CA_FILE'])
        self.assertIs(settings['ssl'], context)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(context.verify_flags, flags)
        self.assertEqual(settings['user'], 'marketsim_order_api.example')
        self.assertEqual(settings['port'], 5432)

    async def test_unloadable_ca_prevents_pool_creation(self):
        env = ENV | {'PAPER_ORDER_DB_HOST': 'db.example.supabase.co', 'PAPER_ORDER_DB_PASSWORD': 'SENTINEL'}
        with TemporaryDirectory() as directory, patch('asyncpg.create_pool') as create:
            invalid = Path(directory) / 'invalid.crt'
            invalid.write_text('not a certificate', encoding='ascii')
            for path in (Path(directory) / 'missing.crt', invalid):
                with self.subTest(file=path.name), patch.dict(
                    os.environ, env | {'PAPER_ORDER_DB_CA_FILE': str(path)}, clear=True
                ):
                    self.assertIsNone(db.connection_settings())
                    async with db.execution_pool() as pool:
                        self.assertIsNone(pool)
            create.assert_not_called()

    async def test_pool_configuration_tls_and_shutdown(self):
        env = ENV | {'PAPER_ORDER_DB_HOST': 'db.example.supabase.co', 'PAPER_ORDER_DB_PASSWORD': 'SENTINEL'}
        pool = AsyncMock()
        with (
            patch.dict(os.environ, env, clear=True),
            patch('asyncpg.create_pool', AsyncMock(return_value=pool)) as create,
        ):
            async with db.execution_pool() as actual:
                self.assertIs(actual, pool)
                options = create.call_args.kwargs
                self.assertTrue(options['ssl'].check_hostname)
                self.assertEqual(options['ssl'].verify_mode, ssl.CERT_REQUIRED)
                self.assertEqual((options['max_size'], options['min_size']), (3, 0))
            pool.close.assert_awaited_once()
            for host in ['127.0.0.1', 'db.other.supabase.co', 'example.invalid']:
                with patch.dict(os.environ, {'PAPER_ORDER_DB_HOST': host}):
                    self.assertIsNone(db.connection_settings())
            with patch.dict(os.environ, {'PAPER_ORDER_LOCAL_TEST': 'true'}):
                self.assertIsNone(db.connection_settings())
            create.side_effect = OSError('SENTINEL')
            async with db.execution_pool() as disabled:
                self.assertIsNone(disabled)

    async def test_cancellation_rolls_back_and_releases(self):
        from unittest.mock import MagicMock

        pool, connection = MagicMock(), MagicMock()
        acquire = pool.acquire.return_value
        acquire.__aenter__.return_value = connection
        transaction = connection.transaction.return_value
        connection.execute = AsyncMock()
        started = asyncio.Event()

        async def wait(*args):
            started.set()
            await asyncio.Event().wait()

        connection.fetchval = wait
        task = asyncio.create_task(db.execute(pool, db.CONFIRM, uuid4(), uuid4()))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        for ctx in (transaction, acquire):
            self.assertIs(ctx.__aexit__.await_args.args[0], asyncio.CancelledError)
