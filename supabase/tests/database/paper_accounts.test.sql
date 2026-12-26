begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select no_plan();
-- Effective privileges include rights inherited through other roles and PUBLIC.
select ok(not has_table_privilege('service_role', t,
    'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN'),
    'service_role has no table rights on ' || t)
from unnest(array['public.paper_accounts','public.paper_opening_funding']) t;
select ok(not has_any_column_privilege('service_role', t, 'SELECT,INSERT,UPDATE,REFERENCES'),
    'service_role has no column rights on ' || t)
from unnest(array['public.paper_accounts','public.paper_opening_funding']) t;
select ok(not has_function_privilege('service_role', 'public.initialize_paper_account()', 'EXECUTE'),
    'service_role cannot call the account initializer');

insert into auth.users(id) values
 ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'), ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');

set local role anon;
select throws_ok('select public.initialize_paper_account()', '42501', null, 'anonymous RPC denied');
select throws_ok('select * from public.paper_accounts', '42501', null, 'anonymous account read denied');
select throws_ok('select * from public.paper_opening_funding', '42501', null, 'anonymous funding read denied');

set local role authenticated;
select set_config('request.jwt.claims','{}',true);
select set_config('request.jwt.claim.sub','',true);
select throws_ok('select public.initialize_paper_account()', '42501', null, 'no subject denied');
select set_config('request.jwt.claim.sub','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',true);
select is((select count(*) from public.paper_accounts),0::bigint,'read does not create');
select lives_ok('select public.initialize_paper_account()', 'create A');
select lives_ok('select public.initialize_paper_account()', 'repeat A');
select is((select cash from public.paper_accounts),100000.00,'exact cash');
select is((select amount from public.paper_opening_funding),100000.00,'exact opening entry');
select is((select created_at from public.paper_accounts),now(),'creation time');
select is((select created_at from public.paper_opening_funding),now(),'funding time');
select set_config('request.jwt.claim.sub','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',true);
select is((select count(*) from public.paper_accounts),0::bigint,'B cannot read A');
select is((select count(*) from public.paper_opening_funding),0::bigint,'B cannot read A funding');
select lives_ok('select public.initialize_paper_account()', 'create B');
select set_config('request.jwt.claim.sub','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',true);
select is((select user_id from public.paper_accounts),auth.uid(),'A sees only A');
select is((select user_id from public.paper_opening_funding),auth.uid(),'A sees only A funding');
select set_config('request.jwt.claim.sub','',true);
select is((select count(*) from public.paper_accounts),0::bigint,'no subject sees no accounts');
select is((select count(*) from public.paper_opening_funding),0::bigint,'no subject sees no funding');
reset role;
select ok(not has_table_privilege(r,t,p), r || ' denied ' || p || ' on ' || t)
from unnest(array['authenticated','anon']) r
cross join unnest(array['public.paper_accounts','public.paper_opening_funding']) t
cross join unnest(array['INSERT','UPDATE','DELETE','TRUNCATE']) p;
-- Simulate a future changed balance under setup privileges. Reopening cannot reset it.
update public.paper_accounts set cash=10.25 where user_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
set local role authenticated;
select set_config('request.jwt.claim.sub','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',true);
select lives_ok('select public.initialize_paper_account()', 'reopen existing');
select is((select cash from public.paper_accounts),10.25,'no reset');
reset role;
delete from auth.users where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
select is((select count(*) from public.paper_accounts where user_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'),0::bigint,'account cascades');
select is((select count(*) from public.paper_opening_funding where user_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'),0::bigint,'funding cascades');
select is((select amount from public.paper_opening_funding where user_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'),100000.00,'B survives');
select * from finish();
rollback;
