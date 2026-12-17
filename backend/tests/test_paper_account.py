import asyncio
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from test_watchlist import KEY, OTHER, STAMP, URL, USER

from app.main import app

PATH = '/api/paper-account'
ROW = {'user_id': USER, 'cash': 100000, 'created_at': STAMP,
       'paper_opening_funding': {'user_id': USER, 'amount': 100000, 'created_at': STAMP}}


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.configure_client()
        self.requests = []
        self.rows = []
        self.mode = 'normal'

        async def respond(request):
            if request.url.path == '/auth/v1/user':
                return httpx.Response(200, json={'id': USER})
            self.requests.append(request)
            if self.mode == 'slow':
                await asyncio.sleep(2)
            if self.mode == 'failed':
                return httpx.Response(500, text='SECRET')
            if request.method == 'POST':
                self.rows = [ROW]
                if self.mode == 'lost':
                    raise httpx.ReadError('SECRET')
                return httpx.Response(204)
            if self.mode == 'decimal':
                import json
                return httpx.Response(200, content=json.dumps([ROW]).replace('"cash": 100000', '"cash": 9007199254740991.19'))
            return httpx.Response(200, json=self.rows)

        mock = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        self.addCleanup(self.client.portal.call, mock.aclose)
        app.state.identity.client = mock
        app.state.paper_accounts.client = mock

    def configure_client(self):
        env = patch.dict('os.environ', {'SUPABASE_URL': URL, 'SUPABASE_PUBLISHABLE_KEY': KEY}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for name in ('AsyncHTTPTransport.handle_async_request', 'HTTPTransport.handle_request'):
            guard = patch('httpx.' + name, side_effect=AssertionError('Network forbidden'))
            probe = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(probe.assert_not_called)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def call(self, method='GET', **kwargs):
        headers = kwargs.pop('headers', {'Authorization': 'Bearer SYNTHETIC'})
        response = self.client.request(method, PATH, headers=headers, **kwargs)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertNotIn('SECRET', response.text)
        return response

    def test_auth_and_input(self):
        for method in ('GET', 'POST'):
            self.assertEqual(self.call(method, headers={}).status_code, 401)
            self.assertEqual(self.call(method, params={'user_id': OTHER}).status_code, 422)
        self.assertEqual(self.call('POST', json={'cash': 1}).status_code, 422)
        app.state.paper_accounts.config = None
        self.assertEqual(self.call().status_code, 503)
        self.assertFalse(self.requests)

    def test_read_create_and_repeat(self):
        self.assertEqual(self.call().json(), {'account': None})
        for _ in range(2):
            result = self.call('POST').json()['account']
            self.assertEqual(result['cash'], '100000.00')
            self.assertEqual(result['opening_funding']['amount'], '100000.00')
            self.assertEqual(result['currency'], 'USD')
            self.assertNotIn('user_id', result)
        self.assertEqual([r.method for r in self.requests], ['GET', 'POST', 'GET', 'POST', 'GET'])
        for req in self.requests:
            self.assertEqual(req.headers['authorization'], 'Bearer SYNTHETIC')
            self.assertEqual(req.headers['apikey'], KEY)
            if req.method == 'POST':
                self.assertEqual(req.url.path, '/rest/v1/rpc/initialize_paper_account')
                self.assertEqual(req.content, b'{}')
            else:
                self.assertEqual(req.url.params['user_id'], 'eq.' + USER)

    def test_decimal_precision(self):
        self.mode = 'decimal'
        self.assertEqual(self.call().json()['account']['cash'], '9007199254740991.19')

    def test_reconcile_after_lost_write(self):
        self.mode = 'lost'
        self.assertEqual(self.call('POST').status_code, 503)
        self.assertEqual(self.call().json()['account']['cash'], '100000.00')
        self.assertEqual([r.method for r in self.requests], ['POST', 'GET'])

    def test_safe_errors_and_deadline(self):
        for change in [{'user_id': OTHER}, {'cash': 'NaN'}, {'cash': -1}, {'cash': True},
                       {'paper_opening_funding': None}, {'created_at': 'invalid'}]:
            self.rows = [ROW | change]
            self.assertEqual(self.call().status_code, 503)
        self.mode = 'failed'
        self.assertEqual(self.call().status_code, 503)
        self.mode = 'slow'
        with patch('app.paper_account.DEADLINE', .05):
            self.assertEqual(self.call('POST').status_code, 503)
        self.assertEqual(sum(r.method == 'POST' for r in self.requests), 1)
