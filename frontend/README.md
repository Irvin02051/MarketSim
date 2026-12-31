# MarketSim frontend

React dashboard with demo data, stock discovery, charts and research. Supabase
authentication enables personal watchlists and paper accounts. Simulated orders
are a separate private-testing option. The dashboard portfolio stays fictional.

## Run both servers (separate terminals)

Backend terminal, using the existing virtual environment:

```sh
cd /Users/irvin/Documents/MarketSim/backend
source .venv/bin/activate
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

See [backend setup](../backend/README.md) if the virtual environment is missing.

Frontend terminal:

```sh
cd /Users/irvin/Documents/MarketSim/frontend
# Create configuration only if absent; never overwrite existing settings.
if [ ! -e .env.local ]; then cp -n .env.example .env.local; fi
npm run dev -- --port 5173 --strictPort
```

Open http://localhost:5173/dashboard or http://127.0.0.1:5173/dashboard.
The local configuration must set `VITE_API_BASE_URL` to the backend's HTTP(S)
base URL. Trailing slashes are supported. Do not include credentials, a query,
or a fragment in this URL. Restart Vite after changing environment settings;
production bundles must be rebuilt. All `VITE_` values are public browser
configuration: never put passwords, tokens, or secret keys there.
`.env.local` is ignored; `.env.example` contains a public local API URL and blank
optional public authentication settings.

If a port is occupied, do not stop another project's server. For the backend,
choose another free port and update your local API URL, then restart Vite.
The frontend requires port 5173 for the current CORS allowlist; `--strictPort`
prevents Vite from silently switching to an unapproved port.

## Verify the connection manually

1. With both servers running, open `/dashboard`. Service status should change
   from “Checking connection…” to “Connected”.
2. Stop only your backend using Control-C in its terminal. Select “Check
   connection”. Expect “Unavailable”; the sample dashboard remains usable.
3. Restart your backend using the same command and select “Retry”. Expect
   “Connected”. There is no periodic polling.
4. Tab to the check/retry button and activate it with Enter or Space. Check
   visible focus, live announcements with a screen reader, and narrow mobile
   layouts for wrapping and overflow. The button is disabled while checking.

Requests time out after five seconds. Missing/invalid configuration, network
failures, HTTP errors, and invalid health JSON produce concise status messages.
Leaving the dashboard cancels the request and clears its timeout. React
StrictMode may start and cancel an extra mount check during development.
The check confirms API responsiveness only, not database or market-data health.

## Checks

```sh
npm run lint
npm test
npm run build
```

The research API helper has mocked tests using Node’s built-in test runner and
TypeScript stripping (validated on Node 22.14.0; no added test dependencies).
These tests cover validation, success, unavailable evidence, clarification, HTTP
errors, network errors, malformed responses, and cancellation. Historical evidence
also has rendered-HTML tests using the installed TypeScript compiler and React
server renderer. These assert real component output and text escaping, but do not
mount an interactive page or replace browser layout, keyboard, and screen-reader checks.
Stop each server with Control-C in its own terminal; run `deactivate` in the
backend terminal afterward.


## Stock Research Assistant

Open `/research` directly or choose **Stock research** on the dashboard. The
quote and historical example buttons fill the textarea without submitting. Only a user submission
sends `{"question":"..."}` to `/api/research/agent`, using the existing
`VITE_API_BASE_URL`. Gemini keys stay exclusively in backend configuration.
Supported research covers AAPL, MSFT, and NVDA quotes, reported daily ranges,
percentage changes, and historical price change, SMA20/SMA50, and adjacent-return
volatility. History is fictional, covering 2024–2025; questions should include
explicit start/end dates. Predictions are unsupported. This is educational research,
not financial advice.

The client validates the fields it displays and rejects malformed responses.
It renders findings as plain text and never calculates new research metrics.
HTTP 200 does not guarantee an answer: unsupported, clarification, quota,
timeout, and unavailable outcomes are shown explicitly. Available evidence,
source labels, trading dates, fetch timestamps, limitations, and symbol errors
remain visible even if the explanation is unavailable. Fictional quote metadata
always triggers a prominent demo label. Tool activity is collapsed by default.

The main heading and live announcement use the backend's **overall `status`**.
For historical-only success, `status="answered"` takes precedence over the old
quote compatibility explanation (`historical_answer_available`). That notice is
replaced with a historical success message; genuine clarification and unavailable
outcomes retain their own safe message. Quote-only and mixed results remain supported.
The current client requires the additive fields provided by the merged backend;
responses missing them fail safely instead of silently dropping historical data.

Historical findings are backend-rendered plain text with evidence-reference links
to per-stock cards. Cards display exact Decimal strings, units, actual windows and
observation counts for all four metrics. There is no conversion of metric values
to JavaScript numbers and no client calculation of metrics, comparisons or signals.
Long values can wrap inside cards. Unavailable metrics show their reason and available
observation count, never a substituted zero. Empty/partial coverage, requested and
returned ranges, source, fetch time, unknown adjustment basis, and limitations remain
visible even when final analysis fails. Quote and historical sections are distinct:
the fictional fixtures are separate datasets.

Price change excludes dividends. Volatility uses 20 returns from 21 observations,
is not annualized, and does not establish overall safety. These metrics describe
fictional observations, not actual performance or forecasts. No actual exchange
calendar or adjustment information is invented.

Tool activity counts both outcome arrays and groups them by type, with validated
historical date ranges. It does not invent a chronological ordering across arrays.
Observed tool-request counts can exceed executed outcomes when a batch is rejected.
Invalid arguments can have no validated symbols/dates. Singular/plural labels reflect
the actual counts.

Research has a 35-second browser timeout, separate from the unchanged five-second
health timeout. Submissions are blocked while pending; there is no auto-submit,
retry, mount request, or polling. Leaving the page aborts the browser request and
clears the timer. Late responses cannot replace a newer attempt. Browser
cancellation does not guarantee backend cancellation; work may still be running.
The backend CORS allowlist permits GET, POST, and Content-Type for the existing
localhost/127.0.0.1 frontend origins on port 5173, without credentials.

### Manual browser checks

1. Start the backend with research disabled and fictional data (no keys needed):
   `RESEARCH_ENABLED=false MARKET_DATA_PROVIDER=demo .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
   from `backend/`. Start the frontend with `npm run dev -- --port 5173 --strictPort`.
2. Open `/research`. Confirm no research request on mount. Tab through the
   navigation, labeled textarea, both example buttons, and submit; activate each example
   and confirm it only fills the field without a request. Submit once and expect the safe unavailable
   response from the disabled backend. Blank or oversized input must not send a request.
3. Check a narrow mobile viewport and desktop for wrapping, visible keyboard focus,
   and expandable tool activity. Verify loading and error announcements with a
   screen reader. Stop the backend and submit to check the network error.
4. With research still disabled, use the browser's Network response overrides for
   `POST /api/research/agent` to supply HTTP 200 mocked responses matching the submitted
   question. `tests/research.test.mjs` contains historical, mixed, unavailable, empty,
   partial and malformed fixtures. Confirm historical-only success says “Research
   findings”, with no legacy “Clarification needed” notice. Follow each `hm` evidence
   link to its card, check exact decimal strings and dates, then expand tool activity.
   Mixed results must show separate quote/historical sections. Failed analysis must
   retain evidence; empty history must show unavailable reasons; partial history must
   retain its limitations. Malformed data must show a safe error.
5. Test at 320px and desktop width, including a 634-digit metric string: no horizontal
   page overflow, clipped values or inaccessible evidence links. Tab/Enter/Space through
   example buttons, submit, evidence links and activity summary. Delay a mocked response
   to verify all submission/example controls stay disabled; navigate away and confirm
   no stale result appears. Browser automation was unavailable during implementation;
   these interaction, mobile and screen-reader checks remain manual. The rendered-HTML
   tests do not establish them.
6. For **one later user-triggered live-Gemini request**, stop the old backend and
   restart from `backend/` with your locally configured ignored `.env`:
   `RESEARCH_ENABLED=true MARKET_DATA_PROVIDER=demo .venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000`
   Open `/research`, select the historical example, then explicitly submit once. This calls
   Gemini with fictional historical evidence; review the outcome, cards and tool activity.
   No live request was executed for this milestone. Keep the server on loopback;
   there is no real authentication or daily spending cap.

## Fictional stock-history charts

Open `/stocks/AAPL`, `/stocks/MSFT`, or `/stocks/NVDA`, or follow a symbol link in
the dashboard's sample watchlist. Its sample prices remain separate from history.
The chart uses the existing `VITE_API_BASE_URL` and GET history endpoint, with no
API keys or model requests. Run the backend with research disabled and demo data
as described above; history itself is always fictional regardless of quote-provider
configuration.

