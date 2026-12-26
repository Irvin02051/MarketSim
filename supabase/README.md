# Local watchlists, paper accounts and order execution

This directory contains versioned migrations and real PostgreSQL/pgTAP
isolation tests. Application endpoints and UI are documented in the sibling READMEs. The dashboard's
fictional sample watchlist remains separate from personal saved symbols.

## Schema and access

`public.watchlist_items` contains an owner `user_id` referencing `auth.users(id)`
with `ON DELETE CASCADE`, an exact bounded ASCII ticker `symbol` (originally limited to AAPL/MSFT/NVDA), and a
non-null `timestamptz created_at` defaulting to `now()`. Its composite primary key
`(user_id, symbol)` prevents duplicates per user while allowing different users
to save the same symbol. No sequence, profile table, or UPDATE operation is needed.

The migration explicitly enables RLS and revokes table privileges from PUBLIC,
anon, and authenticated before granting only SELECT, INSERT, and DELETE to
authenticated. It ensures authenticated has USAGE on public without revoking
unrelated schema access or changing project-wide default privileges.

Grants permit an operation; RLS restricts its rows. SELECT and DELETE use
`(select auth.uid()) = user_id`; INSERT uses the same expression as WITH CHECK.
All three policies target authenticated only. There is no UPDATE policy,
TRUNCATE grant, anonymous table access, or security-definer helper.
Exposed Data API requests can bypass FastAPI, so ownership and symbol constraints
must be enforced independently in the database. Administrative roles can bypass
RLS; they must not be used for runtime user-scoped watchlist requests.

## Local prerequisites

Validated with Supabase CLI 2.121.0, Docker client/server 29.9.2, PostgreSQL 17.11,
and the Supabase `pg_prove:3.36` test-runner image. Install the CLI and a compatible
container runtime separately and start the runtime yourself. The CLI may download
images on first use. No application dependencies or hosted credentials are required.

This directory uses project ID `marketsim-watchlist-tests`, database port 55432,
and shadow port 55430. Only `supabase db start` is needed; Auth, API, Studio,
storage, realtime, analytics, mail, and edge services are disabled. Supabase's
Postgres bootstrap supplies auth.users, auth.uid(), and database roles even without
starting the Auth HTTP service. This is not an end-to-end Auth test environment.
The CLI may publish the database port on all host interfaces; use a trusted local
machine/network and stop this test database when finished.

From the repository root, first inspect Docker containers, volumes, and listening
ports. If this project ID, its database volume, or the chosen ports already exist
with unknown work, stop and investigate; do not reset or delete them. Docker Desktop's
CLI may need `/Applications/Docker.app/Contents/Resources/bin` added to PATH:

```sh
export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"
docker ps -a
docker volume ls
lsof -nP -iTCP:55432 -iTCP:55430 -sTCP:LISTEN
supabase db start
supabase test db --local
```

These commands use local configuration, not application `.env` files. Never run
`supabase link`, a linked reset, or a remote database URL for these tests.

## Safe fresh migration replay

Migration files are versioned under migrations. First startup applies them to a
new local database. To prove reconstruction, the following destructive command
is allowed **only after confirming this project's database is disposable and
contains no unknown work**:

```sh
supabase db reset --local --no-seed
supabase test db --local
```

Do not reset an existing database merely to run tests. Tests themselves use one
transaction and rollback all synthetic users and watchlist records. To stop this
project without discarding its volume, run `supabase stop` from this repository;
do not use `--all` or `--no-backup`.

## What the tests establish

The SQL file runs actual PostgreSQL assertions. Privileged setup creates two
synthetic UUID-only auth users, with no passwords or tokens. Ownership and
permission checks run under SET LOCAL ROLE authenticated or anon. Both the JSON
request claims and legacy request.jwt.claim.sub are set explicitly because the
database-only bootstrap's auth.uid() reads the latter. The no-subject cases clear
both, rather than accidentally retaining a previous user.

