begin;

create table public.paper_accounts (
    user_id uuid primary key references auth.users(id) on delete cascade,
    cash numeric(18,2) not null check (cash >= 0 and cash < 'Infinity'::numeric),
    created_at timestamptz not null default now()
);

create table public.paper_opening_funding (
    user_id uuid primary key references public.paper_accounts(user_id) on delete cascade,
    amount numeric(18,2) not null check (amount = 100000.00),
    created_at timestamptz not null default now()
);

alter table public.paper_accounts enable row level security;
alter table public.paper_opening_funding enable row level security;
revoke all on public.paper_accounts, public.paper_opening_funding from public, anon, authenticated;
grant select on public.paper_accounts, public.paper_opening_funding to authenticated;

create policy paper_account_owner on public.paper_accounts
    for select to authenticated using ((select auth.uid()) = user_id);
create policy paper_funding_owner on public.paper_opening_funding
    for select to authenticated using ((select auth.uid()) = user_id);

-- The unique owner key serializes concurrent initializers. Only the winner funds.
create function public.initialize_paper_account() returns void
language plpgsql security definer set search_path = ''
as $$
declare
    owner_id uuid := auth.uid();
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    insert into public.paper_accounts (user_id, cash) values (owner_id, 100000.00)
        on conflict (user_id) do nothing;
    if found then
        insert into public.paper_opening_funding (user_id, amount) values (owner_id, 100000.00);
    end if;
end;
$$;
alter function public.initialize_paper_account() owner to postgres;
revoke all on function public.initialize_paper_account() from public, anon, authenticated;
grant execute on function public.initialize_paper_account() to authenticated;

commit;
