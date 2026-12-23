begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select no_plan();
-- Check deployed memberships before adding the test runner's temporary grants.
select ok(not pg_has_role(r, target, 'MEMBER'), r || ' has no membership in ' || target)
from unnest(array['authenticated','anon','authenticator','service_role']) r
cross join unnest(array['marketsim_execution','marketsim_order_owner']) target;
select is((select count(*) from pg_auth_members where member in
    ('marketsim_execution'::regrole,'marketsim_order_owner'::regrole)),0::bigint,
    'neither restricted role has any other role membership');
select ok(not has_schema_privilege(r,'paper_private','create'),r || ' cannot replace private objects')
    from unnest(array['marketsim_execution','marketsim_order_owner']) r;
select ok(not has_any_column_privilege('marketsim_execution',t,'SELECT,INSERT,UPDATE'),
    'client has no column access to ' || t)
    from unnest(array['public.paper_accounts','public.paper_opening_funding','public.paper_trades',
                       'public.paper_holdings','paper_private.previews','paper_private.decisions']) t;
-- Transaction-only test harness grants for role switching and pgTAP.
grant marketsim_execution, marketsim_order_owner to postgres with inherit false, set true;
grant usage on schema extensions to marketsim_execution, marketsim_order_owner;
\set a '11111111-1111-4111-8111-111111111111'
\set b '22222222-2222-4222-8222-222222222222'
insert into auth.users(id) values (:'a'),(:'b');
set local role authenticated;
select set_config('request.jwt.claim.sub', :'a', true);
select public.initialize_paper_account();
select set_config('request.jwt.claim.sub', :'b', true);
select public.initialize_paper_account();
reset role;

select ok(not (rolsuper or rolcreaterole or rolcreatedb or rolcanlogin or rolreplication or rolbypassrls),
          rolname || ' restricted') from pg_roles where rolname in ('marketsim_execution','marketsim_order_owner');
select is((select count(*) from pg_proc where pronamespace='paper_private'::regnamespace
    and proowner='marketsim_order_owner'::regrole and prosecdef and 'search_path=""'=any(proconfig)),3::bigint,
    'three definer functions owned by restricted role with empty search path');
select ok(not has_function_privilege(r,oid,'execute'),r || ' denied ' || proname)
from pg_proc cross join unnest(array['authenticated','anon','service_role']) r
where pronamespace='paper_private'::regnamespace;
select ok(not has_table_privilege(r,t,'INSERT,UPDATE,DELETE,TRUNCATE'), r || ' denied mutations on ' || t)
from unnest(array['authenticated','anon','marketsim_execution']) r
cross join unnest(array['public.paper_accounts','public.paper_opening_funding','public.paper_holdings',
                         'public.paper_trades','paper_private.previews','paper_private.decisions']) t;
select ok(not has_table_privilege('marketsim_order_owner',t,'UPDATE,DELETE,TRUNCATE'), 'immutable ' || t)
from unnest(array['paper_private.previews','paper_private.decisions','public.paper_trades','public.paper_opening_funding']) t;
select ok(not pg_has_role('marketsim_execution','marketsim_order_owner','MEMBER'),'client cannot assume owner');
select ok(not has_column_privilege('marketsim_order_owner','public.paper_accounts','created_at','update'),
          'owner cannot modify account time');
select ok(not has_column_privilege('marketsim_execution','public.paper_accounts','cash','update'),
          'execution role has no cash column privilege');
select ok(not has_schema_privilege(r,'paper_private','usage'), r || ' cannot use private schema')
    from unnest(array['authenticated','anon','service_role']) r;

-- Exercise the dedicated owner's RLS policies directly, including a different
-- request.jwt.claim.sub from the one supplied by the trusted executor.
set local role marketsim_order_owner;
select set_config('marketsim.owner', :'a', true);
select is((select user_id from public.paper_accounts),:'a'::uuid,'definer reads only selected account');
select results_eq(format('update public.paper_accounts set cash=0 where user_id=%L returning user_id',:'b'),
    'select null::uuid where false','definer cannot update another account');
reset role;

