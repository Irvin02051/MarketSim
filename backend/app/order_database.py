"""Backend-only paper execution. No user JWT or client-selected role enters SQL."""

import asyncio
import os
import re
import ssl
from contextlib import asynccontextmanager

import asyncpg

LOGIN = 'marketsim_order_api'
PREVIEW = 'select paper_private.preview_order($1,$2,$3,$4,$5,$6,$7)'
CONFIRM = 'select paper_private.confirm_order($1,$2)'
STATUS = 'select paper_private.order_status($1,$2)'


def connection_settings():
    password = os.getenv('PAPER_ORDER_DB_PASSWORD', '')
    host = os.getenv('PAPER_ORDER_DB_HOST', '')
    if not password.strip() or not host:
        return None
    user = LOGIN
    if os.getenv('PAPER_ORDER_LOCAL_TEST') == 'true':
        if host != '127.0.0.1':
            return None
        port, tls = 55432, False
    else:
        project = re.fullmatch(r'https://([a-z0-9]+)\.supabase\.co/?', os.getenv('SUPABASE_URL', ''))
        if not project:
            return None
        ref = project[1]
        if re.fullmatch(r'aws-\d+-[a-z0-9-]+\.pooler\.supabase\.com', host):
            user += '.' + ref
        elif host != f'db.{ref}.supabase.co':
            return None
        port, tls = 5432, ssl.create_default_context()
        ca_file = os.getenv('PAPER_ORDER_DB_CA_FILE')
        if ca_file:
            try:
                tls.load_verify_locations(cafile=ca_file)
            except (OSError, ValueError):
                # An explicit trust configuration must succeed before connecting.
                return None
    return {
        'host': host,
        'port': port,
        'user': user,
        'password': password,
        'database': 'postgres',
        'ssl': tls,
    }


async def check_login(connection):
    # Check on each physical connection. Reject accidental privileged logins
    # and extra memberships before any order call.
    if not await connection.fetchval(
        """
        select rolname = $1 and not (rolsuper or rolbypassrls or rolcreaterole
            or rolcreatedb or rolreplication or rolinherit)
          and exists (select from pg_auth_members where member=r.oid
            and roleid='marketsim_execution'::regrole and set_option)
          and not exists (select from pg_auth_members where member=r.oid
            and (roleid <> 'marketsim_execution'::regrole or admin_option or inherit_option))
          and not exists (
            select from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where c.relkind='r' and (n.nspname='paper_private'
              or (n.nspname='public' and c.relname in
                  ('paper_accounts','paper_opening_funding','paper_holdings','paper_trades')))
              and (has_any_column_privilege(r.oid,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')
                   or has_table_privilege(r.oid,c.oid,'DELETE,TRUNCATE,TRIGGER'))
          )
        from pg_roles r where rolname=session_user
    """,
        LOGIN,
    ):
        raise RuntimeError('Execution login unavailable')


@asynccontextmanager
async def execution_pool():
    pool = None
    if os.getenv('PAPER_TRADING_ENABLED') == 'true':
        try:
            settings = connection_settings()
            if settings:
                # Lazy connections, bounded waits, no background reconnect loop.
                pool = await asyncpg.create_pool(
                    **settings, min_size=0, max_size=3, timeout=2, command_timeout=4, init=check_login
                )
        except (OSError, ValueError, RuntimeError, asyncpg.InterfaceError):
            # Optional configuration cannot prevent public startup.
            pool = None
    try:
        yield pool
    finally:
        if pool is not None:
            try:
                await asyncio.wait_for(pool.close(), 5)
            except (Exception, asyncio.CancelledError) as error:
                pool.terminate()
                if isinstance(error, asyncio.CancelledError):
                    raise


async def execute(pool, statement, *args):
    # asyncpg rolls back on cancellation and shields pool release/reset.
    # Return only after commit, including normal terminal rejection results.
    async with pool.acquire(timeout=3) as connection, connection.transaction(isolation='read_committed'):
        await connection.execute('set local role marketsim_execution')
        await connection.execute("set local statement_timeout = '3s'")
        return await connection.fetchval(statement, *args)
