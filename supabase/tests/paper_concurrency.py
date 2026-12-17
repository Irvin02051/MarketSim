"""Run only against the disposable local Supabase container after migration replay."""
import os
import subprocess
import time
import uuid

CONTAINER = 'supabase_db_marketsim-watchlist-tests'
PSQL = ['docker', 'exec', '-i', CONTAINER, 'psql', '-XqAt', '-v', 'ON_ERROR_STOP=1',
        '-h', '/var/run/postgresql', '-U', 'postgres', '-d', 'postgres']


def sql(statement):
    return subprocess.check_output(PSQL, input=statement, text=True, timeout=15).strip()


def main():
    endpoint = subprocess.check_output(['docker', 'context', 'inspect', '--format',
                                        '{{.Endpoints.docker.Host}}'], text=True).strip()
    if os.getenv('DOCKER_HOST') or not endpoint.startswith('unix://'):
        raise RuntimeError('A local Docker socket is required')
    ports = subprocess.check_output(['docker', 'port', CONTAINER, '5432/tcp'], text=True)
    if not any(line.endswith(':55432') for line in ports.splitlines()):
        raise RuntimeError('Unexpected disposable database port')
    owner = uuid.uuid4()
    session = f"""
        begin;
        set local statement_timeout = '10s';
        set local role authenticated;
        set local "request.jwt.claim.sub" = '{owner}';
        select public.initialize_paper_account() \\g /dev/null
    """
    sql(f"insert into auth.users(id) values ('{owner}');")
    try:
        with subprocess.Popen(PSQL, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as first:
            try:
                first.stdin.write(session + "select pg_backend_pid();\n")
                first.stdin.flush()
                pid = int(first.stdout.readline())
                with subprocess.Popen(PSQL, stdin=subprocess.PIPE, text=True) as second:
                    second.stdin.write(session + "commit;\n")
                    second.stdin.flush()
                    second.stdin.close()
                    # Prove overlap before allowing the winning transaction to commit.
                    for _ in range(30):
                        if sql(f"select exists(select from pg_stat_activity where {pid}=any(pg_blocking_pids(pid)));") == 't':
                            break
                        time.sleep(.05)
                    else:
                        raise AssertionError('No concurrent lock wait observed')
                    first.communicate('commit;\n', timeout=10)
                    if first.returncode or second.wait(timeout=12):
                        raise AssertionError('Concurrent initialization failed')
            finally:
                if first.poll() is None:
                    first.kill()
        result = sql(f"""select count(*), sum(cash), sum(amount) from public.paper_accounts
                         join public.paper_opening_funding using(user_id) where user_id='{owner}';""")
        if result != '1|100000.00|100000.00':
            raise AssertionError('Expected one account and one opening credit')
        print('Concurrent initialization passed')
    finally:
        sql(f"delete from auth.users where id='{owner}';")


if __name__ == '__main__':
    main()
