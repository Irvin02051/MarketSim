# Local watchlist schema and isolation tests

This directory contains versioned watchlist migrations and real PostgreSQL/pgTAP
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
transaction. A repeated call never updates cash. Future trades would need a
separate atomic operation. No order execution exists here.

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

Hosted deployment, authenticated browser checks and live PostgREST response
verification remain pending.