Recharts 3.10.1 and react-is 19.3.0 were added, matching installed React 19.3.0.
The [official installation guide](https://recharts.github.io/en-US/guide/installation/)
recommends npm; the [official README](https://github.com/recharts/recharts#installation)
requires react-is to match React. Recharts' published peer dependencies support
React 19. No existing dependency versions were upgraded.

`src/lib/history.ts` centralizes the fixed fixture bounds, 2024-01-01 through
2025-12-31. A test checks the anchor against the backend contract. All date-only
values use UTC. Ranges end at **December 31, 2025**, never today:

| Range | Inclusive start | Inclusive end |
| --- | --- | --- |
| 1W | 2025-12-25 | 2025-12-31 |
| 1M (default) | 2025-12-01 | 2025-12-31 |
| 3M | 2025-10-01 | 2025-12-31 |
| 1Y | 2025-01-01 | 2025-12-31 |

1W covers seven calendar dates. Other ranges subtract one/three/twelve calendar
months, clamp to a valid day in the destination month, then add one day for the
inclusive start. These are not fixed 30/90/365-day windows. No intraday range is
offered. The numeric time axis preserves elapsed-time spacing; straight lines
connect observations without smoothing or inventing measured intermediate prices.
Empty results show a message; a single observation shows a dot. The expandable
HTML table is an alternative to the chart. Closing prices are USD, adjustment is
unknown, and backend limitations and coverage warnings remain visible.

The client validates consumed metadata, date ordering, uniqueness, bounds, and
finite positive closing prices. It rejects malformed data rather than sorting,
deduplicating, or filling gaps. Each response must match the requested symbol and
range. Symbol/range changes unmount the previous result immediately and abort its
request; cleanup also prevents obsolete completions from updating the page.
Requests time out after ten seconds. Retry is manual; there is no polling or
automatic retry loop. React StrictMode can start and cancel an extra mount request
in development.

### History browser checks

1. Start the local demo backend with research disabled. Open `/dashboard` and
   follow each symbol link; verify the prominent fictional banner and 1M default.
2. Switch symbols and all four ranges, including rapid changes under network
   throttling. Confirm the requested/returned dates, spacing, tooltips, selected
   buttons, and absence of the previous stock's chart during loading.
3. Check desktop and 320px mobile widths for clipped prices or horizontal overflow.
   Tab through navigation, selector, range buttons, chart and table summary; verify
   visible focus, keyboard chart exploration and status announcements. Expand the
   data table and compare date/close values with the tooltip.
4. Visit `/stocks/TSLA`: no history request should be sent. Stop the local backend
   to check the network error and manual retry. Use browser response mocks for
   empty/one-point/partial results, malformed data, HTTP errors and delayed requests
   exceeding ten seconds. Preserve matching requested-range metadata in mocks.
5. The fixed UI ranges lie inside coverage, so empty and partial states normally
   require mocks. Browser automation was unavailable during this milestone;
   rendering, mobile, keyboard, and screen-reader checks still require manual review.

History helper tests run with `npm test` alongside the research tests and need no
server or credentials. The production build was run with a temporary configuration
outside the repository setting `envDir: false`, so no actual `.env` files were read.

## Authentication session foundation

The root `AuthProvider` supplies `useAuth()` with `loading`, `signed_out`,
`signed_in` (session and user), or `unavailable`. This is UI state only, not backend
authorization. Login/signup forms now call Supabase, with confirmation handling and
a dashboard sign-out control. Demo routes and API clients remain public: no
backend verification is implemented; `/account` now has frontend route protection. No auth error banner is added
to demo pages.

Optional public configuration names are `VITE_SUPABASE_URL` and
`VITE_SUPABASE_PUBLISHABLE_KEY`. Use the project's HTTPS root URL and current
`sb_publishable_...` key. The example leaves both blank. Missing/invalid values,
inaccessible browser storage, or client creation errors produce unavailable state.
Invalid configuration never creates an SDK client. Syntax checks cannot establish
whether a project/key exists or is accepted by Supabase. Never put secret/service-role
keys, database passwords, JWT signing secrets, or provider credentials in React.

One lazy client uses native `window.sessionStorage`, SDK persistence and automatic
refresh. No custom storage or refresh loop is implemented. Sessions survive reloads
within the tab's browser session; tab duplication/browser session restoration can
copy or restore this storage. Closing a tab is not server-side logout. Storage is
accessible to same-origin JavaScript and is not protection against XSS. Remember me
is unavailable and its checkbox has been removed. Automatic URL session detection
remains disabled; only the dedicated callback handles confirmation tokens.

The provider subscribes before `getSession()`. Callbacks synchronously publish state
without additional auth calls. New auth events supersede pending initialization,
including errors. Late INITIAL_SESSION events cannot overwrite completed initialization
or newer events. Cleanup unsubscribes and ignores late results/callbacks; Strict Mode
effect remounts reuse the client with a fresh observer. Raw errors are never exposed
or logged. The separate context/hook module keeps component exports separate.

Supabase JS 2.118.0 requires Node >=22 and has no React peer dependency. Installation
was checked against Node 22.14.0 and React 19.3.0 without upgrading existing packages.
Official documentation consulted October 20, 2026:
[initialization](https://supabase.com/docs/reference/javascript/initializing),
[session retrieval](https://supabase.com/docs/reference/javascript/auth-getsession),
[subscriptions and cleanup](https://supabase.com/docs/reference/javascript/auth-onauthstatechange),
and [runtime support](https://github.com/supabase/supabase-js#support-policy).

Auth tests use mocked clients/storage and the same observer invoked by the React
effect. They cover initialization, events, cleanup/remount races, and redacted failures
without real keys or network calls. They do not replace mounted browser tests.
Later manual checks should confirm unchanged demo pages without configuration,
browser session-storage behavior, and restoration/refresh with the connected forms.

To validate without loading actual `.env` files, run `npm test` and `npm run lint`.
For the build, use the existing temporary-config approach from `frontend/`:

```sh
set -e
validation_dir=$(mktemp -d /tmp/marketsim-vite.XXXXXX)
validation_config="$validation_dir/vite.config.mjs"
cat > "$validation_config" <<'CONFIG'
import config from '/Users/irvin/Documents/MarketSim/frontend/vite.config.ts'
export default { ...config, envDir: false }
CONFIG
env -i PATH="$PATH" HOME="$HOME" npm run build -- --config "$validation_config"
```

Use a clean validation shell without exported application credentials: `envDir: false`
disables environment-file loading, but Vite still sees exported shell variables.


## Login, signup, confirmation and local sign-out

Forms reuse the single client and call `signInWithPassword` or `signUp`. Existing
name, email, password, confirmation, educational acknowledgment, and visibility
controls remain. Submission disables fields and uses a synchronous request gate;
password fields clear immediately after starting a valid submission. Unmounted
pages ignore late results. Raw provider errors never enter UI messages or logs.
Successful password login navigates to `/dashboard` with history replacement.
Signup/callback success retains its fixed dashboard link; no external redirect
or query-supplied destination is used. No-session signup results use a
neutral check-email message, including obfuscated existing-user responses. They
do not establish that an account was created. `full_name` is sent as user metadata:
it is user-editable display data, never authorization. There is no profile table.

The client explicitly retains the browser implicit flow. The trusted public
`VITE_AUTH_CALLBACK_URL` must be an absolute same-origin `/auth/callback` URL,
without credentials, query or fragment. HTTPS is required except for loopback
localhost/127.0.0.1/IPv6 development. Missing/invalid callback configuration blocks
signup, while configured password login still works. The callback removes the
query and fragment from browser history before processing; it accepts only signup
bearer-token fragments and calls SDK `setSession` once per page mount, sharing the
promise during Strict Mode effect replay. Automatic URL detection stays disabled,
so the SDK cannot process the same tokens twice. PKCE codes, recovery callbacks,
missing/duplicate token fields, provider errors, and query redirects fail safely.
The SDK validates/restores the session and publishes auth events to the provider.
Reloading a consumed callback shows a safe failure; use the login link to continue.
Tokens are never placed in UI messages or custom storage. Implicit callback tokens
exist briefly in the browser fragment; keep this page free of third-party scripts.

Signed-in dashboard visitors can sign out with `signOut({ scope: 'local' })`.
Success navigates to `/login` with history replacement and router state carrying
a fixed “Signed out successfully.” status announcement. A new login attempt clears
both the announcement and its router state, even if form validation fails.
Sign-out failures stay on the dashboard with a safe retryable error.
Signed-out demo visitors retain navigation.
Existing access tokens can remain valid until expiry, even after local sign-out.
Dashboard balances remain fictional and are not a user's personal portfolio.
Password recovery is explicitly unavailable. The educational acknowledgment is
not presented as a legal terms or privacy policy.

### Supabase dashboard setup for a later manual test

1. Use a hosted project with Email provider/signup enabled. Enable Confirm email
   to test the confirmation path. No service-role or signing secret is needed.
2. Under Authentication → URL Configuration, set Site URL to
   `http://localhost:5173` and add the exact redirect
   `http://localhost:5173/auth/callback`. Use this origin consistently. If using
   `127.0.0.1`, use its corresponding Site URL, allowlist entry and frontend setting;
   the callback setting must match the browser origin.
3. Keep the standard confirmation email link using `{{ .ConfirmationURL }}`.
   Custom token-hash/PKCE/recovery templates are not this callback's contract.
4. Default SMTP is restricted to organization-team addresses and currently two
   emails/hour; configure custom SMTP for other recipients. Do not share SMTP
   passwords or other secret values. Email delivery/account configuration are not
   verified by mocked tests.
5. Locally configure the public project URL and publishable key plus
   `VITE_AUTH_CALLBACK_URL=http://localhost:5173/auth/callback`, then restart Vite.
   The tracked example intentionally contains blank placeholders. Never paste
   passwords, session tokens or secret keys into chat or frontend configuration.

Manual checks: pending signup/email delivery, confirmation success and expired
links, incorrect-password errors, login and session restoration after reload,
local sign-out success/failure, duplicate-click/loading behavior, keyboard focus,
password visibility and mobile layout. Check unconfigured forms and anonymous
demo access too. Auto-confirm projects can return a signup session directly; that
branch is mocked without changing hosted project settings. No live requests were
made during implementation.

Official references consulted for this integration:
[signup](https://supabase.com/docs/reference/javascript/auth-signup),
[password login](https://supabase.com/docs/reference/javascript/auth-signinwithpassword),
[implicit flow](https://supabase.com/docs/guides/auth/sessions/implicit-flow),
[setSession](https://supabase.com/docs/reference/javascript/auth-setsession),
[redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls),
[sign-out](https://supabase.com/docs/guides/auth/signout), and
[SMTP restrictions](https://supabase.com/docs/guides/auth/auth-smtp).
Installed SDK 2.118.0 was inspected; no dependency changes were needed.

`auth-forms.test.mjs` covers mocked SDK outcomes, trusted redirect validation,
callback cleanup/deduplication, local sign-out and duplicate submission gating.
It also renders actual form/dashboard components to static HTML, checking visible
controls and demo wording. These are helper and server-rendered HTML tests, not
mounted browser interaction tests; manual checks above remain necessary.


Authentication feedback separates generic login rejection from connection/service
failures and missing configuration. It never echoes provider messages or reveals
whether an account exists. Expired/used confirmation-link wording appears only
on the callback page. Signup pending behavior and sessionStorage are unchanged.
The navigation regressions execute actual component handlers with mocked React
hooks/router/SDK responses; they are handler-level interaction tests, not mounted
React DOM/browser tests. Helper and static HTML checks remain separate. Manually
verify replacement navigation/Back behavior, screen-reader sign-out feedback,
notice clearing on a new attempt, and staying on the dashboard after failed logout.


## Protected account page

`/account` is the first frontend-only protected route. `RequireAuth` uses the
existing provider: loading renders a polite status without redirecting or mounting
account content; signed-out state replaces the route with `/login`; unavailable
state renders safe login/demo links without a redirect loop. Signed-in state renders
the account page. Every auth state change re-evaluates the guard, withholding the
account page on session loss or sign-out. It never caches a previous user's details.

The page displays the email as escaped React text, never tokens or session objects.
Saved research and portfolios are not connected; personal saved symbols are now available at `/watchlist`. It links
back to the public demo dashboard, which shows an Account link only when signed in.
The existing dashboard, research and stock-history routes remain public and fictional
labels are unchanged. Existing dashboard sign-out and its login success notice remain.

A guard redirect preserves exactly `/account` or `/watchlist` in router state `returnTo`. Successful password
login returns there with replacement only for those exact strings; missing, external,
encoded, query/fragment-bearing or other destinations fall back to `/dashboard`.
Ordinary login still goes to `/dashboard`. Signup/confirmation behavior is unchanged.

This guard is UI behavior, not backend authorization. Browser sessions can be
modified, and public APIs remain directly callable. Future private endpoints must
independently verify tokens and enforce ownership. No database or profile records,
new dependencies, backend changes, or persistence changes are included.

Validation uses mocked SDK/auth state and the existing environment-isolated build.
Account tests statically render actual components and check redirect intent, loading,
unavailable state, escaped email, and subsequent renders after session loss. Login
return tests execute component handlers with mocked hooks/router. These are not
mounted React DOM/browser tests. Manually check direct signed-out `/account` access,
login return and Back behavior, refresh while session initialization is pending,
unavailable configuration, session loss, email wrapping, keyboard focus, and continued
anonymous access to `/dashboard`, `/research`, and `/stocks/AAPL`.

## Explicit backend identity check

On `/account`, **Verify backend identity** performs one GET `/api/me`. Nothing
runs on mount and there is no polling or automatic retry. The helper reuses
`VITE_API_BASE_URL` and its path-prefix convention, requiring HTTPS except exact
localhost, 127.0.0.1, or IPv6 loopback hosts. It obtains the current session from
the existing SDK client; SDK refresh and sessionStorage behavior are unchanged.
Only the access token is sent in Authorization, with cookies omitted, caching
disabled, and redirects rejected. Never place a token in a URL.

A ten-second overall timeout bounds session acquisition, fetch, and body reading.
SDK session acquisition cannot itself be cancelled, but its late result cannot
start a fetch after cancellation/timeout. Checks are cancelled on unmount, sign-out,
or account replacement. The keyed per-user check clears old verification immediately.
A synchronous gate prevents duplicate submissions. Success requires a valid UUID
matching both the requested session user and the backend result; the UUID is not
shown. Success is a completed check, not permanent authorization. Each future
private request must authenticate independently.

Feedback distinguishes 401/login required, 503/service unavailable, configuration,
network/redirect failure, timeout, malformed data, and identity mismatch. Failures
do not sign the user out. Retry is explicit. Existing demo access stays public.

Manual verification (not performed automatically):
1. Keep the existing frontend Supabase URL, publishable key and callback URL for
   the same project. Set `VITE_API_BASE_URL=http://127.0.0.1:8000` locally.
2. In backend local configuration set `SUPABASE_URL=https://<project-ref>.supabase.co`
   and `SUPABASE_PUBLISHABLE_KEY` to that project's publishable key, never a secret
   or service-role key. Stop an old backend before restarting. From `backend/`,
   if using your local `.env`, run:
   `MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false .venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000`
3. From `frontend/`, run `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`.
   Restart Vite after configuration changes. Log in through the existing form,
   visit `/account`, and click Verify backend identity. No copying of tokens is
   needed. Expect accessible progress followed by Backend identity verified.
4. Check keyboard operation, explicit retry after stopping/restarting the backend,
   and removal of feedback after sign-out or switching accounts. Confirm public
   demos still work. Do not share network headers, tokens, or session storage.

Tests mock session access and fetch, exercise the actual helper and cancellation/
submission controller, and statically render the account page. They are not mounted
browser tests. Real Supabase verification, CORS, and browser interactions still
require the manual check. Use the environment-isolated build procedure above.


## Personal watchlist

`/watchlist` is protected by the existing session guard and linked as **My watchlist**
from Account and the signed-in dashboard. The dashboard's fictional sample watchlist
is unchanged. Saved symbols are not holdings or recommendations. Stock links open
the existing fictional historical charts. Creation dates display in UTC.

Use the existing frontend Supabase public configuration and `VITE_API_BASE_URL`;
no new settings or keys are needed. The backend must use the same personal Supabase
project and its publishable key, with the reviewed watchlist migration deployed,
Data API enabled and public exposed. Never use administrative credentials in React.
The backend remains responsible for identity verification and database RLS for ownership.

The page loads once per authenticated mount and supports explicit Refresh/retry,
Add AAPL/MSFT/NVDA, and Remove. Each operation obtains a current SDK session and sends
only its access token in Authorization, never a user_id or a token in a URL/body.
The helper reuses the identity helper's trusted backend URL validation: HTTPS except
explicit loopback development hosts. Requests omit cookies, reject redirects, and
use no-store. A 12-second total deadline includes session lookup, fetch and body reading,
slightly longer than the backend's ten-second deadline. DELETE 204 is not parsed as JSON.
Responses validate supported symbols, unique list entries, and timezone-aware timestamps.

One synchronous gate serializes reads and writes; no polling or automatic write retries
are used. Confirmed mutations update the list. POST 409 says already saved and requests
an explicit refresh. A timed-out or otherwise uncertain write may have completed;
further mutations remain blocked until Refresh succeeds. Refresh failures preserve that
warning. Authentication, permission, configuration, malformed-response, network and service
failures have safe feedback; they never trigger automatic global sign-out.

Per-user keyed content and cleanup remove old rows on identity changes. Synchronous SDK
subscriptions cancel pending work on sign-out/account changes, preventing a delayed session
lookup from sending an old token. Cleanup aborts work and unsubscribes; Strict Mode effect
replay creates a fresh controller. Requests already sent before cancellation cannot be
undone; the next mount reloads server state. SessionStorage and SDK refresh remain unchanged.

Tests use mocked session/fetch calls, controller lifecycle tests, actual static React HTML,
and existing login handler tests with mocked hooks/router. They do not mount a browser DOM
or prove live Data API integration. Run `npm test`, `npm run lint`, and the fail-fast,
environment-isolated production build documented above. No live requests are part of tests.

### Manual personal-watchlist checks (not run automatically)

1. Use the existing local frontend configuration for personal project
   `qptlizibcvoswotrdhrh` and `VITE_API_BASE_URL=http://127.0.0.1:8000`. Keep the backend
   configured for that same project using its publishable key. Stop any old backend;
   from `backend/`, start it with
   `MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false .venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000`.
   From `frontend/`, run `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`.
   These are manual commands only; automated validation never loads environment files.
2. Signed out, visit `http://127.0.0.1:5173/watchlist`. Log in through the existing form;
   confirm return to `/watchlist` and replacement navigation. Normal login still opens
   `/dashboard`; `/account` return and public demo routes still work.
3. With an existing test account, confirm empty state if nothing is saved. Add AAPL,
   Refresh and reload to confirm persistence. Add AAPL again for friendly duplicate
   feedback, Refresh, remove it, and reload to confirm removal persists. Follow a stock
   link and verify that the chart is clearly fictional.
4. Using two existing test accounts, verify separate saved items; each can independently
   save AAPL. Sign out through the dashboard between accounts. Confirm previous account
   rows never flash on the new account, including with network throttling and a pending
   request. Do not copy tokens or headers into chat, shell commands, or logs.
5. Stop the backend and test safe failure and explicit retry after restarting. For an
   uncertain mutation, confirm the warning and that changes stay disabled until a
   successful Refresh. A lost response can leave a completed write: inspect the refreshed
   list before repeating it. Use browser mocks/throttling to exercise this reliably.
6. Check Tab/Enter operation, visible focus, loading and error announcements, per-symbol
   Remove labels, and a narrow mobile layout. Verify Account/My watchlist navigation and
   that the dashboard sample list remains fictional and separate.

## Quotes on the personal watchlist

Each saved symbol mounts its own quote panel after membership loads. A confirmed Add
mounts the new symbol's panel; unrelated renders and changes to other symbols keep
existing panels mounted without refetching. **Refresh saved symbols** reloads membership
only. Use **Refresh quote** (or **Retry quote**) on an individual item to request its
quote again. There is no polling, automatic retry, or persistent frontend quote cache.
Leaving the page or switching accounts discards the component's displayed quotes.

Quotes come only from the public backend `GET /api/stocks/{symbol}/quote`, using the
existing `VITE_API_BASE_URL` and trusted HTTPS/explicit-loopback URL validation.
Quote requests contain no user token, cookies, or provider key, reject redirects,
and use no-store. A twelve-second total deadline includes response-body reading.
Each panel permits only one active request; removal, unmount, or account replacement
aborts it and ignores late completion. Strict Mode cleanup/replay cancels the first
request and creates a fresh controller. Already-sent public requests may still finish
on the backend, which shares in-flight provider work between callers.

The full quote contract is checked: matching supported symbol, USD currency, finite
numbers, positive ordered low/price/high, integer nonnegative volume, real dates,
timezone-aware fetch time, boolean cache flag, and recognized provenance pairs.
Volumes beyond JavaScript's safe integer range are rejected rather than rounded.
`change_percent=2.5` displays as `+2.5%`, not 250%; changes carry explicit signs and
zero remains zero. Error/missing values are never replaced with zero or demo data.

Demo responses prominently say **Fictional demo quote**. Provider responses say
**Provider quote — end-of-day data**, not live or real-time. The trading date and
backend fetch timestamp are separately labeled: fetch time does not establish market
freshness. Standalone demo quotes and fictional historical chart fixtures are separate
and need not reconcile. Saved symbols are not holdings or trading recommendations.

The existing backend caches successful quotes for six hours per process and shares
concurrent requests for a symbol. Its live-provider attempt budget is twenty per rolling
24 hours per process; failed attempts count. Refresh can therefore return a cached
quote with its original fetch timestamp. The UI displays the backend cache-hit flag
and does not bypass that cache or change provider behavior.

Quote failures, including rate limits, affect only the corresponding panel. Membership,
Remove, and other symbols' successful quotes remain usable. Refresh clears old quote
values before requesting again; a refresh failure shows a safe error and explicit Retry,
not previously fetched numbers. Saved-symbol persistence, authentication, uncertain-write
recovery, historical links, and the dashboard's fictional sample watchlist are unchanged.

### Manual quote checks

1. Use the existing personal-watchlist setup above, restarting the backend with
   `MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false` while retaining its existing
   Supabase configuration. Start the frontend as documented and log in normally;
   no copying tokens is necessary. Save AAPL, MSFT, and NVDA on `/watchlist`.
2. Confirm all three show fictional labels, reported USD prices and signed daily
   amount/percentage changes, a trading date, source, and a separately labeled backend
   fetch timestamp. AAPL's fixture change is +2.5%, MSFT's is -1%, and NVDA's is +10%.
3. Refresh one quote; cached data is allowed and may retain its fetch timestamp.
   Refresh saved symbols and confirm unchanged symbols do not refetch quotes. Add/remove
   symbols, reload the page, and switch between existing accounts; verify saved membership
   and that previous account panels disappear. Chart links must retain fictional-history
   labels. Under throttling, remove a pending item or sign out and check for stale flashes.
4. For a real local outage check, stop the backend after membership loads, refresh a quote,
   and verify safe error/retry. Restart and retry. Removal cannot succeed during a backend
   outage, but a quote failure must not itself disable the Remove control.
5. Separately use browser request mocks to fail only one quote (429, 502/503, malformed
   response, or a stalled body). Verify other panels still display, saved membership stays,
   and Remove remains enabled unless a membership operation itself is busy or uncertain.
   These partial-failure scenarios are mocked, not live-provider verification.
6. Check keyboard access, visible focus, status/error announcements, per-symbol refresh
   labels, and 320px layout. No provider request is needed to verify the demo presentation.

Automated quote tests use mocked fetches, parser/controller tests, static React HTML,
and a mocked-hook effect harness for cleanup/replay and unchanged-symbol renders.
Watchlist static tests inject a quote error while asserting membership and Remove remain.
These are not mounted browser interaction tests and do not establish live-provider
freshness or browser accessibility. Use the existing fail-fast environment-isolated
build procedure; actual environment files are not loaded during automated validation.

## Confirmed save from research

Research results now offer one **Save an analyzed stock** panel below the evidence.
Choices come only from the validated quote evidence's symbol and historical evidence's
provenance symbol, deduplicated in AAPL/MSFT/NVDA order. Questions, model prose, errors,
and tool arguments never supply choices. Valid evidence remains eligible even when
explanation generation failed or historical observations/metrics were unavailable;
the panel retains fictional, empty-history, partial-coverage and unavailable-analysis
notices. Saving a symbol is not a trade, recommendation, or claim of complete analysis.

Select a symbol, choose **Review save**, then explicitly choose **Confirm add**.
Result arrival, selection, Review and Cancel cause no write and no membership fetch.
Cancel restores focus to Review. Confirmation focuses its heading; completion/error
feedback is announced. Saving disables duplicate confirmation and selection changes.
Only a validated 201 response announces saved; 409 reports already saved. My watchlist
links to the existing personal list. Research evidence remains visible after save failures.

The action is bound to the current research generation, result object, selected symbol,
and internal account identity. Every new research submission increments the generation,
including repeated identical questions and invalid submissions. New results, account
changes, sign-out and unmount invalidate confirmation, abort pending requests, and ignore
late responses. Synchronous SDK auth callbacks invalidate without additional auth calls;
Confirm rechecks its binding and reuses requestWatchlist's independent SDK session check.
The existing helper's safe URL validation, twelve-second total deadline, per-request Bearer
header and response validation are unchanged. Tokens/account details never go to Gemini,
URLs, logs or custom storage. There is no model write tool or changed agent loop.

Signed-out visitors see a login link with no saved/resumed action. Loading/unavailable auth
states cannot save; public research stays usable. Login still uses the existing navigation
rules and does not automatically return to or execute a research action.

Definite failures require another Review and Confirm. Uncertain writes (including a sent
request timing out or returning an unverifiable result) block that symbol's action for the
current result/account. Open My watchlist and **Refresh saved symbols** to check whether it
completed before deciding to retry there. Changing selection away and back does not clear
the block. There are no automatic retries or automatic global sign-outs. A new research
result or a remount starts a fresh UI context, not proof that an earlier write failed.
After Confirm, browser cancellation/navigation is not rollback: the server may have completed
the save. No obsolete success is displayed in another account or research result.

### Manual confirmation checks

Use the existing personal project/frontend/backend setup documented above, with demo market
data and the already configured research service. These checks are manual, not executed by
the test suite; research submission may call Gemini.

1. Signed out, collect research and verify the login message. Log in normally: no save
   should resume. Check authentication loading/unavailable states with browser mocks while
   research remains public. Return to research and submit again if needed.
2. Collect quote-only, historical-only and mixed evidence, including overlapping symbols.
   Verify choices come from evidence and appear once each. Check fictional labels and
   unavailable/empty/partial-history notices; do not treat missing metrics as analysis.
3. Select a symbol, Review, then Cancel. Verify no POST in browser request counts (do not
   copy headers/tokens). Review again and Confirm; verify one POST and saved feedback,
   then visit My watchlist and refresh. Repeat for friendly already-saved feedback.
4. Open a confirmation and change selection or submit another research question, including
   the identical question. Verify the old confirmation cannot submit. With two existing
   accounts, check sign-out/account switching and that confirmation never transfers.
5. Use mocked delayed session/fetch responses for account changes, new results and unmount
   during a pending save. Confirm late completion cannot announce success for another
   context. A real submitted write may still finish; inspect My watchlist before retrying.
6. Use browser response mocks for 401/403, 503, malformed 201 and timeout. Research evidence
   must remain visible. Definite failures require re-review; uncertain writes show no success,
   block immediate retry for that symbol, and direct to My watchlist. These mocked scenarios
   are separate from real persistence checks.
7. Check Tab/Enter navigation, confirmation heading focus, Cancel focus restoration, status
   announcements and narrow mobile layout. New research/account changes must not pull focus
   back into a removed confirmation.

Tests cover eligibility/controller behavior, mocked real request helpers, static HTML,
component handlers with mocked hooks, and ResearchPage submission generation wiring. They
are not mounted browser interaction tests, do not establish live database isolation, and do
not replace the manual accessibility/persistence checks. Run frontend tests/lint and the
existing fail-fast environment-isolated build; backend/database contracts are unchanged.


## Private end-of-day quote readiness

Use the [backend's free, private manual quote procedure](../backend/README.md#private-free-end-of-day-quote-check)
for the first Alpha Vantage check. Keep `RESEARCH_ENABLED=false`, use one backend
worker, and do not open quote panels during its bounded curl sequence. No paid plan,
billing setup, subscription, or frontend provider key is needed or permitted for this
milestone. Automated tests use mocks; live-provider compatibility remains unverified.

The research parser now requires coherent `demo/fictional` or
`alpha_vantage/end_of_day` provenance, matching fictional flags and bundle data mode,
and preserves the backend cache-hit flag alongside source and both dates. This does
not add a live badge or a freshness guarantee. Existing watchlist quote panels distinguish
provider EOD data from fictional quotes and display the trading date, original backend
fetch time and cache status. Refresh may return the six-hour cached quote; recent retrieval
does not make an old trading date current. Do not infer market-calendar completeness.

Backend quote mode does not change the fictional historical charts, historical research
fixtures, or sample dashboard portfolio. Keep public demos in fictional mode until public
display rights are resolved. Do not send real provider evidence to Gemini during the first
quote check; real-evidence agent verification is a separate, later authorization.

## Opt-in real-history chart (private local development)

The `/stocks/:symbol` page still starts with **fictional demo history**, even when
provider history is enabled. The existing 1W/1M/3M/1Y demo controls and fixed fixtures
remain available. Only literal `VITE_REAL_HISTORY_ENABLED=true` shows the extra
mode controls; the example defaults to false. Choosing **Provider history (private
local)** does not fetch. Choose AAPL, MSFT or NVDA, enter dates, then explicitly
press **Load provider history**. Provider mode has no 1Y/full-history preset.

The initial provider range is calculated locally from UTC calendar dates: the
previous 30 dates ending yesterday (on October 30, 2026: September 30–October 29).
This requires no network and does not guarantee snapshot availability or market
session completion. Dates must be exact YYYY-MM-DD, ordered, at most 90 calendar
dates inclusive (January 1–March 31, 2026 is 90; April 1 would exceed the limit).
Changing provider dates or stock clears obsolete results and requires another Load.
Changing mode/unmount cancels pending work and discards late results. Returning to
provider mode starts a fresh form. Duplicate submissions are blocked synchronously.

The provider request uses the same `VITE_API_BASE_URL`, with
`GET /api/stocks/{symbol}/history/provider?start_date=...&end_date=...`. It requires
separate backend `REAL_HISTORY_ENABLED=true` and the backend-only Alpha Vantage key.
No Supabase token, cookies or provider key is sent by this frontend helper. It uses
`credentials: omit`, `cache: no-store`, rejects redirects, and shares the existing
ten-second timeout/cancellation mechanism. No polling, prefetch or automatic retry
is added. A range error shows validated available snapshot bounds; provider error
text is never displayed. Missing/disabled configuration, quota, timeout, network,
and malformed responses produce safe feedback with an explicit Load action.

Provider responses have a separate typed validator. It checks matching symbol and
requested range, alpha_vantage/end_of_day/unadjusted provenance, actual/available
bounds, ordered unique valid dates, finite positive consistent OHLC, nullable
nonnegative integer volume, status/coverage, timezone, retrieval time and cache flag.
Unsafe-integer volumes are rejected rather than rounded. No malformed observations
are repaired or missing dates filled; fictional metadata is rejected on real results.
Unknown timezone remains explicit. A browser unable to recognize supplied timezone
metadata rejects that response rather than inventing a timezone.

The chart and accessible expandable table use UTC date-only observations, with
mode-specific captions. Provider results show Alpha Vantage end-of-day source,
raw/unadjusted limitations, requested/available/returned ranges, count, retrieval
(not freshness) timestamp, cache status, timezone and backend limitations. Empty
results show a message; a single observation remains a visible chart point/table row.
Splits and dividends are not handled. These are descriptive prices, not predictions
or recommendations. Real history remains excluded from metrics and Gemini research.

**Neither flag is authentication or public-display permission.** Keep public demos
fictional with both flags disabled. This opt-in is for private local testing only;
keep the backend bound to `127.0.0.1`, use one worker, and do not expose it through a
tunnel. Provider display, cache-retention and external-LLM rights remain unresolved.
The existing shared process-local quote/history budget and cache are unchanged.

### Later manual browser check

No live check was run during this frontend milestone. After opting in locally:

1. Start the backend using its documented silent-key-prompt procedure, with
   `REAL_HISTORY_ENABLED=true`, `MARKET_DATA_PROVIDER=demo`, `RESEARCH_ENABLED=false`,
   one worker and `--host 127.0.0.1`. Keep the key only in backend configuration.
2. In a local frontend dev process, set `VITE_REAL_HISTORY_ENABLED=true` and
   `VITE_API_BASE_URL=http://127.0.0.1:8000`; restart Vite after changing configuration.
   The existing environment-isolated Vite config procedure above can also be used
   for dev (`npm run dev -- --config "$validation_config" --host 127.0.0.1`), passing
   those two public variables explicitly in the otherwise clean environment.
3. Open `/stocks/AAPL`. Confirm demo is still selected. In browser Network tools,
   select provider mode and edit dates: there must be no `/history/provider` call.
4. Use an explicit supported recent range, for example October 1–23, 2026, then
   click Load once. That window moves out of the compact snapshot over time. Stop
   on quota/provider errors; review available bounds on a range error before retrying.
5. Verify source/adjustment/range/count labels, expand the table and compare tooltip
   date/close values. If successful, a deliberate repeat may verify cached data and
   unchanged retrieval time. Never assume retrieval time means fresh market data.
6. Check keyboard focus, loading/disabled feedback, status announcements and a 320px
   viewport. Return to demo and confirm its fictional labels/ranges remain intact.
   Disable the frontend flag and confirm provider controls disappear.
7. Use browser mocks for delayed responses, mode/input changes during loading,
   disabled backend, quota, malformed/range errors, empty/single observations and
   stale completions. These failure scenarios need not spend real provider quota.

Tests use self-authored fixtures and mocked fetch. They cover helpers, the controller
used by form handlers, actual component handlers with mocked hooks, and static
chart/table renders with mocked Recharts. These are not mounted browser tests and
do not establish live prices, browser accessibility or provider permissions.
Validation uses `npm test`, `npm run lint`, and the fail-fast environment-isolated
production build documented above. No backend/database files or dependencies change.

## Explicit raw-price statistics for provider history

With the existing public `VITE_REAL_HISTORY_ENABLED=true` opt-in and backend
`REAL_HISTORY_ENABLED=true`, load provider history on `/stocks/AAPL`, then click
**Load raw-price metrics**. Existing `VITE_API_BASE_URL` configuration is reused.
Alpha Vantage credentials remain backend-only. These settings require restarting
local development processes; no new configuration or dependencies were added.
The opt-ins are not authentication or public-display permission. Use private local
servers; public deployments should remain in fictional mode pending permissions.

The button requests `/api/stocks/{symbol}/history/provider/metrics` with the loaded
chart's exact requested dates. There is no metrics request on mount, mode entry,
input edits, or history completion, and no polling or automatic retry. The backend
reuses its history cache when available; expired cache may consume another provider
attempt. Loading and failures leave the chart visible. Retry requires another click.
The request sends no cookies or Supabase token, rejects redirects, and has a ten-second
bound covering fetch and response decoding, with cancellation on invalidation.

Runtime validation checks provenance, raw calculation basis, metadata, availability,
units, counts, actual windows and six-decimal strings. Metrics must match the chart's
symbol, provenance, requested/available/returned ranges, observation count and exact
source `fetched_at`; window dates must also match its supplied observations. Different
`cache_hit` values are expected when history warms the cache. A mismatch suppresses
the metrics and asks the user to reload history and explicitly load metrics again;
neither endpoint refreshes automatically. Date/mode/symbol changes, chart reloads,
replacement results and unmount discard the previous metrics generation and cancel
pending work. Late successes and failures cannot populate the replacement chart.

The panel displays backend strings verbatim, never converting metric values to
JavaScript numbers or calculating metrics locally. Unavailable values/windows stay
null and show their reason. Each metric displays its observation window/count, with
return count for variability. Source fetch time and cache feedback stay visible;
source limitations and calculation limitations appear in separate expandable details.
Source statements about the existing fictional pipeline describe retrieval; the
separate raw calculator does not connect that pipeline to real data.

Prices are unadjusted and corporate actions unchecked. Raw closing-price change is
not total return or shareholder performance; SMA windows may mix split price scales.
Raw-return sample standard deviation is not annualized and is not a reliable
investment-risk measure. These describe supplied history, not predictions or signals.
Snapshot bounds do not establish calendar completeness. Fictional mode, chart behavior
and historical Gemini research remain unchanged.

Tests use self-authored synthetic responses, mocked fetch/controller calls, real
handler calls with mocked React hooks, and static rendering. They are **not mounted
browser tests**. Run frontend tests/lint and the fail-fast environment-isolated build
above; no live provider request is part of validation.

Later manual browser checks (not performed during implementation):

1. Start the locally configured backend on `127.0.0.1:8000` with one worker,
   `REAL_HISTORY_ENABLED=true`, `MARKET_DATA_PROVIDER=demo`, and `RESEARCH_ENABLED=false`.
   Keep its provider key backend-only. Start the frontend with its existing opt-in
   and API URL configuration. Never paste keys into browser fields or chat.
2. Open `/stocks/AAPL`. Confirm fictional mode is unchanged. Enter provider mode
   and choose November 2–4, 2026, then explicitly load history. This recent window
   is illustrative; compact snapshot bounds move. Stop on quota/provider errors.
3. In browser Network tools, verify no metrics call occurs until **Load raw-price
   metrics** is clicked. Click once and verify the endpoint uses the loaded symbol
   and dates, shows matching provenance/fetch time, exact strings and unavailable
   SMA/variability reasons for this short window. No automatic retries should occur.
4. Confirm the chart stays visible while loading and on a metrics error. After a
   recoverable failure, retry only explicitly. A stale snapshot must instead prompt
   history reload followed by a new explicit metrics load.
5. Use Network throttling to inspect loading/disabled controls and change dates,
   symbol or mode during a pending request; no old metrics should appear. Reload
   history and confirm previous metrics clear even for the same dates. Cancelling
   the browser request does not guarantee a provider attempt already sent was avoided.
6. Check keyboard focus, status announcements, expandable limitations, mobile layout
   and long-value wrapping. Mocked timeout/quota/malformed/snapshot-mismatch cases do
   not need live provider failures to be considered tested; report browser coverage
   separately and do not deliberately exhaust the free quota.

## Private-local real research

`/research/real` is separate from existing `/research` and its watchlist actions.
Only literal `VITE_REAL_RESEARCH_ENABLED=true` enables submission and the navigation
link on `/research`; the example defaults to `false`. A direct visit while disabled
shows navigation and a disabled message with no request. This flag is not
authentication, authorization or public-display/deployment permission.

Gemini plans an instruction before data retrieval. The backend then retrieves
real history, calculates raw metrics and renders findings; Gemini does not inspect
those provider results. Use explicit ISO dates, one or two supported stocks and
allowlisted raw metric intents. Instructions are trimmed, limited to 1,000 Unicode
characters and screened for obvious JSON/CSV datasets. Do not include personal
information or provider datasets; the heuristic is not a confidentiality guarantee.

Only explicit submission posts `{ "question": "..." }` to the existing configured
`VITE_API_BASE_URL` plus `/api/research/real`. Examples only fill the editable draft.
The submitted question remains separate from that draft. There are no mount,
typing, example-selection or navigation requests, polling or automatic retries.
A synchronous gate prevents duplicate submissions. Browser waiting is bounded to
35 seconds, including response reading, slightly longer than the backend's
30-second deadline. Unmount cancels waiting and ignores late results; it cannot
guarantee an already-submitted upstream operation stopped. Requests omit cookies,
send no auth tokens, use `no-store`, and reject redirects.

Runtime validation checks the plan, supported symbols, dates, intent restrictions,
execution counters, evidence IDs, provenance, metric availability/windows/counts,
error statuses and finding references. The existing pure `parseHistoryMetrics`
validator is reused without weakening chart snapshot matching. Decimal strings
remain strings; the UI does not calculate values or comparison relations. All
findings and metadata are escaped React text. Successful evidence remains visible
when another symbol fails or no comparison is available. Source and calculation
limitations remain distinct and expandable.

HTTP 200 is a completed attempt, not necessarily an answer. The UI distinguishes
answered, partial, clarification, unsupported, unavailable and backend deadline
outcomes. Structured HTTP 503 disabled/unconfigured and HTTP 429 busy responses
are validated too. Endpoint busy is different from a per-symbol 429 provider/budget
error. Neither implies a known quota reset time or diagnoses an unknown notice.
Model-call and history-retrieval counters are not exact upstream request counts.
Unexpected responses/network errors use safe messages without raw bodies.

Evidence shows Alpha Vantage/end-of-day/unadjusted provenance, requested/available/
returned ranges, actual metric windows and counts, original fetch timestamps and
cache status. Missing metrics show reasons, never substitute zero. Corporate
actions and calendar completeness remain unchecked. Raw price change is not total
return; raw-return variability is not annualized volatility or a reliable investment
risk measure. Results are descriptive, not recommendations, forecasts or real-time
prices. No watchlist action or model write tool is added to this page.

### Local startup and manual checks

Keep keys exclusively in private backend configuration. Stop the old backend first,
then run the existing endpoint locally with one worker:

```sh
cd /Users/irvin/Documents/MarketSim/backend
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false REAL_HISTORY_ENABLED=true REAL_RESEARCH_ENABLED=true \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --env-file .env
```

This command loads your backend `.env` only when you later execute it. No actual
environment file was read during implementation or validation. In another terminal:

```sh
cd /Users/irvin/Documents/MarketSim/frontend
VITE_REAL_RESEARCH_ENABLED=true VITE_API_BASE_URL=http://127.0.0.1:8000 npm run dev -- --host 127.0.0.1
```

Vite development startup may load your existing frontend environment files; that
is a later manual step, not the isolated build used for automated validation.
Visit `/research`, follow the private-local link, and verify that examples only
fill the input. Review the dates before submitting: the compact provider snapshot
moves over time. Each submission may use one Gemini call and up to two provider
attempts, reduced by cache reuse. Free quotas still apply; do not repeatedly retry
provider failures or assume the flags make a public deployment appropriate.

Check explicit submission, loading/disabled submission, submitted-question versus
draft separation, evidence links, unavailable metric reasons, retained AAPL
evidence when MSFT fails, keyboard focus and announcements, and 320px layout with
long values. Check disabled direct navigation and link absence with the frontend
flag off. Verify browser back/unmount does not later display an obsolete result.
Use mocks for failure cases rather than spending provider attempts to induce them.

### User-reported browser verification — November 7, 2026

Single-stock AAPL research returned `answered`. An AAPL/MSFT comparison for
2026-10-01 through 2026-10-30 also returned `answered`, with 22 observations for
each stock. Reported raw price changes were AAPL `"4.332163"` percent and MSFT
`"1.776521"` percent. The result reported one model call and two history retrievals:
AAPL reused its cached snapshot and MSFT was newly fetched. The backend-rendered
comparison, both evidence cards, and expanded source, calculation and workflow
limitations displayed in the browser.

The earlier MSFT notice's cause remains unknown. This successful response did
not exercise the revised error classifier, whose live failure behavior remains
unverified. It does not independently verify provider accuracy, public-display
permission, or every accessibility, cancellation and error scenario. Automated
frontend tests remain helper/controller, mocked-hook and static-render coverage,
not mounted-browser coverage. These are user-reported manual results; no live
requests were made while recording them.

Tests use synthetic fixtures, mocked fetch, controller/handler checks with mocked
React hooks, and static React rendering. They are not mounted browser interaction,
screen-reader or responsive-layout tests. The existing research-watchlist test
harness only adds a disabled flag substitution for the new navigation link.
Run the full frontend tests, lint and the fail-fast environment-isolated build
procedure above; no backend changes or checks are required for this UI milestone.

## Explicit stock discovery

`/stocks/search` starts with discovery. Literal `VITE_STOCK_SEARCH_ENABLED=true`
enables the dashboard link and controls; default false and direct disabled visits
make no request. Configure the existing `VITE_API_BASE_URL` and the backend opt-in
search settings described in [backend documentation](../backend/README.md).

Typing and selection never fetch. Search/Retry explicitly submits one request;
a synchronous gate blocks duplicate submissions. Cancel/unmount abort browser
waiting and ignore late results; cancellation cannot undo an already-started
provider attempt. A new submission clears previous selection/results. Requests
omit cookies/tokens, reject redirects and have a 12-second deadline including body
reading. Responses undergo strict runtime validation; provider text is escaped by
React. Empty, unavailable, quota, malformed, timeout and connection states are safe.

Results show exact ticker, company, provider-reported Equity/United States/USD,
source/fetch/cache metadata and relevance score (not investment quality). Selection
updates the local summary and shows eligible controls. Quotes, history, research,
watchlist saving and paper-order previews each require a separate action.
Existing stock-page routes remain limited
to AAPL/MSFT/NVDA. Search metadata does not prove
an active listing, particular exchange or downstream availability.

Compatibility remains provisional: a user-run search identified a timezone-format
validation failure; limited successful checks after corrections are recorded below.
The backend README lists unverified fields and a one-request verification procedure. After that,
manual browser checks should cover explicit submission, disabled mode, keyboard
focus/announcements, local selection, 320px layout, cancellation and errors.
Frontend tests cover helpers/controllers and static rendering, not mounted-browser
interaction. No public-display rights are implied by a successful search.


Search `provider_timezone` is preserved as required provider-reported display text
(1–200 characters, no surrounding whitespace or control/format characters). It is
not interpreted as a verified IANA zone or offset and is not used for conversions
or claims of session completeness. Search currently retains it in the result model
without rendering it. Backend and frontend timezone regex restrictions were removed
after a user-reported `timezone_format` failure; the actual value/row remains unknown.
Synthetic regression cases are not proof of successful live compatibility.


### User-reported manual search verification — November 19, 2026

- Apple search returned HTTP 200 with normalized equity matches.
- Browser AAPL search displayed Apple Inc and a local selection summary.
- After name normalization, QQQ search returned HTTP 200 with `matches: []`.

These checks confirm only those tested responses, not universal compatibility
or ETF support. The exact Equity / United States / USD filter remains unchanged.
Network-tab verification was not reported. Earlier rejected names/timezone values
and row identities remain unknown; no raw provider responses are stored here.

## Explicit history for discovered equities

With both `VITE_STOCK_SEARCH_ENABLED=true` and `VITE_REAL_HISTORY_ENABLED=true`,
selecting a search result shows dates and **Load price history**. Selection itself,
rendering and date editing do not fetch. Load uses the backend-issued selection
reference and exact selected symbol; no client company/currency/type metadata is
sent. The backend also requires both opt-ins and validates cached eligibility.

Search now includes a required `selection_ref`; frontend/backend must be updated
together. References expire after 15 minutes and may be evicted or lost on backend
restart. Expired-reference feedback asks for a fresh explicit search, never silently
retries. Changing query/selection or submitting a new search removes obsolete history;
date changes clear history and cancel pending browser waiting. The keyed history
component cleans up on unmount and ignores late completions. Duplicate Loads are
gated synchronously. Cancellation cannot undo a provider attempt already started.
History errors stay local to the selected panel; search results remain visible.

The existing chart/table renders the separately validated discovered result, with
source, raw/unadjusted labels, requested/available/returned ranges, fetch/cache status
and limitations. Exact punctuation is preserved. Existing `/stocks/:symbol`, quote,
research and watchlist features remain AAPL/MSFT/NVDA-only. No Gemini or quote
request is triggered by this panel. Metrics now require their own explicit click
after history loads, as described below. Flags are not authentication or
public-display permission; use private local development only pending data rights.

Offline coverage includes helpers, controllers, static rendering and directly
invoked component handlers—not a mounted-browser test. Later manually check a
single eligible non-original equity using the backend README procedure, then verify
keyboard focus, status announcements, 320px layout, selection/date/query cancellation,
expired-evidence feedback and retained search results on failure. The compact
snapshot moves over time; an explicit requested range may be unavailable.


### User-reported discovered-history verification — November 20, 2026

- Searching and selecting IBM successfully loaded real provider history.
- The chart and expanded table displayed IBM observations.
- Changing the requested range reused the cached snapshot with unchanged
  `fetched_at: 2026-11-20T21:43:14.840336Z`.
- Requested October 24–November 19, 2026 returned October 26–November 19:
  19 observations, without inventing missing dates.

These checks establish only the tested IBM retrieval, rendering and cache flow.
They do not establish universal symbol compatibility, exchange-calendar
completeness, independent price verification, full browser coverage or
public-display permission. No raw provider bars or credentials are recorded here.

## Raw-price metrics for discovered stocks

After loading discovered history on the search page, **Load raw-price metrics**
requests `/api/stocks/discovered/history/metrics` using the loaded selection
reference, exact symbol and requested dates. No request occurs on mount, selection,
date editing or history completion. The existing search/history flags suffice.
No new support is added to quotes, research, watchlists or original stock routes.

The shared validator/renderer preserves Decimal strings, units, actual observation
windows, counts, unavailable reasons and source/calculation limitations. Metrics
must match the chart's symbol, currency, provenance, source timestamp, all three
ranges and observation count; cache-hit flags may differ. A mismatched snapshot
is rejected with an instruction to explicitly reload history, then metrics.
No automatic reload, retry or extra observations are requested.

Changing search, selection, dates or chart-load generation removes the metrics
panel and cancels browser waiting. Late responses cannot update the new panel;
duplicate clicks are gated synchronously. Metrics loading/errors leave the chart
and search results visible. Expired selection feedback directs the user to use
the search form again and reload history. Cancellation cannot undo an already
started provider attempt. A successful load is descriptive, not total return,
a reliable risk score, an adjustment check or investment advice.

Tests use synthetic observations, mocked fetch, controllers, static rendering and
directly invoked component handlers. They are not mounted-browser coverage.
The IBM check below verifies that specific flow; broader live compatibility and
comprehensive browser usability remain unverified.

Later private-local manual check (consumes provider requests; not automatic):
1. With the existing backend/frontend search and history flags enabled, search
   IBM once and select the eligible equity. Load a recent explicit range inside
   the moving compact snapshot (for example October 24–November 19, 2026, only
   while still available). Leave research disabled.
2. In browser Network tools, confirm history completion sends no metrics request.
   Click **Load raw-price metrics** once; verify exact selection/dates, matching
   source timestamp/ranges/count and cache reuse when the snapshot remains warm.
3. Check exact string values, actual metric windows, insufficient-history reasons
   and raw/unadjusted limitations. No extra observations should be fetched for SMA50.
4. Edit dates, explicitly reload history or select another result: metrics must
   clear and old pending results must not reappear. Check keyboard navigation,
   status announcements and narrow layout. On expiry, search again explicitly;
   on a changed snapshot, reload history before retrying metrics.
Do not interpret these checks as independent price accuracy, universal symbol
support, exchange-calendar completeness or public-display permission.

### User-reported IBM metrics verification — November 23, 2026

- History and raw metrics loaded for October 1–30, 2026, with 22 observations.
- Raw closing-price change: `14.267352` percent.
- SMA20: `238.875000` USD.
- SMA50 unavailable because only 22 observations were supplied.
- Raw-return sample standard deviation: `1.473776` percent, not annualized.
- Chart and metrics shared `fetched_at: 2026-11-23T21:04:02.931722Z`;
  metrics reported cache reuse.
- The user confirmed date-change clearing and explicit metrics reload worked.

These manual checks verify the tested IBM flow only, not independent provider
accuracy, universal symbol compatibility, corporate-action adjustments,
public-display permission or comprehensive browser coverage. Automated frontend
tests are not mounted-browser coverage.

## Explicit quotes for discovered equities

On the search page, eligible Equity / United States / USD matches can now load
an end-of-day quote with a separate explicit click. Enable
`DISCOVERED_QUOTES_ENABLED=true` on the backend and
`VITE_DISCOVERED_QUOTES_ENABLED=true` in the frontend, along with the existing
stock-search flags and backend-only provider key. Defaults remain false. History
flags are independent. Legacy quotes can remain in demo mode; discovered quotes
always request Alpha Vantage, with no fictional fallback. Flags are not authentication
or permission for public display; this remains private local development.

`GET /api/stocks/discovered/quote?selection_ref=…&symbol=…` accepts only those
two parameters, once each. The backend resolves current cached search eligibility
before quote access, even for warm quotes. Expired/evicted references return 409:
search again explicitly. Invalid query parameters return 422; disabled or missing
configuration returns 503. Existing safe upstream 429/502/504 mappings remain.
Success and errors use Cache-Control: no-store. No client identity metadata is trusted.

Quote caching is shared across legacy/provider discovery requests, keyed by mode
and exact symbol, with six-hour TTL and 32-entry LRU capacity. At most three distinct
quote requests are in flight; identical requests coalesce. Cache hits preserve
the original fetched_at and consume no provider attempt. Failed attempts count
against the shared rolling 20-attempt budget. No polling, retries or hidden searches.
Use one worker; caches and budgets are process-local.

Quote loading is independent of chart dates and does not clear history/metrics.
Search/selection changes remove the quote panel, cancel browser waiting and ignore
late responses. Duplicate clicks are gated. Refresh clears old quote values and
requires an explicit click. Cancellation cannot undo an upstream attempt already
started. Price, signed daily change, percent change, source, trading date, currency,
retrieval time and cache status are displayed without new signals. Retrieval time
does not establish market freshness. Legacy stock pages and AI research retain their existing symbol restrictions.
Watchlist membership semantics are described below.

Offline tests use synthetic fixtures and mocked transports. They do not establish
live compatibility, independent price accuracy or comprehensive browser coverage.

Later manual IBM check (not executed automatically):
1. In private local configuration, enable search and discovered quote flags;
   keep demo quotes and research disabled. Bind the backend to 127.0.0.1.
2. Search IBM once and select the eligible equity. Confirm no GLOBAL_QUOTE-backed
   application request occurs until clicking **Load end-of-day quote**.
3. Click once; check IBM identity, alpha_vantage/end_of_day labels, trading date
   versus fetched_at, and displayed values. Refresh once: expect cache reuse and
   unchanged fetched_at within TTL. Search and uncached quotes consume attempts.
4. Change search/selection while loading and verify no stale quote appears.
   Check keyboard/status/mobile behavior and that charts/metrics remain visible.
   On expiry search explicitly again; do not repeatedly retry quota failures.

### User-reported IBM quote verification — November 29, 2026

- The IBM quote displayed successfully with Alpha Vantage end-of-day provenance.
- A subsequent load reported a cache hit with identical values and unchanged
  `fetched_at`.

These manual checks verify the observed IBM flow only, not every symbol,
independent provider accuracy, comprehensive browser behavior or public-display
permission. Offline mocked tests remain separate from this manual verification.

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

### Research one explicitly selected discovery result

Discovery now embeds a separate research panel when all three public opt-ins are
literal `true`: `VITE_STOCK_SEARCH_ENABLED`, `VITE_REAL_HISTORY_ENABLED`, and
`VITE_REAL_RESEARCH_ENABLED`. Backend counterparts and backend-only provider/model
keys are also required (see backend README). No new key or authentication scheme is
introduced. Existing three-stock research remains separate.

Select a stock, then explicitly submit an instruction with exactly two ISO dates
(start/end, at most 90 inclusive days). Request one or two descriptive raw metrics;
comparisons and substituted stocks are not supported. Selection alone makes no
research request. The response parser binds exact symbol, dates, provenance,
metric availability and evidence references without weakening legacy parsers.
The panel shows backend findings, source/calculation/workflow limitations, actual
windows, exact string values and unavailable reasons. It does not automatically save
the stock. Raw price change is not total return; corporate actions are unchecked,
and raw-return variability is not a reliable investment-risk measure.

Submission is duplicate-protected. Query edits, new searches, selection changes and
unmount dispose the previous controller, abort waiting and suppress late results.
The complete browser wait is bounded to 35 seconds. Cancellation cannot guarantee
already-started server/provider work stopped. Errors leave other discovery controls
usable; retries and reference renewal are explicit only. Flags are not authentication.

Manual verification procedure (one successful request is recorded below; broader checks remain pending):
1. Configure the backend as documented; keep legacy quotes in demo mode and legacy
   research disabled. Enable the three frontend flags above privately and use the
   existing local backend URL configuration. From `frontend`, run
   `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`.
2. Search explicitly for IBM and select an eligible match (one provider search).
   Submit “Report raw price change and SMA20 from 2026-12-01 to 2026-12-10.”
   Adjust these dates explicitly as the compact snapshot moves. This makes one
   Gemini planning call and at most one history retrieval, not a free/offline action.
3. Inspect identity, ranges, provenance, counts, unavailable SMA20 when short,
   evidence links and expanded limitations. Repeat explicitly to inspect snapshot
   reuse and unchanged fetch time, without interpreting it as price freshness.
4. Try an instruction targeting a different stock; expect clarification/rejection,
   not silent substitution. This detection is model-dependent. Test stale selection,
   selection/search changes while waiting, keyboard navigation and narrow layout.
5. Confirm quotes/history/watchlist saving remain independently usable after a
   research error. Do not infer provider accuracy or public-display permission.

Tests cover helper/controller behavior, mocked HTTP and static accessible markup;
they are not mounted-browser interaction coverage. No live compatibility or complete
accessibility/cancellation coverage is claimed by those tests.

#### User-reported live verification — December 12, 2026

Instruction: “Report raw closing-price change and SMA20 for IBM from 2026-11-02
to 2026-11-30.” The user reported `status: answered`, one model call and one
history retrieval. IBM raw closing-price change was `-2.879094` percent and raw
SMA20 was `241.775000` USD. Both findings covered November 2–30, 2026, with
20 observations and linked to evidence `drh1`.

This records one successful live request, not general model reliability,
independent provider accuracy, public-display permission or comprehensive browser
behavior. It does not establish the cause of earlier failures or prove which
change caused success. Captured mocked-request tests separately check that provider
evidence is excluded from Gemini requests; the live UI observations alone do not
establish that isolation. Corporate actions remain unchecked, raw price change is
not total return, and broader accessibility, cancellation and failure-case browser
checks remain pending.

### Paper trading

Sign in and open **Account → Paper trading** (`/paper-trading`). With
`VITE_PAPER_TRADING_ENABLED=false` (default), the page still reads virtual cash
and opening funding. Only a successful empty account read offers **Create
paper-trading account**. Creation funds the account once with `100000.00` USD.
If the response is lost, refresh before trying again. Account requests have a
12-second deadline. Cash excludes holdings and is independent of the demo portfolio.

#### Private testing setup

- Use the existing trusted `VITE_API_BASE_URL`, `VITE_SUPABASE_URL` and
  `VITE_SUPABASE_PUBLISHABLE_KEY`. Keep all database and provider credentials
  on the backend. Feature flags control visibility and do not authenticate users.
- Set `VITE_PAPER_TRADING_ENABLED=true` for order controls, holdings and trade
  history. Also set `VITE_STOCK_SEARCH_ENABLED=true` to select a stock at
  `/stocks/search`. The standalone quote panel has its own independent flag.
- The [backend order API](../backend/README.md#paper-orders--opt-in-backend)
  requires `PAPER_TRADING_ENABLED=true`. Previews also require backend
  `STOCK_SEARCH_ENABLED=true`, `DISCOVERED_QUOTES_ENABLED=true` and Alpha Vantage
  configuration. Review the [database prerequisites](../supabase/README.md#paper-order-api-integration)
  separately before enabling the workflow. The user reported successful
  restricted-login and role checks. [Local PostgREST isolation](../supabase/README.md#local-http-isolation-verification)
  passed separately. Hosted two-user isolation remains unverified.

#### Preview, confirmation and recovery

Select a discovered U.S. equity in USD, choose Buy or Sell, and enter 1–10,000
whole shares. **Preview simulated order** submits the current reference, exact
symbol, side and quantity. The backend checks the paper account and discovery
reference before obtaining an end-of-day quote. An expired selection requires
another explicit search. There is no demo-price fallback or reservation.

Review the recorded Alpha Vantage price, trading date, retrieval time, fees,
total and expiration. The UI preserves decimal strings and checks the half-up
cent total using integer arithmetic. Fees are zero. The preview lasts at most
120 seconds, capped at six hours after retrieval and the end of the fourth
New York calendar day after the trading date. The database enforces expiration.
Changing the selection, side or quantity discards the preview. Only **Confirm
simulated buy** or **Confirm simulated sell** sends the authenticated, empty
confirmation POST for that preview ID. No live market fill occurs. Corporate
actions, portfolio valuation, cost basis and profit/loss are outside this workflow.

Each order or ledger request rechecks the active user's session and has a
25-second browser deadline. Immediately before confirmation, the UI saves only
the preview UUID under a user-specific `sessionStorage` key. A storage failure
blocks dispatch. Changing accounts or selections, leaving the page or cancelling
browser waiting cannot undo a committed trade. After a lost response or same-tab
reload, use **Check order status** on discovery or the paper page as the original
user. A pending, missing, malformed or failed status read keeps the reference,
including HTTP 503 while confirmation holds the account lock. Local expiry
disables new confirmation and cannot settle an outstanding one. Require the
[database reconciliation correction](../supabase/README.md#order-reconciliation-and-deployment-order)
before enabling trading. Only a validated terminal decision clears the reference.
There is no polling or automatic
retry. Closing the tab can lose this recovery reference. Check trade history
before placing another order if the outcome is unclear.

After execution, the receipt stays visible while cash, holdings and trade
history refresh independently. Failed reads can leave balances stale. Use the
individual refresh controls. Holdings and trades each show up to 25 rows per
page with explicit **Load more** controls. These reads need no search, market
data or Gemini calls.

#### Frontend validation — December 19, 2026

All 195 frontend tests passed, along with lint and the isolated production build
above. The existing bundle-size warning remains. The Node suite uses synthetic
fixtures and covers binding, precision, expiry, stale responses, reconciliation
and pagination. A separate mounted Chrome smoke test also passed with mock
authentication and fetch, a temporary browser profile and a local test page.
Run from `frontend/` with installed macOS Chrome, or append a Chrome executable path.

```sh
env -i PATH="$PATH" HOME="$HOME" node tests/run-paper-browser.mjs
```

The mounted test exercises duplicate clicks, editing the side, losing the
confirmation response, changing selection and user, remounting and checking
status. It checks receipt retention after failed reads and an empty account
refresh, plus cash-only access with trading disabled. Recovery during a live
confirmation, including reloading while it is in flight, remains unverified.

#### Hosted IBM paper-trading verification

On December 30, 2026, the user reported one browser check against the hosted
paper account. Both simulated orders used the same Alpha Vantage end-of-day
snapshot and produced distinct receipts.

| Order | Total (USD) | Cash after execution (USD) |
|---|---:|---:|
| Buy 1 IBM share | 285.59 | 99714.41 |
| Sell 1 IBM share | 285.59 | 100000.00 |

IBM holdings returned to zero. Opening funding and the account creation
timestamp stayed unchanged. The user navigated to `/paper-trading` and
reloaded the page. It still showed `100000.00` USD in cash, zero holdings
and both trades.

This single check did not test isolation between hosted users or recovery
after a lost confirmation. It does not establish comprehensive browser
coverage, real-time pricing or general provider reliability.

#### First hosted paper-order check

For a repeat check, verify the [grant correction](../supabase/README.md#paper-account-grant-review)
and keep trading disabled until the simulated orders are authorized.
Use the [private backend setup](../backend/README.md#private-order-check-configuration).
In a separate frontend terminal use only these public Vite settings.

```ini
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://qptlizibcvoswotrdhrh.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=<same project publishable key>
VITE_AUTH_CALLBACK_URL=http://127.0.0.1:5173/auth/callback
VITE_STOCK_SEARCH_ENABLED=true
VITE_DISCOVERED_QUOTES_ENABLED=false
VITE_REAL_HISTORY_ENABLED=false
VITE_REAL_RESEARCH_ENABLED=false
VITE_PAPER_TRADING_ENABLED=false
```

1. From `frontend/`, run `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`.
   Use the same origin throughout. Sign in to the intended existing account
   at `http://127.0.0.1:5173/login`. Visit `/paper-trading`, record cash and
   the opening entry, and stop if the expected account is missing.
2. For the approved run only, change both trading flags to `true` in their
   respective processes and restart them. Record initial holdings and trade
   history. Keep the standalone quote panel off. Search and preview can use
   provider quota. Ledger reads do not.
3. On `/stocks/search`, search IBM and explicitly select the matching US
   equity in USD. Choose **Buy**, one whole share, then **Preview simulated
   order**. Verify the exact symbol, side, quantity, Alpha Vantage end-of-day
   price, trading date, retrieval time, expiration, zero fees, cent-rounded
   total and sufficient cash. Stop if anything is unexpected or expired.
4. Click **Confirm simulated buy** once. Require an executed receipt. Record
   the receipt ID and verify one new trade, one more share and cash reduced by
   the displayed total. Refresh before proceeding if any read failed.
5. Dismiss the result. Use the same selection (search again if expired),
   choose **Sell** for one share and review a new preview independently.
   Confirm once. Require a distinct executed receipt and a second new trade.
   Refresh `/paper-trading`. Shares should return to the starting quantity
   (no row at zero). Cash should equal starting cash minus the buy total plus
   the sell total. The opening entry must remain unchanged.
6. For either uncertain confirmation stop and use **Check order status** in
   the same tab and account. Never repeat the order to resolve uncertainty.
   These simulated trades persist even if the net share change is zero.
   Return both flags to `false` and stop the test processes when finished.

#### Manual checklist for a separately approved test environment

1. Start with orders disabled. Verify explicit creation, one opening entry and
   unchanged cash after reload. Test sign-out and a second account during a read.
2. Enable the reviewed setup. With keyboard navigation and a narrow viewport,
   select an eligible result. Check that selection and editing send no order.
   Search and explicit preview may consume provider requests.
3. Inspect exact terms, change quantity or side, cancel and let a preview expire.
   Confirm only a fresh preview. Check a single confirmation POST, the receipt,
   updated cash, holdings and history. Exercise a sale and insufficient funds or
   shares. Verify pagination and check that ledger reads make no provider calls.
4. In a controlled test, interrupt a confirmation response, change selection
   and reload the same tab. Verify user isolation and explicit status recovery
   without a second write. Interrupt each subsequent read and check that the
   receipt remains visible and each refresh works independently.

#### Earlier paper-account verification — December 17, 2026

All 183 frontend tests, frontend lint and the environment-isolated production build
previously passed. The build retained its non-failing bundle-size warning.

The hosted paper-account migration was applied and its history and catalog metadata verified.
In a manual browser check, the user reported that creating the paper account
displayed `100000.00` USD and one opening-funding entry. Refreshing, reloading,
and signing out and back in preserved the balance and creation timestamp.
Two-account browser isolation and network-request inspection remain pending.
The browser check did not independently inspect the raw PostgREST response.
