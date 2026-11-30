"""Mocked Data API and discovery; provider eligibility is not membership."""
import json
import unittest
from unittest.mock import patch

import test_watchlist as fixtures

from app.main import app
from app.market_data import QuoteError
from app.stock_search import SearchMatch


class DiscoveredWatchlistTests(unittest.TestCase):
    setUp = fixtures.WatchlistApiTests.setUp
    closed = fixtures.WatchlistApiTests.closed
    call = fixtures.WatchlistApiTests.call

    def test_pages_scope_cursor_and_punctuation_removal(self):
        self.upstream_body = [fixtures.row(f'S{i:03}') for i in range(101)]
        page = self.call().json()
        self.assertEqual(len(page['items']), 100)
        self.assertEqual(page['next_cursor'], 'S099')
        self.assertEqual(self.requests[-1].url.params['limit'], '101')
        self.upstream_body = [fixtures.row('S100'), fixtures.row('Z/A')]
        last = self.call(path='/api/watchlist?cursor=S099').json()
        self.assertIsNone(last['next_cursor'])
        self.assertEqual(self.requests[-1].url.params['symbol'], 'gt.S099')
        self.assertEqual(self.requests[-1].url.params['user_id'], 'eq.' + fixtures.USER)
        self.upstream_body = [fixtures.row('Z/A')]
        self.assertEqual(self.call('DELETE', '/api/watchlist?symbol=Z%2FA').status_code, 204)
        self.assertEqual(self.requests[-1].url.params['symbol'], 'eq.Z/A')
        self.upstream_body = []
        self.assertEqual(self.call('DELETE', '/api/watchlist?symbol=Z%2FA').status_code, 204)
        before = len(self.requests)
        for path in ['/api/watchlist?cursor=', '/api/watchlist?cursor=x,y', '/api/watchlist?cursor=A&cursor=B',
                     '/api/watchlist?user_id=x']:
            self.assertEqual(self.call(path=path).status_code, 422)
        self.assertEqual(len(self.requests), before)
        self.upstream_body = [fixtures.row(owner=fixtures.OTHER)]
        self.assertEqual(self.call(path='/api/watchlist?cursor=S099').status_code, 503)

    def test_discovered_save_ownership_and_expiry(self):
        selected = SearchMatch(symbol='NEW/A', name='Synthetic', instrument_type='Equity',
                               region='United States', currency='USD', match_score='1',
                               market_open='09:30', market_close='16:00', provider_timezone='UTC-05')
        body = {'symbol': 'NEW/A', 'selection_ref': 'synthetic-ref'}
        self.upstream_status, self.upstream_body = 201, [fixtures.row('NEW/A')]
        with patch.object(app.state.stock_search, 'resolve', return_value=selected) as resolve:
            result = self.call('POST', '/api/watchlist/discovered', json=body)
            self.assertEqual(result.status_code, 201)
            resolve.assert_called_once_with('synthetic-ref', 'NEW/A')
        self.assertEqual(json.loads(self.requests[-1].content), {'user_id': fixtures.USER, 'symbol': 'NEW/A'})
        before = len(self.requests)
        for reason in ['forged', 'expired', 'evicted']:
            with patch.object(app.state.stock_search, 'resolve', side_effect=QuoteError(409, 'Search again explicitly.')):
                self.assertEqual(self.call('POST', '/api/watchlist/discovered', json=body | {'selection_ref': reason}).status_code, 409)
        self.assertEqual(self.call('POST', '/api/watchlist/discovered', json=body | {'user_id': fixtures.OTHER}).status_code, 422)
        self.assertEqual(self.call('POST', '/api/watchlist/discovered', headers={}, json=body).status_code, 401)
        self.assertEqual(len(self.requests), before)
        # Ordinary legacy POST remains deliberately three-symbol only.
        self.assertEqual(self.call('POST', json={'symbol': 'NEW/A'}).status_code, 422)
