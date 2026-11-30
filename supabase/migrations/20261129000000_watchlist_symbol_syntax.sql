begin;
alter table public.watchlist_items drop constraint watchlist_items_symbol_check;
-- Exact provider-compatible ASCII text, not proof of provider eligibility.
alter table public.watchlist_items add constraint watchlist_items_symbol_syntax
    check (length(symbol) between 1 and 32 and
           symbol collate "C" ~ '^[A-Za-z0-9][A-Za-z0-9.^/-]*$');
commit;