The suite verifies owner-only visibility, independent AAPL saves, rejected forged
ownership, cross-user reads/deletes, owner deletion, missing-subject denial,
anonymous denial, duplicate/syntax/null constraints, timestamp defaults,
UPDATE/TRUNCATE denial, RLS activation, exact policy operations/roles, and grants.
Foreign-key and null-owner constraints are tested separately under setup privileges
with exact SQLSTATE checks, so an RLS rejection cannot falsely prove a constraint.
Deleting synthetic user A must cascade only A's rows and preserve B's rows.

Validation on October 22, 2026: all 36 assertions passed before and after fresh
migration replay. Early test-harness failures (pgTAP text collation, an expected
JSON literal, nested modifying CTEs, and bootstrap claim-setting differences) were
corrected without weakening or changing the migration's policies.

These tests do not verify JWT cryptography, Auth/Data API token propagation,
or the hosted project's schema/configuration. Hosted migration deployment is a
later reviewed step, after reconciling remote schema, migration history, exposed
schemas, and privileges. Nothing here links to or deploys to that project.

Official references consulted:
- [Local configuration](https://supabase.com/docs/guides/local-development/cli/config)
- [Versioned migrations](https://supabase.com/docs/guides/local-development/database-migrations)
- [PostgreSQL/pgTAP testing](https://supabase.com/docs/guides/local-development/testing/overview)
- [Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security)

## Discovered ticker watchlist membership

A watchlist row is a **user-saved exact ticker**, not a provider-approved instrument.
Only user_id, symbol and created_at are stored. No company metadata, selection
references, credentials or quotes are persisted. Syntactically valid unsupported
tickers may intentionally be inserted directly by their owner through the Data API.
That confers no provider eligibility. Owner RLS remains authoritative independently
of FastAPI. No registry, privileged role, signing scheme or service-role key is used.

The new migration `20261129000000_watchlist_symbol_syntax.sql` replaces only the
three-symbol CHECK. Symbols contain 1–32 ASCII characters, start with a letter or
digit, and otherwise allow letters, digits, dot, hyphen, caret and slash. Case and
punctuation are preserved; exact strings define duplicates. Existing rows, composite
primary key, timestamps, owner policies, SELECT/INSERT/DELETE grants, UPDATE/TRUNCATE
denial and account-deletion cascade remain intact. Saved text is not automatically
renamed or removed if a provider stops listing it or reuses its ticker.

### HTTP and pagination contract

- Existing `POST /api/watchlist` retains AAPL/MSFT/NVDA normalization.
- `POST /api/watchlist/discovered` accepts only `selection_ref` and exact `symbol`.
  Verified identity supplies ownership; a current cached discovery reference is
  resolved before writing. No hidden search or automatic renewal. Success is 201;
  duplicate saves and unavailable/expired references return distinct safe 409 messages.
- `GET /api/watchlist` returns `{items, next_cursor}`, up to 100 rows per page.
  A lookahead row determines continuation. Send `?cursor=<URL-encoded next_cursor>`
  for the next page; null means no further rows. The cursor is an untrusted symbol
  position, not authorization. Each page verifies the user and applies the owner filter
  plus RLS. Database symbol ordering and the matching greater-than predicate define
  page order; do not re-sort a page before deriving its cursor.
- `DELETE /api/watchlist?symbol=<URL-encoded exact symbol>` safely supports slash
  and other permitted punctuation. Missing membership is an idempotent 204.
  The old three-symbol path-based delete remains available.
- Malformed, unknown or repeated list/removal query fields return 422. Existing
  safe authentication/permission/service errors, no-store, deadlines and no write
  retries remain. A write timeout or connection failure can leave its outcome unknown.

Pagination is not a transactional snapshot: concurrent saves/deletes may change
later pages. Refresh starts again at page one; Load more appends. This bounds each
response, not total account storage. No database-enforced per-user row quota is
introduced. Do not silently truncate or treat a partial list as the whole watchlist.

### UI and provider boundary

Search selection alone never saves. The explicit Add to my watchlist button
reacquires the SDK session; signed-out users get a login explanation, with no
automatic continuation. Account/selection changes cancel waiting and suppress stale
success. Duplicate clicks are gated. After an uncertain write, open/refresh the
watchlist before attempting another change; browser cancellation cannot undo a
write already received by the server.

Only AAPL/MSFT/NVDA retain legacy quote panels and fictional stock-page links.
Other rows show membership/removal controls and explain that fresh explicit
discovery is required to inspect provider data. Loading those rows never searches,
fetches a quote/history or enables research. Existing research-to-watchlist saves
remain three-symbol actions. Provider route flags, allowlists, reference validation
and budgets are unchanged.

### Deployment prerequisites and manual checks

The user reported completed hosted migration and verification on December 11, 2026
for personal project `qptlizibcvoswotrdhrh` (details below). Do not reapply the
recorded migration. The rollout requirements below remain reference guidance for
an environment where this migration has not yet been applied:

1. Confirm the intended hosted project, migration history, and current table metadata.
   The migration expects `watchlist_items_symbol_check` from the original migration;
   stop on schema drift or an already-recorded version rather than repairing history
   or reapplying SQL automatically. Review the pending migration list before approval.
2. Plan a short watchlist maintenance window. The new frontend requires explicit
   `next_cursor` metadata from the new backend. Old clients reject broader symbols
   and larger lists, so do not expose new saves while old application versions remain
   active. There is no dedicated rollout flag in this milestone. Direct authenticated
   Data API inserts can use the broader grammar as soon as the migration commits;
   an application-only maintenance window does not disable that access.
3. After separate approval, apply only `20261129000000_watchlist_symbol_syntax.sql`
   through the migration workflow, preserving migration history. Its transaction
   replaces one CHECK and validates existing rows; ALTER TABLE requires a table lock
   and validation can scan the table. Schedule accordingly. It performs no row updates
   and leaves timestamps, keys, policies and grants unchanged.
4. Deploy the updated backend, then frontend, before restoring watchlist use. Require
   old tabs to reload. Verify migration history and table metadata, then perform the
   separately authorized application checks below. Keep other provider features and
   their permissions unchanged.

Do not automatically roll back to the old constraint or old clients after broader
symbols have been saved. The old CHECK would reject those rows; deleting or rewriting
membership is not an acceptable automatic rollback. Prefer a reviewed forward fix
or plan a data-preserving recovery separately. Pagination does not provide a stable
snapshot across concurrent mutations, and the page limit is not a storage quota.

User-observed verification on December 11, 2026:

- Both `20261022000000` and `20261129000000` appeared in local and remote
  migration history; the dry run reported no pending migrations.
- Catalog inspection confirmed the validated symbol-syntax constraint, with
  existing columns, primary key, foreign key/account-deletion cascade, RLS policies
  and grants unchanged.
- IBM saved successfully and survived a browser reload. After removal, it remained
  absent following another reload.
- IBM displayed membership/removal controls without a quote panel.

These are user-reported checks of the observed IBM flow, not independently rerun
verification or comprehensive browser testing. Two-account isolation remains
pending manual verification. Other pending manual checks include duplicate and
expired-selection feedback, sign-out cleanup, sign-in persistence, uncertain-write
guidance, keyboard/mobile behavior and pagination. The absence of a quote panel
alone does not establish that no network requests occurred; network verification
also remains pending. Use sufficient synthetic/local data for Load more and
first-page Refresh checks; do not manufacture hosted accounts or data automatically.

Application tests use mocked transports. PostgreSQL/pgTAP tests exercise actual
local constraints and RLS, not JWT cryptography or hosted configuration. Frontend
helper/controller/static tests are not comprehensive mounted-browser coverage.

Local validation for this milestone: Supabase CLI 2.121.0 and PostgreSQL 17.11.
A transaction seeded the three original symbols before applying the new constraint,
verified all three rows and timestamps survived, then rolled back. Fresh local
migration replay applied both versions. All 43 pgTAP assertions passed afterward.
The identified marketsim-watchlist-tests database had no users or membership rows
before replay. It was stopped afterward with its volume preserved. These results
do not establish hosted migration state or end-to-end JWT verification.

## Paper account migration and review

Review `20261217000000_paper_accounts.sql` after both watchlist migrations.
Each auth user can own one virtual USD cash row and one immutable opening entry.
The two primary keys enforce uniqueness and the cascading foreign keys remove
both records on user deletion. The authenticated role can only SELECT its own
rows. Anonymous clients have no access. No client role can modify either table
directly. The only initialization RPC takes no arguments, rejects a missing
subject, uses a fixed empty search path and qualified objects, and runs as the
trusted postgres owner. Keep that owner outside application credentials.
Only a winning account insert creates the 100000.00 opening entry, in the same
transaction. A repeated call never updates cash. The separate local order migration
below uses that same account and leaves the opening entry unchanged.

Use the disposable local database checks above. Verify the local Docker socket,
container name, port 55432 and disposable volume before starting or replaying
anything. With a fresh database or confirmed disposable replay, run:

```sh
supabase test db --local
python3 supabase/tests/paper_concurrency.py
```

The second test runs two real psql sessions inside the identified local container,
checks that the second waits on the first transaction, verifies one funding entry
and one balance, then deletes its synthetic user. It requires a local Docker
context with no DOCKER_HOST override. Neither test verifies hosted Auth or PostgREST.

Before any separately authorized deployment, compare hosted history and schema
metadata with the reviewed baseline. Stop on drift. Preview with the CLI dry run
and skip Vault changes. Require only the intended migration pending. Apply only
after approval, verify history, grants, function owner, RLS and schema cache, then
release backend before frontend. Check that PostgREST embeds the unique funding
row as an object and perform the two-user checks in the frontend README.

#### Local verification — December 17, 2026

A fresh replay applied all three migrations on the disposable local database.
All 82 pgTAP assertions passed (39 paper-account and 43 watchlist assertions).
The concurrency test passed using two separate PostgreSQL sessions. It observed
a lock wait before allowing the first transaction to commit. After both commits,
a separate read confirmed one account and one opening-funding record, each with
exactly `100000.00` USD. The test then removed its synthetic user.

The hosted migration was applied and its history and catalog metadata verified.
In a manual browser check, the user reported that creating the paper account
displayed `100000.00` USD and one opening-funding entry. Refreshing, reloading,
and signing out and back in preserved the balance and creation timestamp.
Two-account browser isolation and network-request inspection remain pending.
The browser check did not independently inspect the raw PostgREST response.

## Paper orders

`20261218000000_paper_order_execution.sql` adds simulated whole-share purchases
and sales against an existing account. The [backend integration](#paper-order-api-integration)
uses these functions. The opt-in UI is implemented. See the
[grant review](#paper-account-grant-review) before hosted trading.
Prices represent recorded end-of-day
observations. There is no live fill, adjustment for splits or dividends,
symbol-change handling, margin, short selling, cash top-up or reset.

### Trust and permissions

The migration creates two dedicated NOLOGIN roles. Neither owns a table, has
role administration rights or bypasses RLS.

- `marketsim_execution` can use the unexposed `paper_private` schema and call
  exactly three order functions. It cannot read or write the financial tables
  directly. Anonymous, authenticated and service roles have no execution grant.
- `marketsim_order_owner` owns the three security-definer functions. Each uses an
  empty search path, qualified objects and UTC. Preview, confirmation and status
  each set `marketsim.owner` locally from their own actor argument before
  public table access. Only this role has the additional
  actor-scoped RLS policies. Its account privileges cover reading user ID and
  cash and updating cash alone. It can maintain holdings and insert and read
  previews, decisions and trades. It cannot edit terms, rewrite decisions or
  modify opening funding. The existing authenticated account policies still
  use `auth.uid()`. Setting the actor variable grants ordinary users nothing.
- The trusted backend must authenticate the user, resolve an eligible
  discovered US equity in USD and supply the exact ticker and matching Alpha
  Vantage end-of-day quote, trading date and original fetch time. The database
  validates syntax, price bounds and timing. **It trusts the execution credential
  for identity and price provenance.** Possession permits orders on behalf of
  any user. Never accept client prices or actor IDs, substitute demo data or
  treat watchlist membership as provider eligibility.

Before any separately approved rollout, review role/schema name conflicts and
migration-role permissions to create roles and transfer function ownership.
The migration fails on existing names. Keep `paper_private` outside Data API
exposed schemas. Provision a separate backend-only LOGIN with NOINHERIT, DB
connect access and permission to SET ROLE to `marketsim_execution` only, without
admin option, owner membership, elevated privileges or direct financial grants.
Use a protected, rotatable database credential over verified TLS. Do not use a
service key or expose this connection to React. No login or password is created
here. Check effective grants, including PUBLIC defaults, in the target environment
before enabling any caller.

### Execution contract

Use one short READ COMMITTED transaction per call with
`SET LOCAL ROLE marketsim_execution`. Each function returns JSONB. Use
parameterized arguments. Always finish the transaction before returning a
connection to the pool. Roll back failed transactions and discard connections
whose state is uncertain. A pre-existing session default can reappear after
commit or rollback. Never read it as an identity or rely on a previous call
to establish scope. The execution role itself has no table access, and the
private preview lookup checks both the actor and preview ID.

1. `paper_private.preview_order(actor uuid, ticker text, direction text, shares numeric,
   price numeric, market_day date, retrieved timestamptz)` records immutable
   terms, without reserving cash or shares. Use exact case and punctuation
   under the watchlist ticker grammar, `buy` or `sell`, and 1–10000 whole shares.
   Unit prices are positive finite NUMERIC below 10¹² with up to eight decimal
   places. Multiply first and round once to cents, half up for positive amounts.
   For example, three shares at 1.005 cost 3.02 USD. Fees are zero. Total must
   be positive and below 10¹⁶. Invalid terms raise SQLSTATE `22023`. An absent
   account returns `not_found` and is never created by the order functions.
2. Show the returned `preview_id`, symbol, side, quantity, unit price, total,
   fees, currency, source, data kind, instrument type, region, trading date,
   fetch time, creation time and expiry. Money in these responses uses decimal
   strings. The database clock allows a fetch less than six hours old, never
   in the future. Trading date must be today or one of the previous four
   calendar dates in America/New_York and no later than the local fetch date.
   This does not verify exchange sessions. Expiry is the earliest of 120 seconds
   from preview creation, six hours from retrieval, or New York midnight starting
   the fifth day after the trading date. Equality with expiry is too late.
3. Only after explicit confirmation call `paper_private.confirm_order(actor uuid,
   ticket uuid)` with that preview ID. No terms can be overridden. The function
   locks the account first, checks for a recorded decision, then locks any
   existing holding and checks expiry with the current database clock after
   waiting. Successful execution updates cash and shares, removes a zero holding,
   and inserts one trade and one decision atomically. The preview ID is the
   idempotency key. Repeats return the original receipt including `executed_at`
   and `cash_after`, even after expiry or later trades.
4. **Commit normal returns, including rejections**, before reporting the outcome.
   `expired`, `insufficient_cash`, `insufficient_shares` and `overflow` are permanent
   once committed. Cash must fit NUMERIC(18,2) and holdings a positive BIGINT.
   A new attempt needs a new preview and confirmation. A SQL failure rolls
   back the entire operation. Never report a rolled-back decision as final.
5. For an uncertain response, reconcile with `paper_private.order_status(actor uuid,
   ticket uuid)`. Unknown and foreign previews both return only `not_found`.
   A stored decision wins even after the deadline. A preview without a decision
   can still return `pending`. Check again explicitly after the transaction
   settles. Cancelling a browser request cannot undo a commit.

### Order reconciliation and deployment order

On the original four migrations, a local confirmation executed before expiry
and remained uncommitted across the deadline. Another PostgreSQL session saw
`expired`, then saw the original `executed` receipt after commit. The first
read had combined the current clock with a snapshot missing the decision.

`20261219000000_paper_order_reconciliation.sql` replaces only `order_status`
in place. It temporarily grants the migration administrator inherited owner
rights and revokes that grant in the same transaction. The definer, empty search
path, UTC setting and execution grants are preserved.

For an elapsed owner-matched preview with no visible decision, status locks the
same account as confirmation. A separate statement in this volatile function
gets a fresh READ COMMITTED snapshot after waiting. If confirmation committed,
status returns that decision. Otherwise status records a permanent `expired`
decision under the lock. This bookkeeping requires a writable transaction,
even for the status endpoint. It never executes a trade or changes balances.
The two-second lock timeout propagates as SQLSTATE `55P03`. Roll back and
leave recovery open on error. Return results only after commit.

The original order rollout required these migrations in order

1. `20261218000000_paper_order_execution.sql`
2. `20261219000000_paper_order_reconciliation.sql`

An installation with both versions recorded must not reapply them. Review the
[account grant correction](#paper-account-grant-review) separately.

Authenticated users can SELECT only their own `public.paper_trades` and
`public.paper_holdings`. Use the security-invoker functions
`public.paper_trades_page(before_time, before_id)` and
`public.paper_holdings_page(after_symbol)` for pages of at most 50. Omit cursors
initially, then pass the last execution time and preview UUID together in
descending order, or the last exact symbol in ascending C order. Direct owner
SELECT has RLS but does not impose the page limit. Deleting an auth user cascades
through their account, opening entry, previews, decisions, holdings and trades.
There is no automatic history pruning.

### Isolated order tests

Keep the original watchlist project and its volume intact. Verify a local Docker
socket, unused ports 55432 and 55430, and no conflicting `marketsim-order-tests`
container or volume before a fresh run. Stop on unknown state. From the repository
root, use a fresh temporary directory without a hosted link or environment files.

```sh
testroot=$(mktemp -d)
mkdir -p "$testroot/supabase/tests"
sed 's/marketsim-watchlist-tests/marketsim-order-tests/' supabase/config.toml > "$testroot/supabase/config.toml"
cp -R supabase/migrations "$testroot/supabase/"
cp -R supabase/tests/database "$testroot/supabase/tests/"
sed 's/supabase_db_marketsim-watchlist-tests/supabase_db_marketsim-order-tests/' \
  supabase/tests/paper_concurrency.py > "$testroot/paper_concurrency.py"
(cd "$testroot" && supabase db start && supabase test db --local && python3 paper_concurrency.py)
python3 supabase/tests/paper_order_concurrency.py
(cd "$testroot" && supabase stop)
```

Check each command before proceeding. First startup on a fresh volume replays
the migrations. Stopping preserves the test volume. The pgTAP harness uses
transaction-only grants for role switching and rolls back its fixtures. The
race harness checks container, volume, port and migration version. It uses
local socket setup privileges, switches to the restricted role for orders,
observes blocking via `pg_blocking_pids`, checks committed results from separate
sessions and deletes both synthetic users.

Local PostgreSQL 17.11 verification on December 17, 2026 applied all four
migrations. All 201 pgTAP assertions passed (119 orders, 39 accounts, 43
watchlist). Concurrent initialization, competing buys, competing sells,
duplicate confirmation and expiry during a lock wait passed. Tests include
wrong-owner access, direct SQL mutation attempts, rollback after a forced
trade insert failure and reinitialization after trading.

On December 18, the expanded suite passed all 221 assertions (139 orders,
39 accounts and 43 watchlist) on the restored local project. Additional
checks covered role memberships, column grants, null actors and a conflicting
owner setting. All four order races passed again with observed lock waits.
One PostgreSQL session alternated between two synthetic owners with a
conflicting session default across commit and rollback. Foreign requests
returned `not_found`. A rolled-back execution left the preview pending and
both users' balances, shares and trade counts unchanged. This tests session
reuse directly in PostgreSQL. The separate API integration below exercises
the application connection pool.

On December 19, 2026 an isolated PostgreSQL 17.11 upgrade from four to five
migrations preserved a synthetic executed receipt, open preview, cash, shares
and opening funding. A second disposable database replayed all five migrations
from scratch. All 226 pgTAP assertions passed (144 orders, 39 accounts,
43 watchlist), as did concurrent initialization and the restricted-login
FastAPI integration below. The order harness passed on both databases using
temporary copies targeting only the corresponding disposable container.

The new races held an executed confirmation uncommitted across actual expiry.
Separate status sessions observed lock waits. After commit they recovered
the original receipt. After rollback they recorded expiration with no trade.
The timeout case returned SQLSTATE `55P03` without a result while the writer
still held the lock. Foreign status stayed hidden. Repeated confirmations
and status reads after expiry returned identical outcomes, with funding intact.
The separate mocked suites passed 306 backend and 195 frontend tests, including
the HTTP 503 mapping and retention of the recovery reference after local expiry.
Catalog checks confirmed that only the definer and execution role had EXECUTE
on status. The remaining PostgreSQL 17 creator grant to `postgres` had ADMIN
enabled and INHERIT and SET disabled. No hosted checks were performed for
this correction.

### Paper account grant review

On December 24, 2026 a disposable replay through `20261219000000` showed
that `service_role` had all eight PostgreSQL 17 table privileges on both
`public.paper_accounts` and `public.paper_opening_funding`, plus EXECUTE on
`public.initialize_paper_account()`. The account migration left these default
grants intact. This role bypasses RLS. MarketSim has no application use for
these grants. The authenticated owner can read and call the initializer,
which writes as `postgres`. The separate order function owner updates cash
through its own column grants and policies. Foreign keys handle deletion.

The proposed [sixth migration](migrations/20261224000000_restrict_paper_account_grants.sql)
revokes only these table privileges and initializer execution from `service_role`
in one transaction. It changes no data, RLS policies, role attributes, default
privileges or other objects. See [Supabase's Data API grant guidance](https://supabase.com/docs/guides/api/securing-your-api).

**Hosted review pending.** Before separate deployment approval, confirm the
personal project, five prior versions, grants, function ownership and absence
of outside service-role consumers. Check that only
`20261224000000_restrict_paper_account_grants.sql` is pending in the dry run.
Stop on drift. After approval and deployment, verify recorded history and
effective table, column and function privileges (including inherited grants)
against [the account assertions](tests/database/paper_accounts.test.sql).
Preserve the authenticated owner grants, restricted execution roles and
private schema exclusion. Keep trading disabled during this review.

### Local HTTP isolation verification

Use an empty, unlinked temporary directory and the local Docker socket only.
Check for **no** existing `marketsim-paper-security` containers or volumes
and unused ports 56432/56430. Stop on any conflict. The CLI may publish
Postgres on all interfaces, so use a trusted local network. From the repository
root, check each step before continuing.

```sh
testroot=$(mktemp -d)
mkdir -p "$testroot/supabase/tests"
sed -e 's/marketsim-watchlist-tests/marketsim-paper-security/' \
    -e 's/55432/56432/' -e 's/55430/56430/' supabase/config.toml > "$testroot/supabase/config.toml"
cp -R supabase/migrations "$testroot/supabase/"
cp -R supabase/tests/database "$testroot/supabase/tests/"
(cd "$testroot" && supabase db start)
db=supabase_db_marketsim-paper-security
docker inspect -f '{{.Name}} {{range .Mounts}}{{.Name}} {{end}}{{json .NetworkSettings.Ports}}' "$db"
```

Verify the container and volume both match `$db` and the database maps to
56432. The database-only bootstrap reads the legacy `request.jwt.claim.sub`
setting. Apply the official Auth schema migrations **only to this disposable
instance** so `auth.uid()` also understands PostgREST's JSON claims. This
one-shot command uses a synthetic test setting and starts no Auth server.

```sh
GOTRUE_JWT_SECRET="$(openssl rand -hex 32)" docker run --rm --network "container:$db" \
  -e GOTRUE_DB_DRIVER=postgres \
  -e GOTRUE_DB_DATABASE_URL=postgresql://supabase_auth_admin@127.0.0.1:5432/postgres \
  -e GOTRUE_SITE_URL=http://127.0.0.1 -e API_EXTERNAL_URL=http://127.0.0.1 \
  -e GOTRUE_JWT_SECRET \
  public.ecr.aws/supabase/gotrue:v2.197.0 auth migrate
docker pull public.ecr.aws/supabase/postgrest:v16.4
(cd "$testroot" && supabase test db --local)
backend/.venv/bin/python -B supabase/tests/paper_data_api.py
(cd "$testroot" && supabase stop)
```

The [HTTP test](tests/paper_data_api.py) runs PostgREST on loopback inside
the database network namespace, exposing only `public`. It signs short-lived
synthetic test JWTs using an ephemeral key, uses no real accounts or passwords,
and removes its fixtures and HTTP container. It exercises direct PostgREST
paths without the gateway's `/rest/v1` prefix.

On December 24 the five new assertions failed on the original grants. After
the local upgrade all 231 pgTAP assertions passed. Initialization and order
concurrency tests passed with the disposable container and port substituted.
Direct HTTP checks passed for two owners and anonymous requests, including
embedded funding, ledger pages, foreign reads, direct writes and private
schema/RPC denials. Separate SQL sessions verified all six tables were
unchanged after the attempts and empty after user deletion. This covers local
PostgREST with synthetic tokens. Hosted schema exposure, gateway enforcement,
live Auth token issuance and browser execution still require separate checks.

## Paper order API integration

The [FastAPI routes](../backend/README.md#paper-orders--opt-in-backend) use
the account and order functions above. The grant correction preserves their
contracts.

Before any hosted use, separately review the order migration, role ownership,
database TLS trust and Data API permissions. The backend requires a dedicated
`marketsim_order_api` LOGIN with NOINHERIT,
database CONNECT and only `marketsim_execution` membership with SET enabled,
INHERIT and ADMIN disabled. No table access, elevated attributes or other
memberships. The backend checks the session role and grants on new physical
connections. It uses a parameterized function call in a READ COMMITTED
transaction under `SET LOCAL ROLE marketsim_execution`. Keep the login separate
from authenticated clients and from the non-login function owner. Use the
user's own access token and project publishable key for account and paged
ledger reads. Never share execution credentials with a browser.

### Reproduce the local integration test

Use the database-only prerequisites above. Verify an unused local Docker
context, ports 55432 and 55430, and no conflicting `marketsim-order-api-tests`
project. Stop on unknown state. From the repository root, with backend
requirements installed, check each step before continuing.

```sh
testroot=$(mktemp -d)
mkdir -p "$testroot/supabase/tests"
sed 's/marketsim-watchlist-tests/marketsim-order-api-tests/' supabase/config.toml > "$testroot/supabase/config.toml"
cp -R supabase/migrations "$testroot/supabase/"
cp -R supabase/tests/database "$testroot/supabase/tests/"
(cd "$testroot" && supabase db start && supabase test db --local)
PYTHONPATH=backend backend/.venv/bin/python backend/tests/local_paper_orders.py -v
(cd "$testroot" && supabase stop)
```

The opt-in script checks the Docker socket, container, volume, port, latest
migration and absence of users. It creates a synthetic owner and temporary
local login with a random password through the container socket. Setup and
inspection use local administrative privileges. The application uses only
the restricted login. Cleanup removes the owner and login after pool shutdown.
If interrupted, inspect the disposable project before reuse. Stopping preserves
its volume. Do not use a linked project, real users or hosted credentials.

On December 18, 2026 a fresh isolated replay and all 221 pgTAP assertions
passed. The existing initialization and order concurrency scripts also passed
with only the temporary container name substituted. The standalone backend
test exercised a buy, a sell, insufficient cash and shares, duplicate
confirmation, foreign status denial and receipt reconciliation. The buy and
sale left two trades, no holdings, unchanged opening funding and `100000.00`
USD cash. Direct account reads by the execution role failed as intended.
Cancellation returned a clean connection with the same PostgreSQL process ID.

The harness mocked Auth, discovery, quotes and Data API HTTP calls. It fed
real PostgreSQL page-function JSON through the mocked transport. See the
[separate HTTP verification](#local-http-isolation-verification) for later
local PostgREST coverage.