set local role anon;
select throws_ok('select * from public.paper_trades','42501',null,'anonymous read denied');
select throws_ok('select paper_private.confirm_order(null,null)','42501',null,'anonymous confirm denied');
set local role authenticated;
select set_config('marketsim.owner', :'a', true);
select is((select user_id from public.paper_accounts),:'b'::uuid,'caller setting cannot override authenticated subject');
select throws_ok('select paper_private.preview_order(null,null,null,null,null,null,null)','42501',null,'user preview denied');
select throws_ok('select paper_private.confirm_order(null,null)','42501',null,'user confirm denied');
select throws_ok('select * from paper_private.previews','42501',null,'user cannot see preview terms directly');
select throws_ok('update public.paper_accounts set cash=123','42501',null,'user cash tampering denied');
select throws_ok('insert into public.paper_holdings default values','42501',null,'user holding forgery denied');
select throws_ok('delete from public.paper_trades','42501',null,'user trade deletion denied');
reset role;

-- psql variables keep all terms synthetic and independent of the current calendar date.
select (clock_timestamp() at time zone 'America/New_York')::date as today \gset
set local role marketsim_execution;
select throws_ok('update paper_private.previews set total=0','42501',null,'client cannot edit terms');
select throws_ok('select paper_private.confirm_order(null,null,0)','42883',null,'no price override at confirmation');
select throws_ok('select * from paper_private.decisions','42501',null,'client cannot enumerate decisions');
select throws_ok('update public.paper_accounts set cash=123','42501',null,'client direct cash tampering denied');
select throws_ok(format('select paper_private.preview_order(%L,%L,%L,%L,%L,%L,clock_timestamp())',
    :'a',ticker,side,qty,price,:'today'),'22023',null,'reject '||label)
from (values ('BAD SPACE','buy','1','1','symbol'),('IBM','short','1','1','side'),
 ('IBM','buy','0','1','zero'),('IBM','buy','-1','1','negative'),('IBM','buy','1.2','1','fraction'),
 ('IBM','buy','10001','1','quantity cap'),('IBM','buy','NaN','1','NaN shares'),
 ('IBM','buy','1','NaN','NaN price'),('IBM','buy','1','Infinity','infinite'),
 ('IBM','buy','1','1.000000001','precision'),('IBM','buy','1','1000000000000','price overflow'),
 ('IBM','buy','1','0.004','zero gross')) v(ticker,side,qty,price,label);
select throws_ok(format('select paper_private.preview_order(%L,''IBM'',''buy'',1,1,%L,%L)',
    :'a',day_value,stamp),'22023',null,'reject '||label)
from (values (:'today'::date-5,clock_timestamp(),'old day'),(:'today'::date+1,clock_timestamp(),'future day'),
 (:'today'::date-1,clock_timestamp()-interval '6 hours','stale fetch'),
 (:'today'::date,clock_timestamp()+interval '1 hour','future fetch')) v(day_value,stamp,label);

-- Let two actual previews expire without editing either one's terms.
select paper_private.preview_order(:'a','IBM','buy',1,1,:'today'::date-1,
    clock_timestamp()-interval '5 hours 59 minutes 58 seconds')->>'preview_id' as pending \gset
select paper_private.preview_order(:'a','New/A','buy',3,1.005,:'today'::date-1,
    clock_timestamp()-interval '5 hours 59 minutes 58 seconds') as terms \gset
