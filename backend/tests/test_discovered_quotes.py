"""Synthetic quote/search fixtures only; no captured provider responses."""
import asyncio
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_market_data import NOW, payload
from test_stock_search import body, row

from app.main import app
from app.market_data import (
    TTL,
    DiscoveredQuote,
    MarketData,
    ProviderBudget,
    Quote,
    QuoteError,
)
from app.stock_search import SearchMatch


def selection(symbol='NEW.A'):
    return SearchMatch(symbol=symbol, name='Synthetic', instrument_type='Equity',
                       region='United States', currency='USD', match_score='1',
                       market_open='09:30', market_close='16:00', provider_timezone='UTC-05')


class EndpointTests(unittest.TestCase):
    def test_default_disabled_and_missing_configuration(self):
        for flag in [None, 'TRUE', 'true']:
            env = {'MARKET_DATA_PROVIDER': 'demo', 'RESEARCH_ENABLED': 'false'}
            if flag is not None:
                env['DISCOVERED_QUOTES_ENABLED'] = flag
            with patch.dict('os.environ', env, clear=True), patch(
                'httpx.AsyncHTTPTransport.handle_async_request', side_effect=AssertionError('No network')
            ), TestClient(app) as client:
                response = client.get('/api/stocks/discovered/quote', params={'selection_ref': 'x', 'symbol': 'NEW'})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers['cache-control'], 'no-store')
                self.assertEqual(client.get('/api/stocks/AAPL/quote').status_code, 200)


    def test_eligibility_modes_cache_and_safe_failures(self):
        calls = []
        async def transport(transport, request):
            calls.append(request)
            if request.url.params['function'] == 'SYMBOL_SEARCH':
                return httpx.Response(200, content=body(row('NEW.A')))
            return httpx.Response(200, json=payload(request.url.params['symbol']))
        with patch.dict('os.environ', {'STOCK_SEARCH_ENABLED': 'true', 'DISCOVERED_QUOTES_ENABLED': 'true',
                                      'MARKET_DATA_PROVIDER': 'demo', 'RESEARCH_ENABLED': 'false',
                                      'ALPHA_VANTAGE_API_KEY': 'sentinel'}, clear=True), patch(
                'httpx.AsyncHTTPTransport.handle_async_request', transport), TestClient(app) as client:
            ref = client.get('/api/stocks/search', params={'q': 'Synthetic'}).json()['selection_ref']
            params = {'selection_ref': ref, 'symbol': 'NEW.A'}
            url = '/api/stocks/discovered/quote'
            first = client.get(url, params=params)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.headers['cache-control'], 'no-store')
            result = first.json()
            self.assertEqual((result['source'], result['data_kind']), ('alpha_vantage', 'end_of_day'))
            again = client.get(url, params=params).json()
            self.assertTrue(again['cache_hit'])
            self.assertEqual(again['fetched_at'], result['fetched_at'])
            self.assertEqual(client.get('/api/stocks/AAPL/quote').json()['source'], 'demo')
            for change, status in [({'selection_ref': 'forged'}, 409), ({'symbol': 'OTHER'}, 409),
                                   ({'currency': 'USD'}, 422)]:
                self.assertEqual(client.get(url, params=params | change).status_code, status)
            self.assertEqual(client.get(url, params=list(params.items()) + [('symbol', 'NEW.A')]).status_code, 422)
            app.state.stock_search.clock = lambda: float('inf')
            self.assertEqual(client.get(url, params=params).status_code, 409)
            app.state.stock_search.cache.clear()
            self.assertEqual(client.get(url, params=params).status_code, 409)
            app.state.discovered_quotes_enabled = False
            self.assertEqual(client.get(url, params=params).status_code, 503)
            self.assertEqual(len(calls), 2)


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 0
        self.calls = []
        self.handler = lambda req: httpx.Response(200, json=payload(req.url.params['symbol']))
        async def transport(req):
            self.calls.append(req)
            result = self.handler(req)
            return await result if asyncio.iscoroutine(result) else result
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        self.budget = ProviderBudget(lambda: self.now)
        self.service = MarketData(self.client, provider='demo', api_key='sentinel', budget=self.budget,
                                  clock=lambda: self.now, utcnow=lambda: NOW)

    async def asyncTearDown(self):
        await self.service.close()
        await self.client.aclose()

    async def test_mode_separation_shared_cache_expiry_and_eviction(self):
        demo = await self.service.get_quote('AAPL')
        real = await self.service.get_discovered_quote(selection('AAPL'))
        self.assertNotEqual(demo.source, real.source)
        self.service.provider = 'alpha_vantage'
        original = await self.service.get_quote('AAPL')
        self.assertTrue(original.cache_hit)
        self.assertEqual(original.fetched_at, real.fetched_at)
        self.assertEqual(len(self.calls), 1)
        self.now = TTL
        self.assertFalse((await self.service.get_quote('AAPL')).cache_hit)
        for i in range(33):
            self.now += 86401
            await self.service.get_discovered_quote(selection(f'S{i}'))
        self.assertEqual(len(self.service.cache), 32)
        self.assertNotIn(('alpha_vantage', 'AAPL'), self.service.cache)

    async def test_coalescing_capacity_cancel_and_shutdown(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def handler(req):
            entered.set()
            await release.wait()
            return httpx.Response(200, json=payload(req.url.params['symbol']))
        self.handler = handler
        first = asyncio.create_task(self.service.get_discovered_quote(selection()))
        await entered.wait()
        duplicate = asyncio.create_task(self.service.get_discovered_quote(selection()))
        others = [asyncio.create_task(self.service.get_discovered_quote(selection(s))) for s in ['B', 'C']]
        await asyncio.sleep(0)
        with self.assertRaises(QuoteError) as busy:
            await self.service.get_discovered_quote(selection('D'))
        self.assertEqual(busy.exception.status, 503)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        release.set()
        await asyncio.gather(duplicate, *others)
        self.assertEqual(len(self.calls), 3)
        release.clear()
        pending = asyncio.create_task(self.service.get_discovered_quote(selection('D')))
        await asyncio.sleep(0)
        await self.service.close()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        self.assertEqual(self.service.cache, {})
        self.assertEqual(self.service.inflight, {})

    async def test_failures_count_no_fallback_provenance_and_punctuation(self):
        result = await self.service.get_discovered_quote(selection('NEW/A'))
        self.assertEqual(self.calls[-1].url.params['symbol'], 'NEW/A')
        with self.assertRaises(ValidationError):
            Quote.model_validate(result.model_dump())
        with self.assertRaises(ValidationError):
            DiscoveredQuote.model_validate(result.model_dump() | {'source': 'demo'})
        self.handler = lambda req: httpx.Response(200, json=payload('WRONG'))
        with self.assertRaises(QuoteError) as wrong:
            await self.service.get_discovered_quote(selection('OTHER'))
        self.assertEqual(wrong.exception.status, 502)
        self.assertNotIn('sentinel', wrong.exception.detail)
        self.assertEqual(len(self.budget.attempts), 2)
        self.budget.attempts.extend([self.now] * 18)
        with self.assertRaises(QuoteError) as exhausted:
            await self.service.get_discovered_quote(selection('OTHER'))
        self.assertEqual(exhausted.exception.status, 429)
        self.assertTrue((await self.service.get_discovered_quote(selection('NEW/A'))).cache_hit)
        self.service.api_key = ''
        with self.assertRaises(QuoteError) as missing:
            await self.service.get_discovered_quote(selection('OTHER'))
        self.assertEqual(missing.exception.status, 503)
