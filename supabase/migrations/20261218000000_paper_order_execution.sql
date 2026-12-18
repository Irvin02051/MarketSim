begin;

-- Fail closed on an existing role/schema. No login credentials in this migration.
create role marketsim_order_owner nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
create role marketsim_execution nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
create schema paper_private;
revoke all on schema paper_private from public, anon, authenticated, service_role;
grant usage on schema paper_private to marketsim_order_owner, marketsim_execution;
grant usage on schema public to marketsim_order_owner;

-- Only a new preview can change terms. A separate row records terminal decisions.
create table paper_private.previews (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.paper_accounts on delete cascade,
    symbol text collate "C" not null check (symbol ~ '^[A-Za-z0-9][A-Za-z0-9.^/-]{0,31}$'),
    side text not null check (side in ('buy','sell')),
    quantity integer not null check (quantity between 1 and 10000),
    unit_price numeric(20,8) not null check (unit_price > 0 and unit_price < 'Infinity'::numeric),
    total numeric(18,2) not null check (total > 0 and total = round(unit_price * quantity, 2)),
    trading_date date not null,
    fetched_at timestamptz not null,
    created_at timestamptz not null,
    expires_at timestamptz not null check (expires_at > created_at),
    unique (user_id, id)
);
create table paper_private.decisions (
    preview_id uuid primary key references paper_private.previews on delete cascade,
    outcome text not null check (outcome in ('executed','expired','insufficient_cash','insufficient_shares','overflow'))
);

create table public.paper_holdings (
    user_id uuid references public.paper_accounts on delete cascade,
    symbol text collate "C" check (symbol ~ '^[A-Za-z0-9][A-Za-z0-9.^/-]{0,31}$'),
    quantity bigint not null check (quantity > 0),
    updated_at timestamptz not null,
    primary key (user_id, symbol)
);
-- The preview UUID also identifies the unique, immutable receipt.
create table public.paper_trades (
    preview_id uuid primary key,
    user_id uuid not null,
    foreign key (user_id, preview_id) references paper_private.previews(user_id, id) on delete cascade,
    symbol text collate "C" not null,
    side text not null check (side in ('buy','sell')),
    quantity integer not null check (quantity between 1 and 10000),
    unit_price numeric(20,8) not null check (unit_price > 0 and unit_price < 'Infinity'::numeric),
    total numeric(18,2) not null check (total > 0 and total = round(unit_price * quantity, 2)),
    trading_date date not null,
    fetched_at timestamptz not null,
    executed_at timestamptz not null,
    cash_after numeric(18,2) not null check (cash_after >= 0 and cash_after < 'Infinity'::numeric),
    source text not null default 'alpha_vantage' check (source = 'alpha_vantage'),
    data_kind text not null default 'end_of_day' check (data_kind = 'end_of_day'),
    currency text not null default 'USD' check (currency = 'USD'),
    fees numeric(18,2) not null default 0 check (fees = 0)
);
create index paper_trades_owner_page on public.paper_trades(user_id, executed_at desc, preview_id desc);

revoke all on public.paper_holdings, public.paper_trades, paper_private.previews, paper_private.decisions
    from public, anon, authenticated, service_role, marketsim_execution;
grant select on public.paper_holdings, public.paper_trades to authenticated;
alter table public.paper_holdings enable row level security;
alter table public.paper_trades enable row level security;
create policy holding_owner on public.paper_holdings for select to authenticated using ((select auth.uid()) = user_id);
create policy trade_owner on public.paper_trades for select to authenticated using ((select auth.uid()) = user_id);

-- Definer has no table ownership or RLS bypass. Each entry point overwrites
-- this transaction-local setting from the trusted argument before any public read.
grant select(user_id,cash), update(cash) on public.paper_accounts to marketsim_order_owner;
grant select, insert on paper_private.previews, paper_private.decisions, public.paper_trades to marketsim_order_owner;
grant select, insert, delete, update(quantity,updated_at) on public.paper_holdings to marketsim_order_owner;
create policy execution_account_read on public.paper_accounts for select to marketsim_order_owner
    using (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid);
