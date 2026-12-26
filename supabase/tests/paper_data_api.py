"""Direct HTTP isolation checks against a fresh disposable Supabase database only."""

import base64
import hmac
import json
import os
import secrets
import subprocess
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

DB = 'supabase_db_marketsim-paper-security'
IMAGE = 'public.ecr.aws/supabase/postgrest:v16.4'
TABLES = ('paper_accounts', 'paper_opening_funding', 'paper_holdings', 'paper_trades')
URL = 'http://127.0.0.1:3000/'


def docker(*args, stdin='', env=None):
    return subprocess.run(
        ['docker', *args], input=stdin, text=True, stdout=subprocess.PIPE,
        check=True, timeout=20, env=env,
    ).stdout.strip()


def sql(statement):
    return docker(
        'exec', '-i', DB, 'psql', '-XqAtw', '-v', 'ON_ERROR_STOP=1',
        '-h', '/var/run/postgresql', '-U', 'supabase_admin', '-d', 'postgres', stdin=statement,
    )


def verify_target():
    if os.getenv('DOCKER_HOST') or not docker(
        'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'
    ).startswith('unix://'):
        raise RuntimeError('Local Docker socket required')
    info = json.loads(docker('inspect', '--format', '{{json .Mounts}}', DB))
    ports = json.loads(docker('inspect', '--format', '{{json .NetworkSettings.Ports}}', DB))
    if ([m['Name'] for m in info if m['Type'] == 'volume'] != [DB]
            or {p['HostPort'] for p in ports['5432/tcp']} != {'56432'}):
        raise RuntimeError('Unexpected disposable volume or port')
    if sql('select max(version) from supabase_migrations.schema_migrations;') != '20261224000000':
        raise RuntimeError('Expected the paper account grant restriction migration')
    if sql('select count(*) from auth.users;') != '0':
        raise RuntimeError('Expected an empty test project')
    subject = uuid.uuid4()
    if sql(f"""begin;
        set local role authenticated;
        set local "request.jwt.claims" = '{{"sub":"{subject}"}}';
        select auth.uid();
        rollback;
    """) != str(subject):
        raise RuntimeError('Apply the local Supabase Auth migrations for JSON claims first')


def token(subject, key):
    # Synthetic identities for this loopback-only PostgREST process. No GoTrue accounts.
    def encode(data):
        return base64.urlsafe_b64encode(data).rstrip(b'=').decode()

    claims = {'role': 'authenticated', 'sub': subject, 'exp': int(time.time()) + 300}
    message = encode(b'{"alg":"HS256","typ":"JWT"}') + '.' + encode(json.dumps(claims).encode())
    return message + '.' + encode(hmac.digest(key.encode(), message.encode(), 'sha256'))


def request(bearer, method, path, expected, body=None, *, private=False, code=None):
    # curl runs inside the database network namespace. No host port, proxy or redirect.
    headers = 'Content-Type: application/json\n'
    if bearer:
        headers += 'Authorization: Bearer ' + bearer + '\n'
    if private:
        headers += 'Accept-Profile: paper_private\n' if method == 'GET' else 'Content-Profile: paper_private\n'
    payload = [] if body is None else ['--data-binary', json.dumps(body)]
    response = docker(
        'exec', '-i', DB, 'curl', '-q', '-sS', '--noproxy', '*', '--max-time', '5',
        '-X', method, '-H', '@-', *payload, '-w', '\n%{http_code}', URL + path, stdin=headers,
    )
    raw, _, status = response.rpartition('\n')
    data = json.loads(raw) if raw else None
    actual = data.get('code') if isinstance(data, dict) else None
    if int(status) not in expected or (code and actual != code):
        raise AssertionError(f'{method} {path.split("?")[0]} private={private}: HTTP {status} {actual}')
    return data


def snapshot():
    # Check persisted rows from a new connection, including private terms and decisions.
    return [sql(f'select to_jsonb(t) from {table} t order by 1;') for table in
            (*TABLES, 'paper_private.previews', 'paper_private.decisions')]