select :'terms'::jsonb->>'preview_id' as buy \gset
select is(:'terms'::jsonb->>'total','3.02','round final half cent up');
select is(:'terms'::jsonb->>'unit_price','1.00500000','retain price');
select is(:'terms'::jsonb->>'symbol','New/A','exact ticker');
select is(paper_private.order_status(null,:'buy'),'{"status":"not_found"}'::jsonb,'missing actor sees no terms');
select is(paper_private.confirm_order(null,:'buy'),'{"status":"not_found"}'::jsonb,'missing actor cannot confirm');
select is(paper_private.order_status(:'b',:'buy'),paper_private.order_status(:'b',gen_random_uuid()),'foreign status hidden');
select is(paper_private.confirm_order(:'b',:'buy'),'{"status":"not_found"}'::jsonb,'foreign confirm hidden');
select is(paper_private.confirm_order(:'b',gen_random_uuid()),'{"status":"not_found"}'::jsonb,'unknown confirm hidden');
select is(paper_private.order_status(:'a',:'buy')->>'status','pending','still pending');
select paper_private.confirm_order(:'a',:'buy') as receipt \gset
select is(:'receipt'::jsonb->>'cash_after','99996.98','authorized cash debit via RLS');
select is(paper_private.confirm_order(:'a',:'buy'),:'receipt'::jsonb,'same receipt');
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', :'a', true);
select public.initialize_paper_account();
select is((select cash from public.paper_accounts),99996.98,'initialization cannot reset cash');
select is((select amount from public.paper_opening_funding),100000.00,'opening credit unchanged');
select is((select count(*) from public.paper_trades),1::bigint,'one persisted receipt');
select is((select quantity from public.paper_holdings_page()),3::bigint,'owner holding');
select is((select count(*) from public.paper_trades_page()),1::bigint,'owner trade page');
select set_config('request.jwt.claim.sub', :'b', true);
select is((select count(*) from public.paper_holdings),0::bigint,'B cannot read A holdings');
select is((select count(*) from public.paper_trades),0::bigint,'B cannot read A trades');
select is((select count(*) from public.paper_trades_page()),0::bigint,'page scoped to B');
select is((select cash from public.paper_accounts),100000.00,'B balance unchanged');
select set_config('request.jwt.claim.sub', '', true);
select set_config('request.jwt.claims', '{}', true);
select is((select count(*) from public.paper_holdings_page()),0::bigint,'no subject sees no holdings');
select is((select count(*) from public.paper_trades_page()),0::bigint,'no subject sees no trades');
reset role;

set local role marketsim_execution;
select paper_private.preview_order(:'a','New/A','sell',4,2,:'today',clock_timestamp())->>'preview_id' as oversell \gset
select is(paper_private.confirm_order(:'a',:'oversell')->>'status','insufficient_shares','no shorts');
select paper_private.preview_order(:'a','New/A','buy',1,99999,:'today',clock_timestamp())->>'preview_id' as expensive \gset
select is(paper_private.confirm_order(:'a',:'expensive')->>'status','insufficient_cash','no margin');
select paper_private.preview_order(:'a','New/A','buy',1,1,:'today',clock_timestamp())->>'preview_id' as extra \gset
select is(paper_private.confirm_order(:'a',:'extra')->>'status','executed','add share');
select is(paper_private.confirm_order(:'a',:'oversell')->>'status','insufficient_shares','rejected sale remains terminal');
select paper_private.preview_order(:'a','New/A','sell',4,2,:'today',clock_timestamp())->>'preview_id' as sell \gset
select is(paper_private.confirm_order(:'a',:'sell')->>'cash_after','100003.98','sell full holding');
select is(paper_private.confirm_order(:'a',:'expensive')->>'status','insufficient_cash','rejected buy remains terminal');
reset role;
select is((select count(*) from public.paper_holdings where user_id=:'a'),0::bigint,'zero holding removed');
select is((select expires_at-created_at from paper_private.previews where id=:'sell'),interval '120 seconds','two minute lifetime');
select pg_sleep(greatest(0,extract(epoch from (expires_at-clock_timestamp()))+0.05))
    from paper_private.previews where id=:'buy';
select ok(clock_timestamp() >= (:'terms'::jsonb->>'expires_at')::timestamptz,'original preview has elapsed');
set local role marketsim_execution;
select is(paper_private.order_status(:'b',:'pending'),'{"status":"not_found"}'::jsonb,
          'foreign expired preview hidden');
reset role;
select is((select count(*) from paper_private.decisions where preview_id=:'pending'),0::bigint,
          'foreign status cannot decide expiration');
set local role marketsim_execution;
select is(paper_private.order_status(:'a',:'pending')->>'status','expired','owner reconciles elapsed preview');
reset role;
select is((select outcome from paper_private.decisions where preview_id=:'pending'),'expired',
          'expiration recorded before later confirmation');