create policy execution_cash on public.paper_accounts for update to marketsim_order_owner
    using (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid)
    with check (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid);
create policy execution_holding on public.paper_holdings to marketsim_order_owner
    using (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid)
    with check (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid);
create policy execution_trade_read on public.paper_trades for select to marketsim_order_owner
    using (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid);
create policy execution_trade_insert on public.paper_trades for insert to marketsim_order_owner
    with check (user_id = nullif(current_setting('marketsim.owner',true),'')::uuid);

-- Each call is a single-owner, single-preview lookup. No distinguishable foreign IDs.
create function paper_private.order_status(actor uuid, ticket uuid) returns jsonb
language plpgsql security definer set search_path = '' set timezone = 'UTC' as $$
declare
    result jsonb;
begin
    perform set_config('marketsim.owner', actor::text, true);
    select (to_jsonb(p) - 'user_id' - 'id') || jsonb_build_object(
        'preview_id', p.id, 'unit_price', p.unit_price::text, 'total', p.total::text,
        'source','alpha_vantage','data_kind','end_of_day','currency','USD','fees','0.00',
        'instrument_type','Equity','region','United States',
        'status', coalesce(d.outcome, case when clock_timestamp() >= p.expires_at then 'expired' else 'pending' end),
        'executed_at',t.executed_at, 'cash_after',t.cash_after::text)
    into result from paper_private.previews p
    left join paper_private.decisions d on d.preview_id=p.id
    left join public.paper_trades t on t.preview_id=p.id and t.user_id=actor
    where p.id=ticket and p.user_id=actor;
    return coalesce(result, '{"status":"not_found"}'::jsonb);
end;
$$;

create function paper_private.preview_order(actor uuid, ticker text, direction text, shares numeric,
    price numeric, market_day date, retrieved timestamptz) returns jsonb
language plpgsql security definer set search_path = '' set timezone = 'UTC' as $$
declare
    stamp timestamptz := clock_timestamp();
    today date := (stamp at time zone 'America/New_York')::date;
    expiry timestamptz;
    gross numeric;
    ticket uuid;
begin
    if actor is null or ticker is null or ticker collate "C" !~ '^[A-Za-z0-9][A-Za-z0-9.^/-]{0,31}$'
       or direction is null or direction not in ('buy','sell')
       or shares is null or shares not between 1 and 10000 or shares <> trunc(shares)
       or price is null or price <= 0 or price >= 1e12 or price <> round(price,8) then
        raise exception 'Invalid order' using errcode='22023';
    end if;
    gross := round(price * shares,2);
    if gross <= 0 or gross >= 1e16 then
        raise exception 'Invalid total' using errcode='22023';
    end if;
    if market_day is null or market_day not between today-4 and today
       or retrieved is null or retrieved > stamp or retrieved <= stamp - interval '6 hours'
       or market_day > (retrieved at time zone 'America/New_York')::date then
        raise exception 'Invalid quote timing' using errcode='22023';
    end if;
    perform set_config('marketsim.owner', actor::text, true);
    if not exists(select 1 from public.paper_accounts where user_id=actor) then
        return '{"status":"not_found"}'::jsonb;
    end if;
    expiry := least(stamp + interval '120 seconds', retrieved + interval '6 hours',
                    (market_day + 5)::timestamp at time zone 'America/New_York');
    insert into paper_private.previews(user_id,symbol,side,quantity,unit_price,total,trading_date,
                                       fetched_at,created_at,expires_at)
    values(actor,ticker,direction,shares,price,gross,market_day,retrieved,stamp,expiry)
    returning id into ticket;
    return paper_private.order_status(actor,ticket);
end;
$$;

create function paper_private.confirm_order(actor uuid, ticket uuid) returns jsonb
language plpgsql security definer set search_path = '' set timezone = 'UTC' as $$
declare
    p paper_private.previews%rowtype;
    balance numeric;
    held bigint;
    stamp timestamptz;
    rejection text;