def check_user(bearer, owner, other, ticket):
    denied = (403,) if bearer else (401,)
    for table, change in zip(TABLES, ({'cash': 1}, {'amount': 1}, {'quantity': 9}, {'cash_after': 1})):
        if bearer:
            rows = request(bearer, 'GET', table, (200,))
            if [row['user_id'] for row in rows] != [owner]:
                raise AssertionError(f'Unexpected {table} ownership')
            if request(bearer, 'GET', table + '?user_id=eq.' + other, (200,)) != []:
                raise AssertionError(f'Foreign {table} read')
        else:
            request(None, 'GET', table, denied, code='42501')
        request(bearer, 'POST', table, denied, {'user_id': owner, **change}, code='42501')
        for target in (owner, other):
            path = table + '?user_id=eq.' + target
            request(bearer, 'PATCH', path, denied, change, code='42501')
            request(bearer, 'DELETE', path, denied, code='42501')

    for rpc in ('paper_trades_page', 'paper_holdings_page'):
        if bearer:
            rows = request(bearer, 'POST', 'rpc/' + rpc, (200,), {})
            if [row['user_id'] for row in rows] != [owner]:
                raise AssertionError(f'Unexpected {rpc} ownership')
        else:
            request(None, 'POST', 'rpc/' + rpc, denied, {}, code='42501')

    now = datetime.now(ZoneInfo('America/New_York'))
    preview = {
        'actor': other, 'ticker': 'IBM', 'direction': 'buy', 'shares': 1, 'price': 1,
        'market_day': now.date().isoformat(), 'retrieved': now.isoformat(),
    }
    for rpc in ('preview_order', 'confirm_order', 'order_status'):
        params = preview if rpc == 'preview_order' else {'actor': other, 'ticket': ticket}
        request(bearer, 'POST', 'rpc/' + rpc, (404,), params, code='PGRST202')
        request(bearer, 'POST', 'rpc/' + rpc, (406,), params, private=True, code='PGRST106')
    for table in ('previews', 'decisions'):
        request(bearer, 'GET', table, (406,), private=True, code='PGRST106')
        request(bearer, 'POST', table, (406,), {}, private=True, code='PGRST106')


def exercise(key, a, b):
    clients = {owner: token(owner, key) for owner in (a, b)}
    request(None, 'POST', 'rpc/initialize_paper_account', (401,), {}, code='42501')
    tickets = {}
    for owner, bearer in clients.items():
        request(bearer, 'POST', 'rpc/initialize_paper_account', (200, 204), {})
        # Give each owner real rows on every read path, plus a valid unconfirmed preview.
        tickets[owner] = sql(rf"""
            begin;
            set local role marketsim_execution;
            select paper_private.confirm_order('{owner}', (paper_private.preview_order(
                '{owner}','IBM','buy',1,10,(now() at time zone 'America/New_York')::date,
                now())->>'preview_id')::uuid) as receipt \gset
            select paper_private.preview_order('{owner}','IBM','sell',1,10,
                (now() at time zone 'America/New_York')::date,now())->>'preview_id';
            commit;
        """)
        uuid.UUID(tickets[owner])
    before = snapshot()
    for owner, other in ((a, b), (b, a)):
        bearer = clients[owner]
        request(bearer, 'POST', 'rpc/initialize_paper_account', (200, 204), {})
        rows = request(bearer, 'GET', 'paper_accounts?select=user_id,cash,paper_opening_funding(user_id,amount)', (200,))
        if rows != [{'user_id': owner, 'cash': 99990, 'paper_opening_funding': {'user_id': owner, 'amount': 100000}}]:
            raise AssertionError('Unexpected embedded funding or cash')
        check_user(bearer, owner, other, tickets[other])
    check_user(None, a, b, tickets[b])
    if snapshot() != before:
        raise AssertionError('Financial state changed during denial checks')
    print('PostgREST owner reads, anonymous denials, mutation and private RPC denials passed')
    print('Independent persisted account, funding, holding, trade, preview and decision checks passed')


def main():
    verify_target()
    key = secrets.token_hex(32)
    # Share only the disposable database's loopback. Never publish the HTTP port.
    container = docker(
        'run', '--pull=never', '--rm', '-d', '--network', 'container:' + DB,
        '-e', 'PGRST_SERVER_HOST=127.0.0.1', '-e', 'PGRST_DB_SCHEMAS=public',
        '-e', 'PGRST_DB_URI=postgresql://authenticator@127.0.0.1:5432/postgres',
        '-e', 'PGRST_DB_ANON_ROLE=anon', '-e', 'PGRST_DB_CONFIG=false',
        '-e', 'PGRST_JWT_SECRET', IMAGE, env={**os.environ, 'PGRST_JWT_SECRET': key},
    )
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    try:
        docker('exec', DB, 'curl', '-q', '-fsS', '--noproxy', '*', '--retry', '5',
               '--retry-connrefused', '--retry-delay', '1', '--max-time', '2', '-o', '/dev/null', URL)
        sql(f"insert into auth.users(id) values ('{a}'), ('{b}');")
        try:
            exercise(key, a, b)
        finally:
            sql(f"delete from auth.users where id in ('{a}', '{b}');")
        if any(snapshot()):
            raise AssertionError('Incomplete deletion cascade')
        print('Synthetic user deletion cascaded through all six tables')
    finally:
        docker('stop', '--time', '3', container)


if __name__ == '__main__':
    main()
