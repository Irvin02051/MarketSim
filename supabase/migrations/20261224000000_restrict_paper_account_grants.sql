begin;

-- Account creation runs as the initializer owner. Order execution uses
-- marketsim_order_owner's column grants. Neither needs the Data API service role.
revoke all privileges on table public.paper_accounts, public.paper_opening_funding
    from service_role;
revoke execute on function public.initialize_paper_account() from service_role;

commit;
