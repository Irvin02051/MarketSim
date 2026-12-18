"""Real overlapping confirmations on the isolated, database-only orders test project."""

import json
import os
import subprocess
import time
import uuid

CONTAINER = "supabase_db_marketsim-order-tests"
PSQL = [
    "docker", "exec", "-i", CONTAINER, "psql", "-XqAtw", "-v", "ON_ERROR_STOP=1",
    "-h", "/var/run/postgresql", "-U", "supabase_admin", "-d", "postgres",
]
EXECUTOR = """
    begin;
    set local statement_timeout = '15s';
    set local idle_in_transaction_session_timeout = '20s';
    set local role marketsim_execution;
"""


def sql(statement):
    return subprocess.check_output(PSQL, input=statement, text=True, timeout=20).strip()


def verify_target():
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True,
    ).strip()
    if os.getenv("DOCKER_HOST") or not endpoint.startswith("unix://"):
        raise RuntimeError("Expected a local Docker socket")
    identity = subprocess.check_output([
        "docker", "inspect", "--format",
        '{{.Name}} {{range .Mounts}}{{.Name}} {{end}}{{range (index .NetworkSettings.Ports "5432/tcp")}}{{.HostPort}} {{end}}',
        CONTAINER,
    ], text=True).split()
    if (identity[:2] != ["/" + CONTAINER, CONTAINER] or set(identity[2:]) != {"55432"}):
        raise RuntimeError("Unexpected test database, volume or port")
    if sql("select max(version) from supabase_migrations.schema_migrations;") != "20261218000000":
        raise RuntimeError("Expected the paper order migration")


def initialize(user):
    sql(f"""
        begin;
        set local role authenticated;
        set local "request.jwt.claim.sub" = '{user}';
        select public.initialize_paper_account();
        commit;
    """)


def check_reused_session(user, other, ticket):
    # One psql connection, with a conflicting session default that survives both
    # transaction boundaries. No setup privileges during these calls.
    output = sql(f"""
        set session authorization marketsim_execution;
        set marketsim.owner = '{other}';
        begin;
        select paper_private.preview_order('{user}', 'New/A', 'buy', 1, 1,
            (clock_timestamp() at time zone 'America/New_York')::date, clock_timestamp())
            ->>'preview_id' as pending \\gset
        commit;
        select current_setting('marketsim.owner') = '{other}';
        begin;
        select paper_private.order_status('{user}', '{ticket}')->>'cash_after';
        select paper_private.confirm_order('{other}', :'pending')->>'status';
        select paper_private.order_status('{other}', '{ticket}')->>'status';
        select paper_private.confirm_order('{user}', :'pending')->>'status';
        rollback;
        select current_setting('marketsim.owner') = '{other}';
        begin;
        select paper_private.order_status('{user}', :'pending')->>'status';
        select paper_private.confirm_order('{other}', :'pending')->>'status';
        commit;
    """)
    if output.splitlines() != [
        "t", "99996.98", "not_found", "not_found", "executed", "t", "pending", "not_found",
    ]:
        raise AssertionError("Owner scope or transaction cleanup failed on a reused session")
    check_state(user, "99996.98|100000.00|3|3")
    check_state(other, "100000.00|100000.00|0|0")
    print("Reused connection passed with conflicting owner default, commit and rollback")


def preview(user, side, quantity, price, *, near_expiry=False):
    age = "5 hours 59 minutes 56 seconds" if near_expiry else "0 seconds"
    return uuid.UUID(sql(EXECUTOR + f"""
        select paper_private.preview_order('{user}', 'New/A', '{side}', {quantity}, {price},
            (clock_timestamp() at time zone 'America/New_York')::date - 1,
            clock_timestamp() - interval '{age}')->>'preview_id';
        commit;
    """))


def submit(session, user, ticket):
    session.stdin.write(EXECUTOR + f"""
        select pg_backend_pid();
        select paper_private.confirm_order('{user}', '{ticket}');
    """)
    session.stdin.flush()
    return int(session.stdout.readline())


def race(user, first_ticket, next_ticket, expected):
    def connection():
        return subprocess.Popen(PSQL, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    with connection() as first, connection() as second:
        try:
            winner = submit(first, user, first_ticket)
            receipt = json.loads(first.stdout.readline())
            waiter = submit(second, user, next_ticket)
            for _ in range(30):
                if sql(f"select {winner}=any(pg_blocking_pids({waiter}));") == "t":
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("Expected the second confirmation to wait on the first")
            if expected == "expired":
                # The waiting request must start in time and expire while blocked.
                if sql(f"""
                    select expires_at > clock_timestamp() from paper_private.previews
                    where id='{next_ticket}';
                """) != "t":
                    raise AssertionError("Preview expired before observing the wait")
                sql(f"""
                    select pg_sleep(greatest(0, extract(epoch from expires_at-clock_timestamp()) + 0.05))
                    from paper_private.previews where id='{next_ticket}';
                """)
            first.communicate("commit;\n", timeout=10)
            output, _ = second.communicate("commit;\n", timeout=15)
            if first.returncode or second.returncode:
                raise AssertionError("Confirmation session failed")
        finally:
            for session in (first, second):
                if session.poll() is None:
                    session.kill()
    second_result = json.loads(output)
    if receipt["status"] != "executed" or second_result["status"] != expected:
        raise AssertionError("Unexpected confirmation outcome")
    if first_ticket == next_ticket and receipt != second_result:
        raise AssertionError("Duplicate confirmation returned a different receipt")
    for ticket, result in [(first_ticket, receipt), (next_ticket, second_result)]:
        persisted = sql(EXECUTOR + f"select paper_private.order_status('{user}','{ticket}'); commit;")
        if json.loads(persisted) != result:
            raise AssertionError("Committed status differs from confirmation")


def check_state(user, expected):
    result = sql(f"""
        select a.cash, f.amount,
            (select coalesce(sum(quantity), 0) from public.paper_holdings where user_id=a.user_id),
            (select count(*) from public.paper_trades where user_id=a.user_id)
        from public.paper_accounts a join public.paper_opening_funding f using(user_id)
        where a.user_id='{user}';
    """)
    if result != expected:
        raise AssertionError("Unexpected persisted cash, opening funding, shares or trade count")


def main():
    verify_target()
    user, other = uuid.uuid4(), uuid.uuid4()
    sql(f"insert into auth.users(id) values ('{user}'), ('{other}');")
    try:
        initialize(user)
        initialize(other)
        race(user, preview(user, "buy", 1, 60000), preview(user, "buy", 1, 60000), "insufficient_cash")
        check_state(user, "40000.00|100000.00|1|1")
        print("Competing buys passed with lock wait")
        race(user, preview(user, "sell", 1, 60000), preview(user, "sell", 1, 60000), "insufficient_shares")
        check_state(user, "100000.00|100000.00|0|2")
        print("Competing sells passed with lock wait")
        ticket = preview(user, "buy", 3, "1.005")
        race(user, ticket, ticket, "executed")
        initialize(user)
        check_state(user, "99996.98|100000.00|3|3")
        print("Duplicate confirmation passed with lock wait and unchanged funding after initialization")
        check_reused_session(user, other, ticket)
        race(user, preview(user, "sell", 1, 1), preview(user, "buy", 1, 2, near_expiry=True), "expired")
        check_state(user, "99997.98|100000.00|2|4")
        print("Preview expiration while waiting for the account lock passed")
    finally:
        sql(f"delete from auth.users where id in ('{user}', '{other}');")


if __name__ == "__main__":
    main()