begin
    perform set_config('marketsim.owner', actor::text, true);
    -- Serialize every order for the owner before reading decisions or holdings.
    select cash into balance from public.paper_accounts where user_id=actor for update;
    select * into p from paper_private.previews where user_id=actor and id=ticket;
    if not found or exists(select 1 from paper_private.decisions where preview_id=ticket) then
        return paper_private.order_status(actor,ticket);
    end if;
    select quantity into held from public.paper_holdings where user_id=actor and symbol=p.symbol for update;
    held := coalesce(held,0);
    stamp := clock_timestamp();
    if stamp >= p.expires_at then
        rejection := 'expired';
    elsif p.side='buy' and balance < p.total then
        rejection := 'insufficient_cash';
    elsif p.side='sell' and held < p.quantity then
        rejection := 'insufficient_shares';
    elsif (p.side='sell' and balance+p.total >= 1e16)
       or (p.side='buy' and held > 9223372036854775807::bigint-p.quantity) then
        rejection := 'overflow';
    end if;
    if rejection is not null then
        -- Return normally so the caller can commit the permanent rejection.
        insert into paper_private.decisions values(ticket,rejection);
        return paper_private.order_status(actor,ticket);
    end if;

    balance := balance + case when p.side='buy' then -p.total else p.total end;
    held := held + case when p.side='buy' then p.quantity else -p.quantity end;
    update public.paper_accounts set cash=balance where user_id=actor;
    if not found then raise exception 'Account update failed'; end if;
    if held=0 then
        delete from public.paper_holdings where user_id=actor and symbol=p.symbol;
    else
        insert into public.paper_holdings(user_id,symbol,quantity,updated_at) values(actor,p.symbol,held,stamp)
        on conflict (user_id,symbol) do update set quantity=excluded.quantity, updated_at=excluded.updated_at;
    end if;
    insert into public.paper_trades(preview_id,user_id,symbol,side,quantity,unit_price,total,
                                    trading_date,fetched_at,executed_at,cash_after)
    values(ticket,actor,p.symbol,p.side,p.quantity,p.unit_price,p.total,p.trading_date,p.fetched_at,stamp,balance);
    insert into paper_private.decisions values(ticket,'executed');
    return paper_private.order_status(actor,ticket);
end;
$$;

-- Transfer only these functions, never ownership of tables or schemas.
grant marketsim_order_owner to postgres;
grant create on schema paper_private to marketsim_order_owner;
alter function paper_private.order_status(uuid,uuid) owner to marketsim_order_owner;
alter function paper_private.preview_order(uuid,text,text,numeric,numeric,date,timestamptz) owner to marketsim_order_owner;
alter function paper_private.confirm_order(uuid,uuid) owner to marketsim_order_owner;
revoke all on all functions in schema paper_private from public, anon, authenticated, service_role;
grant execute on all functions in schema paper_private to marketsim_execution;
revoke create on schema paper_private from marketsim_order_owner;
revoke marketsim_order_owner from postgres;

-- User-scoped keyset pages. Direct table SELECT is independently owner-filtered.
create function public.paper_holdings_page(after_symbol text default null)
returns setof public.paper_holdings language sql stable security invoker set search_path = '' as $$
    select * from public.paper_holdings
    where user_id=(select auth.uid()) and (after_symbol is null or symbol > after_symbol collate "C")
    order by symbol limit 50
$$;
create function public.paper_trades_page(before_time timestamptz default null, before_id uuid default null)
returns setof public.paper_trades language sql stable security invoker set search_path = '' as $$
    select * from public.paper_trades where user_id=(select auth.uid())
    and ((before_time is null and before_id is null) or (executed_at,preview_id)<(before_time,before_id))
    order by executed_at desc, preview_id desc limit 50
$$;
revoke all on function public.paper_holdings_page(text), public.paper_trades_page(timestamptz,uuid)
    from public, anon, service_role;
grant execute on function public.paper_holdings_page(text), public.paper_trades_page(timestamptz,uuid)
    to authenticated;

commit;
