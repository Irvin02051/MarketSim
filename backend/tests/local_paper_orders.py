"""Opt-in local-only FastAPI/asyncpg integration. Excluded from unittest discovery."""

import asyncio
import os
import secrets
import subprocess
import unittest
from unittest.mock import patch
from uuid import uuid4

import asyncpg
from fastapi.testclient import TestClient
from test_paper_orders import ENV, HEADERS, PREVIEW, ROOT, Transport, discover

from app import order_database as db
from app.main import app

CONTAINER = 'supabase_db_marketsim-order-api-tests'
DOCKER_ENV = {
    key: os.environ[key] for key in ('HOME', 'PATH', 'DOCKER_CONTEXT', 'DOCKER_CONFIG') if key in os.environ
}


def setup_sql(sql):
    # Setup only. Pipe synthetic fixtures via stdin and suppress psql error details.
    result = subprocess.run(
        [
            'docker',
            'exec',
            '-i',
            CONTAINER,
            'psql',
            '-XqAtw',
            '-v',
            'ON_ERROR_STOP=1',
            '-h',
            '/var/run/postgresql',
            '-U',
            'supabase_admin',
            '-d',
            'postgres',
        ],
        input=sql,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        env=DOCKER_ENV,
    )
    if result.returncode:
        raise RuntimeError('Local fixture operation failed')
    return result.stdout.strip()


class LocalExecution(unittest.TestCase):
    def setUp(self):
        self.assertFalse(os.getenv('DOCKER_HOST'))
        endpoint = subprocess.check_output(
            ['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'], text=True
        )
        self.assertTrue(endpoint.startswith('unix://'))
        info = subprocess.check_output(
            [
                'docker',
                'inspect',
                '--format',
                '{{.Name}} {{range .Mounts}}{{.Name}} {{end}}{{range (index .NetworkSettings.Ports "5432/tcp")}}{{.HostPort}} {{end}}',
                CONTAINER,
            ],
            text=True,
        ).split()
        self.assertEqual(info[:2], ['/' + CONTAINER, CONTAINER])
        self.assertEqual(set(info[2:]), {'55432'})
        self.assertEqual(
            setup_sql('select max(version) from supabase_migrations.schema_migrations;'), '20261218000000'
        )
        self.assertEqual(setup_sql('select count(*) from auth.users;'), '0')
        self.owner = str(uuid4())
        password = secrets.token_hex(32)
        setup_sql(f"""
            begin;
            set local log_statement='none';
            create role marketsim_order_api login noinherit nosuperuser nocreatedb nocreaterole
                nobypassrls noreplication password '{password}';
            grant marketsim_execution to marketsim_order_api with inherit false, set true;
            insert into auth.users(id) values ('{self.owner}');
            set local role authenticated;
            set local "request.jwt.claim.sub" = '{self.owner}';
            select public.initialize_paper_account();
            commit;
        """)
        self.addCleanup(
            setup_sql,
            f"""
            begin;
            delete from auth.users where id='{self.owner}';
            drop role marketsim_order_api;
            commit;
        """,
        )
        self.transport = Transport()
        self.transport.owner = self.owner

        async def respond(_, request):
            return await self.transport.respond(request)

        env = ENV | {
            'PAPER_ORDER_DB_HOST': '127.0.0.1',
            'PAPER_ORDER_LOCAL_TEST': 'true',
            'PAPER_ORDER_DB_PASSWORD': password,
        }
        for ctx in [
            patch('httpx.AsyncHTTPTransport.handle_async_request', respond),
            patch.dict(os.environ, env, clear=True),
        ]:
            ctx.start()
            self.addCleanup(ctx.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_orders(self):
        self.client.portal.call(self.check_connection)
        selection = discover(self.client)

        def call(method, path, **kwargs):
            response = self.client.request(method, path, headers=HEADERS, **kwargs)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        for side, shares, expected, cash in [
            ('buy', 3, 'executed', '99384.98'),
            ('buy', 10000, 'insufficient_cash', None),
            ('sell', 4, 'insufficient_shares', None),
            ('sell', 3, 'executed', '100000.00'),
        ]:
            preview = call('POST', PREVIEW, json=selection | {'side': side, 'quantity': shares})
            if side == 'buy' and shares == 3:
                self.assertEqual(
                    setup_sql("""
                    select cash,(select count(*) from public.paper_holdings)
                    from public.paper_accounts;
                """),
                    '100000.00|0',
                )
            self.assertEqual(preview['status'], 'pending')
            self.assertEqual(preview['unit_price'], '205.00500000')
            path = ROOT + preview['preview_id']
            self.assertEqual(call('GET', path), preview)
            receipt = call('POST', path + '/confirm')
            self.assertEqual((receipt['status'], receipt['cash_after']), (expected, cash))
            self.assertEqual(call('GET', path), receipt)
            self.assertEqual(call('POST', path + '/confirm'), receipt)
            self.transport.owner = str(uuid4())
            self.assertEqual(self.client.get(path, headers=HEADERS).status_code, 404)
            self.transport.owner = self.owner
            # Feed database-produced JSON through mocked HTTP. This does not
            # test PostgREST itself or JWT propagation.
            if side == 'buy' and shares == 3:
                self.transport.page_bytes = self.page_json('paper_holdings_page')
                self.assertEqual(call('GET', '/api/paper-holdings')['items'][0]['quantity'], '3')
        self.transport.page_bytes = self.page_json('paper_trades_page')
        trades = call('GET', '/api/paper-trades')['items']
        self.assertEqual([r['cash_after'] for r in trades], ['100000.00', '99384.98'])
        self.assertEqual(sum(r.url.path == '/query' for r in self.transport.calls), 2)
        self.assertEqual(
            setup_sql("""
            select cash,amount,(select count(*) from public.paper_trades),
                   (select count(*) from public.paper_holdings)
            from public.paper_accounts join public.paper_opening_funding using(user_id);
        """),
            '100000.00|100000.00|2|0',
        )

    def page_json(self, function):
        return setup_sql(f"""
            begin;
            set local role authenticated;
            set local "request.jwt.claim.sub" = '{self.owner}';
            select json_agg(t) from public.{function}() t;
            commit;
        """).encode()

    async def check_connection(self):
        pool = app.state.order_pool
        async with pool.acquire(timeout=3) as conn:
            pid = conn.get_server_pid()
            self.assertEqual(await conn.fetchval('select current_user'), db.LOGIN)
        self.assertEqual(await db.execute(pool, 'select current_user'), 'marketsim_execution')
        with self.assertRaises(asyncpg.InsufficientPrivilegeError):
            await db.execute(pool, 'select cash from public.paper_accounts')
        task = asyncio.create_task(db.execute(pool, 'select pg_sleep(5)'))
        await asyncio.sleep(0.1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        async with pool.acquire(timeout=3) as conn:
            self.assertEqual(pid, conn.get_server_pid())
            self.assertFalse(conn.is_in_transaction())
            self.assertEqual(await conn.fetchval('select current_user'), db.LOGIN)


if __name__ == '__main__':
    unittest.main()