set local role marketsim_execution;
select is(paper_private.confirm_order(:'a',:'pending')->>'status','expired','expired preview rejected');
select is(paper_private.order_status(:'a',:'buy'),:'receipt'::jsonb,'reconcile original receipt after expiry');
select is(paper_private.confirm_order(:'a',:'buy'),:'receipt'::jsonb,'original receipt after expiry and subsequent trades');
select paper_private.preview_order(:'a','IBM','buy',1,1,:'today',clock_timestamp())->>'preview_id' as fault \gset
reset role;

-- Force a late failure after cash and holding changes. pgTAP catches it in a subtransaction.
alter table public.paper_trades add constraint test_failure check (symbol <> 'IBM') not valid;
set local role marketsim_execution;
select throws_ok(format('select paper_private.confirm_order(%L,%L)',:'a',:'fault'),'23514',null,'trade insert failure');
select is(paper_private.order_status(:'a',:'fault')->>'status','pending','failed transaction left no decision');
reset role;
alter table public.paper_trades drop constraint test_failure;
select is((select cash from public.paper_accounts where user_id=:'a'),100003.98,'cash rolled back');
select is((select count(*) from public.paper_holdings where user_id=:'a'),0::bigint,'holding rolled back');
select is((select count(*) from public.paper_trades where user_id=:'a'),3::bigint,'only successful transactions recorded');

-- Synthetic setup for overflow and bounded pages.
update public.paper_accounts set cash=9999999999999999.99 where user_id=:'a';
insert into public.paper_holdings values (:'a','IBM',9223372036854775807,now());
set local role marketsim_execution;
select is(paper_private.confirm_order(:'a',:'fault')->>'status','overflow','holding overflow');
select paper_private.preview_order(:'a','IBM','sell',1,1,:'today',clock_timestamp())->>'preview_id' as overflow \gset
select is(paper_private.confirm_order(:'a',:'overflow')->>'status','overflow','cash overflow');
select paper_private.preview_order(:'a','IBM','buy',1,1,:'today'::date-1,clock_timestamp()-interval '5 hours 59 minutes')->>'preview_id' as short \gset
reset role;
select is((select expires_at-fetched_at from paper_private.previews where id=:'short'),interval '6 hours','fetch age caps expiry');
set local role marketsim_execution;
select paper_private.preview_order(:'a','IBM','buy',1,1,:'today'::date-4,clock_timestamp())->>'preview_id' as oldest \gset
reset role;
select ok((select expires_at <= ((trading_date+5)::timestamp at time zone 'America/New_York')
    from paper_private.previews where id=:'oldest'),'market age caps expiry');
set local role marketsim_execution;
do $$
declare i integer; ticket uuid;
begin
  for i in 1..51 loop
    ticket := (paper_private.preview_order('11111111-1111-4111-8111-111111111111','TEST'||i,'buy',1,1,
        (clock_timestamp() at time zone 'America/New_York')::date,clock_timestamp())->>'preview_id')::uuid;
    perform paper_private.confirm_order('11111111-1111-4111-8111-111111111111',ticket);
  end loop;
end;
$$;
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', :'a', true);
select is((select count(*) from public.paper_holdings_page()),50::bigint,'bounded holdings');
select is((select count(*) from public.paper_trades_page()),50::bigint,'bounded trades');
select is((select count(*) from public.paper_holdings_page((select symbol from public.paper_holdings_page()
    order by symbol desc limit 1))),2::bigint,'holding continuation');
select is((select count(*) from (select * from public.paper_trades_page() order by executed_at,preview_id limit 1) last_row
    cross join lateral public.paper_trades_page(last_row.executed_at,last_row.preview_id)),4::bigint,'trade continuation');
reset role;
delete from auth.users where id=:'a';
select is((select count(*) from public.paper_trades where user_id=:'a'),0::bigint,'trades cascade');
select is((select count(*) from public.paper_holdings where user_id=:'a'),0::bigint,'holdings cascade');
select is((select count(*) from paper_private.previews where user_id=:'a'),0::bigint,'previews cascade');
select is((select count(*) from paper_private.decisions where preview_id=:'buy'),0::bigint,'decisions cascade');
select is((select cash from public.paper_accounts where user_id=:'b'),100000.00,'other account survives');
select * from finish();
rollback;
