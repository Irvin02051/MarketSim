begin;

-- Replace in place, retaining the definer and execution ACL from the order migration.
grant marketsim_order_owner to postgres with inherit true, set false;

create or replace function paper_private.order_status(actor uuid, ticket uuid) returns jsonb
language plpgsql volatile security definer
set search_path = '' set timezone = 'UTC' set lock_timeout = '2s' as $$
declare
    result jsonb;
begin
    perform set_config('marketsim.owner', actor::text, true);

    -- Only elapsed, apparently undecided previews need serialization. Take the
    -- same account lock as confirm_order before deciding anything. Let lock
    -- timeout propagate so the API returns unavailable and recovery stays open.
    perform 1 from public.paper_accounts a
    where a.user_id = actor and exists (
        select 1 from paper_private.previews p
        where p.id = ticket and p.user_id = actor and p.expires_at <= clock_timestamp()
          and not exists (select 1 from paper_private.decisions d where d.preview_id = ticket)
    ) for update of a;

    -- Separate statements get fresh READ COMMITTED snapshots after the wait.
    -- A committed confirmation wins. After rollback, make expiry durable.
    if found and not exists (select 1 from paper_private.decisions where preview_id = ticket) then
        insert into paper_private.decisions(preview_id, outcome) values (ticket, 'expired');
    end if;

    select (to_jsonb(p) - 'user_id' - 'id') || jsonb_build_object(
        'preview_id', p.id, 'unit_price', p.unit_price::text, 'total', p.total::text,
        'source','alpha_vantage','data_kind','end_of_day','currency','USD','fees','0.00',
        'instrument_type','Equity','region','United States',
        'status', coalesce(d.outcome, 'pending'),
        'executed_at',t.executed_at, 'cash_after',t.cash_after::text)
    into result from paper_private.previews p
    left join paper_private.decisions d on d.preview_id=p.id
    left join public.paper_trades t on t.preview_id=p.id and t.user_id=actor
    where p.id=ticket and p.user_id=actor;
    return coalesce(result, '{"status":"not_found"}'::jsonb);
end;
$$;

revoke marketsim_order_owner from postgres;

commit;
