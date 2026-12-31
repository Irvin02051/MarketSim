# MarketSim API

FastAPI backend with health, stock quotes, and optional research explanations.
`GET /health`
It returns HTTP 200 with `{"status":"ok","service":"marketsim-api"}`.
This only confirms that the API process responds; it does not check database
or market-data availability. No external service configuration is required.

## Set up on macOS

Use Python 3.10 or newer; this milestone was validated with Python 3.13.2.
From Terminal:

```sh
cd /Users/irvin/Documents/MarketSim/backend
python3 -m venv .venv
source .venv/bin/activate
.venv/bin/python -m pip install -r requirements-dev.txt
```

Install only into this project virtual environment, not system Python.
Runtime dependencies are pinned to FastAPI 0.143.0 and Uvicorn 0.54.0;
the development requirements include them and Ruff 0.17.0.
Direct versions and Python compatibility were checked against official PyPI
metadata: [FastAPI](https://pypi.org/pypi/fastapi/0.143.0/json),
[Uvicorn](https://pypi.org/pypi/uvicorn/0.54.0/json), and
[Ruff](https://pypi.org/pypi/ruff/0.17.0/json).
Transitive dependencies are resolved by pip and are not locked.

## Start the development server

From `backend/`, with the environment activated:

```sh
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Activation makes `python` resolve to `.venv/bin/python`. Without activation,
use `.venv/bin/python` in place of `python` in that command.
`app.main:app` means import the `app.main` module (`app/main.py`) and serve
its `app` FastAPI object. `--reload` restarts the server when Python source
changes during development; omit it for a smoke test.

## Verify from another terminal

```sh
curl --fail-with-body -i http://127.0.0.1:8000/health
curl --fail-with-body -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/docs
curl --fail-with-body http://127.0.0.1:8000/openapi.json
open http://127.0.0.1:8000/docs
```

Expect HTTP 200 and the health JSON above, HTTP 200 for `/docs`, and a
`get` operation under `/health` in the OpenAPI schema. The interactive docs
use FastAPI's default Swagger UI assets, which require browser internet access.
If port 8000 is occupied, leave that process running and choose another port
with `--port` (for example, 8001); update the verification URLs to match.

## Local checks

From `backend/`:

```sh
.venv/bin/python -m ruff check app tests
MARKET_DATA_PROVIDER=demo .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
```

The unittest suite uses fictional fixtures and mocked external transports.
It requires no API keys and performs no live model or market-provider requests.
Virtual environments, bytecode, Ruff caches, and `.env`/`.env.*` files are ignored.
The tracked `.env.example` contains configuration placeholders only.

## Stop

Press `Control-C` in the server terminal to stop your server. Then run:

```sh
deactivate
```

## Dashboard connection and CORS

Run this API and the frontend in separate terminals. Keep the backend command
above running; in the frontend terminal use:

```sh
cd /Users/irvin/Documents/MarketSim/frontend
if [ ! -e .env.local ]; then cp -n .env.example .env.local; fi
npm run dev -- --port 5173 --strictPort
```

Restart Vite after changing `.env.local`. Never place secrets in frontend
`VITE_` variables. Do not stop another project's server if a port is occupied.
See [frontend instructions](../frontend/README.md) for connection, unavailable,
retry, keyboard, and mobile checks.

CORS allows only `http://localhost:5173` and `http://127.0.0.1:5173`, with GET and POST
allowed and credentials disabled. Allowed headers are Content-Type and Authorization. An unlisted
origin receives no `Access-Control-Allow-Origin` header; CORS is browser
access control, not authentication. The health response is unchanged.

```sh
curl --fail-with-body -i -H 'Origin: http://localhost:5173' http://127.0.0.1:8000/health
curl --fail-with-body -i -H 'Origin: http://localhost:5174' http://127.0.0.1:8000/health
```

The first response should include `Access-Control-Allow-Origin: http://localhost:5173`;
the second should omit that header. Both may return HTTP 200: curl does not
apply the browser's CORS policy.

## Milestone B: local research explanations

For the first real quote check, use the private, research-disabled procedure below
instead of submitting research. Provider data must not be sent to Gemini during that check.

This is an LLM-assisted explanation endpoint, not a tool-calling agent.
`POST /api/research` accepts a JSON object with exactly `question` and `symbols`:

```json
{"question":"Compare their reported percentage changes.","symbols":["AAPL","MSFT"]}
```

Questions are trimmed, then must contain 1–1,000 characters. Symbols use the
existing validation: one to three unique supported symbols (AAPL, MSFT, NVDA),
case-normalized, with no silent removal of invalid entries. Extra fields are rejected.

The first version deliberately accepts three question templates:

- `Compare their reported percentage changes.` (two symbols: ordered difference;
  three symbols: ranking)
- `Show their reported daily ranges.` (one to three symbols)
- `Rank their reported percentage changes.` (two or three symbols)

Case, whitespace, trailing question/exclamation/period punctuation, and replacing
`their reported` with `the reported` or `reported` are accepted. Other wording
gets an explicit clarification response without a model call. A single-symbol
comparison/ranking returns unsupported with its quote evidence. This bounded
vocabulary prevents unrelated advisory/historical questions from being answered
by an apparently valid but irrelevant quote comparison.

The endpoint calls internal `get_quotes()` directly, preserving its source quotes,
metadata, errors, labels, Decimal calculations, operand order, and tied ranks.
It never calls our own HTTP API. Partial failures, all-quote failures, and mismatched
trading dates retain the completed evidence bundle and skip Gemini.

For complete evidence, Gemini selects structured findings from backend-generated
candidates. The backend validates finding types, exact calculation references,
ordered evidence IDs, comparison direction, ranking order, ties, and completeness.
It then renders numerical statements itself. No free-form model prose is returned.
The response separates `quotes` (unchanged evidence/calculations) from `explanation`.
JSON validity alone does not prove factual accuracy; relationship validation and
backend rendering are required. User questions and evidence are untrusted data,
never tool instructions. No tools, search grounding, or hidden reasoning are exposed.

### Configuration and local startup

Research is **disabled by default**. Health and stock quotes do not require Gemini.
The example variable names/defaults are:

```dotenv
MARKET_DATA_PROVIDER=demo
ALPHA_VANTAGE_API_KEY=
RESEARCH_ENABLED=false
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite
```

No `.env` file is loaded implicitly. From `backend/`, the following command
explicitly keeps research disabled and market data fictional, even if conflicting
values are inherited from your shell:

```sh
RESEARCH_ENABLED=false MARKET_DATA_PROVIDER=demo .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a future explicitly authorized live-model smoke test, prepare an ignored
`backend/.env` locally using the example names. Keep credentials out of Git,
frontend `VITE_*` variables, logs, and chat. Set `RESEARCH_ENABLED=true` only when
ready to send data to Google. Explicitly load that file with the existing Uvicorn
startup tooling (python-dotenv is already a dependency):

```sh
.venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
```

Existing process environment variables take precedence over `.env` values.
Use one worker and loopback binding. Research endpoints remain public; /api/me and watchlist routes verify user identity. CORS allows local frontend GET/POST requests and is not an authorization boundary.
The frontend research page uses the agent endpoint described below.
Do not expose this endpoint publicly. This milestone was tested only with mocks.

### Limits and HTTP behavior

One active research request per process is allowed; excess requests are rejected
immediately. The 30-second application deadline covers retrieval and generation,
using Python-3.10-compatible `asyncio.wait_for`. The SDK transport timeout is
20,000 milliseconds (20 seconds), with 1,024 maximum output tokens, one candidate,
one attempt, automatic function calling disabled, and automatic continuation
disabled. Client creation and cleanup are managed by the application lifespan.
There is no paid fallback or retry loop. The limit is process-local, not a daily
spending cap; multiple workers would each have their own limit.

| HTTP | Body behavior |
| --- | --- |
| 422 | FastAPI request-validation error; no retrieval/model call |
| 503 | Research envelope with `research_unavailable`; disabled, missing, or invalid configuration |
| 429 | Research envelope with `research_busy`; no queued work |
| 200 | Completed research attempt; inspect `explanation.status` and `explanation.code` |

Every research envelope has `question`, nullable `quotes`, and `explanation`.
`explanation` has `status`, `code`, a fixed safe `message`, and `findings`.
Statuses are `answered`, `unsupported`, `clarification`, or `unavailable`.
Successful findings include their references, relation, backend-rendered `statement`,
and `statement_origin: "backend"`. No provider error text is returned.

Unavailable codes include `incomplete_evidence`, `different_dates`, `model_quota`,
`research_timeout`, `model_refusal`, `model_truncated`, `invalid_model_output`,
`model_unavailable`, and `research_failed`. Unsupported/clarification codes are
`unsupported_question` and `clarify_question`. The success code is `answered`.
All explanation failures retain the quote bundle. If the total deadline interrupts
retrieval, completed outcomes are replayed through `get_quotes()` without more
service calls; missing outcomes become safe timeout errors. `quotes` is null when
retrieval never started (configuration, busy, or clarification responses).
The existing shared quote tasks/cache retain their original
cancellation policy. No fictional fallback is substituted after provider failure.

### SDK and verification

Pinned `google-genai==2.31.0` declares Python >=3.10. Its SDK uses async
`client.aio.models.generate_content`, JSON-schema output, `HttpRetryOptions(attempts=1)`,
and `HttpOptions(timeout=20000)`. References reviewed:

- [Official package metadata](https://pypi.org/pypi/google-genai/2.31.0/json)
- [Official SDK documentation](https://googleapis.github.io/python-genai/)
- [Pinned SDK option definitions](https://github.com/googleapis/python-genai/blob/v2.31.0/google/genai/types.py)

Existing dependency pins are unchanged; transitive SDK dependencies are not locked.
The tests exercise real SDK serialization/parsing through `httpx.MockTransport`,
including errors and continuation suppression, in addition to orchestration and
HTTP routing. They use fake credentials and block ordinary external HTTP transport.
Python 3.10 syntax/APIs are preserved, but a Python 3.10 runtime test has not been run.

Fictional data stays explicitly labeled; it cannot establish real market performance.
Daily range is not historical volatility, price is not valuation, and one reported
change is not momentum. Live model availability, free-tier quota, prompt quality,
and live market-provider behavior remain unverified. Before any real Google use,
review [free-tier pricing](https://ai.google.dev/gemini-api/docs/pricing) and
[data handling/eligibility terms](https://ai.google.dev/gemini-api/terms).
Keep a free-tier project unbilled; do not submit personal or confidential data.

## Internal research agent (Milestone C foundation)

`app.research_agent.ResearchAgent` remains a callable component and is now
exposed through `POST /api/research/agent`, with a frontend interface at `/research`. The existing
`POST /api/research` retains its Milestone B behavior and question templates.
No dependencies, configuration variables, or market-provider behavior change.

The internal API takes an already constructed Gemini adapter and quote service:

```python
# Illustrative integration only; the test suite supplies mocked transports.
agent = ResearchAgent(model)
result = await agent.run(market_data, {
    "question": "Compare Apple and Microsoft’s reported percentage changes."
})
```

The caller owns client creation/cleanup and any future opt-in. The component does
not load `.env`, read keys, create clients, or register endpoints. Passing `None`
as the model returns `research_unavailable`. The question is trimmed and must be
1–1,000 characters; extra request fields are rejected with Pydantic validation.

Unlike Milestone B, this component first asks the model to interpret the natural
language request. It retrieves evidence only after the model requests `get_quotes(symbols)`
or `get_historical_metrics(symbols, start_date, end_date)`. Application code checks
the exact function name and validates the complete argument object through
`QuotesInput` or `HistoricalResearchInput` before any service call. Unknown
tools and invalid symbols, duplicates, extra fields, or invalid list sizes produce
fixed safe tool errors, which the model may correct within the remaining budget.

Quote tool results contain cumulative request evidence in first-requested symbol order,
existing backend calculations, and candidate findings. Repeated symbols reuse the
identical quote object, including its original `cache_hit` and timestamps. Expected
failures are also memoized, so they are not retried during the request. Evidence IDs
remain stable across tool calls, with no replacements or duplicates in the result.
This memoization is separate from the existing provider cache and request budget.

The model may request another tool invocation or finish with `AgentReply`, which
extends `ModelReply` with a separate `historical_findings` array. Quote findings
must exactly match a subset of the latest
tool-returned candidates, including ordered operands, comparison direction, and
ranking/ties. Existing backend validation/rendering produces the numerical text.
An answer without evidence, invented references, duplicate findings, arbitrary
prose, or model-owned prices is rejected. Partial quote data and differing trading dates
retain evidence and limitations but cannot produce an answered comparison.

Supported quote research remains reported quotes, daily high-minus-low ranges,
ordered percentage-point differences, and rankings of reported percentage changes.
Historical research now supports the four descriptive metrics below, including
single-metric reports and pairwise comparisons. Momentum, forecast, valuation, and trading requests
are rejected by a conservative scope guard. Other unsupported/ambiguous requests
use model-selected unsupported/clarification statuses. This is not a general
semantic proof that every possible question has been understood; the factual
guarantee is limited to validated evidence relationships and backend-rendered text.
Fictional values remain labeled, and fetch time is not evidence of freshness.

### Manual loop limits and results

- At most three model calls and two tool invocations per request. Invalid and
  unknown tool requests count. An oversized batch is rejected before executing
  any of its calls; accepted calls are executed sequentially.
- The third model call, or a call after both tool slots are used, requests final
  structured JSON with no tools. Unexpected further tool requests are rejected.
- A 30-second overall `asyncio.wait_for` deadline, with remaining time applied to
  each model/tool/quote wait. SDK HTTP timeouts use milliseconds and are at most
  20 seconds or the remaining time, whichever is smaller. No automatic retries,
  automatic tool execution, or automatic continuation is enabled.
- Conversation, budgets, cached outcomes, and evidence are request-local. Original
  model content parts/signatures are retained internally; function results echo
  their matching call IDs. No conversation, hidden reasoning, signatures, raw
  provider errors, or credentials are included in the public result or logged by
  the component. Tool text is data, not instructions.

The result contains `question`, nullable `quotes`, `explanation`, `model_calls`,
`tool_requests`, and safe `tool_outcomes` (quote/unknown tool name, validated symbols,
outcome code). Additive historical fields and overall `status` are documented below.
`tool_requests` counts all requests observed, including a rejected batch,
so it can exceed two even though no more than two invocations execute. There is
no HTTP status mapping inside the component; the route applies the contract below.

Existing safe explanation codes are reused, with `tool_budget_exhausted` and
`model_budget_exhausted` added. Deadline failures retain completed quote outcomes;
missing outcomes become safe timeout errors without new provider calls. Shared
quote fetches retain the existing cancellation policy and can finish in the
service cache after a caller times out. The HTTP route shares the existing
process-local research admission lock. There is no daily spending cap.

Official references checked for the installed `google-genai==2.31.0`:

- [Versioned manual function-calling examples](https://github.com/googleapis/python-genai/blob/v2.31.0/README.md#manually-declare-and-invoke-a-function-for-function-calling)
- [Versioned function-call IDs, signatures, timeout and retry types](https://github.com/googleapis/python-genai/blob/v2.31.0/google/genai/types.py)
- [Google function-calling guide](https://ai.google.dev/gemini-api/docs/function-calling)
- [Thinking/signature guide](https://ai.google.dev/gemini-api/docs/thinking)

The current web guides emphasize the Interactions API; this implementation follows
the installed SDK's `generate_content` interface. Tool-enabled turns request final
JSON in the instructions and validate it locally; the final-only turn also supplies
the response schema. Live server acceptance and model behavior remain unverified.

Tests exercise the actual SDK through mocked HTTP transport, including full
function-call/function-result serialization, preserved parts/signatures, IDs,
budgets, deadlines, safe failures, and grounded output. No real key is needed:

```sh
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false .venv/bin/python -m unittest discover -s tests -v
```


## Research agent HTTP endpoint

`POST /api/research/agent` accepts exactly one field:

```json
{"question":"Compare Apple and Microsoft’s reported percentage changes."}
```

The question must be a string, trimmed to 1–1,000 characters. Missing, blank,
non-string, oversized questions and extra fields (including `symbols`) receive
HTTP 422 with FastAPI validation details, before any agent or quote call.
The model selects supported symbols through validated quote/historical tools;
the HTTP route does not implement another loop.

| HTTP | Response |
| --- | --- |
| 503 | `AgentResult` with `research_unavailable` when research is disabled or configuration is missing/invalid; no agent/model calls |
| 429 | `AgentResult` with `research_busy` when either research endpoint is active; no queued work |
| 200 | Completed `AgentResult`; inspect overall `status`, quote `explanation`, and `historical_findings`, including safe failure/timeout outcomes |
| 422 | FastAPI request-validation error |

The typed `AgentResult` schema is published in `/openapi.json`. It contains the
trimmed `question`, nullable `quotes` (source evidence, metadata, fictional labels,
and backend calculations), `explanation` (status, code, safe message, validated
findings), `model_calls`, `tool_requests`, and `tool_outcomes` (tool, validated
symbols, code). Configuration and busy results have null quotes, zero counters,
and no tool outcomes. A 200 response does not imply an answered question: quota,
refusal, invalid model output, unsupported requests, exhausted budgets, partial
provider results, and timeouts remain structured agent outcomes. No raw errors,
internal prompts, conversation, signatures, or hidden reasoning are returned.

Both research endpoints share one configured Gemini client, closed once at
application shutdown, and one nonblocking admission lock. The slot is released
on success, failure, timeout, and cancellation. The existing 30-second agent
deadline, three-model-call/two-tool-invocation budgets, evidence validation,
fictional labeling, and quote cache policy are unchanged. `/api/research` keeps
its existing request, response, and status behavior.

For a later **manual demo-data/live-Gemini check**, stop the old backend first.
With your key already in the ignored local `.env`, run from `backend/`:

```sh
RESEARCH_ENABLED=true MARKET_DATA_PROVIDER=demo .venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
```

Then, from another terminal:

```sh
curl --fail-with-body -i http://127.0.0.1:8000/api/research/agent \
  -H 'Content-Type: application/json' \
  -d '{"question":"Compare Apple and Microsoft reported percentage changes."}'
```

This sends a real request to Gemini but uses fictional market quotes. It was not
run automatically. Keep loopback binding and one worker: there is no authentication
or daily spending cap. CORS allows GET/POST, Content-Type, and Authorization for the two explicit local frontend origins.
Endpoint tests use mocks and require no key or `.env` loading. Live Gemini and
market-provider behavior remain unverified.

## Internal fictional historical data

`app.historical_data.get_history()` is a synchronous service, exposed through the
history endpoint below, with no direct agent-tool registration, provider adapter, environment
configuration, or cache of its own.
It accepts `HistoricalInput` or a dictionary with `symbol`, `start_date`,
`end_date`, and optional `interval="daily"`. Python callers supply `date` objects;
`HistoricalInput.model_validate_json()` accepts ISO date strings. Symbols reuse
the quote service's normalization and AAPL/MSFT/NVDA allowlist. Extra fields,
reversed ranges, and intervals spanning two years or more from the start's
anniversary are rejected: the inclusive end must precede the two-year anniversary
(February 29 anniversaries clamp to February 28). For example, January 1, 2024
through December 31, 2025 is allowed.

All three symbols have exactly 523 **fictional synthetic weekday observations**
from **2024-01-01 through 2025-12-31**, inclusive. These are not actual trading
dates or a real exchange schedule: weekdays include holidays. No exchange
metadata or exchange-calendar completeness is claimed. Prices are self-authored
integer-cent formulas with fixed symbol bases, a small index trend and periodic
offsets. Volume is a synthetic integer except every seventeenth observation,
where it is deliberately missing (`null`). Generation does not depend on today's
date or randomness. These fixtures are separate from and do not reconcile with
the standalone demo quotes. They cannot establish real market performance.

The typed result retains the requested range and reports the actual returned
range (null when empty), USD currency, timezone-aware fetch time, `source="demo"`,
`data_kind="fictional"`, an explicit fictional label, and
`adjustment_basis="unknown"`. Corporate actions are not modeled. Coverage is
`within_fixture`, `partial_overlap`, or `outside_fixture`, describing date-bound
overlap rather than completeness. Bars are ordered, unique, finite positive OHLC
values with consistent high/low bounds and optional strict nonnegative integer
volume. Invalid bars are rejected, not repaired.

Filtering is inclusive. Weekends and dates outside the fixed coverage produce no
observations; they are never forward-filled. A weekend-only or wholly outside
request returns `status="empty"`, no bars, and no returned range. Partial overlap
retains only available bars. The fetch timestamp describes local generation,
not market-data freshness. No indicators, returns, or adjustment assumptions are
introduced by this service.

### Fictional history HTTP endpoint

`GET /api/stocks/{symbol}/history?start_date=2025-01-01&end_date=2025-12-31`
calls the existing historical service directly. Both query dates are required,
must be real dates in exact `YYYY-MM-DD` format, and are inclusive. Supported
symbols are AAPL, MSFT, and NVDA, case-insensitively. Only daily history is
supported; there is no interval parameter. Unknown or repeated query parameters
are rejected. The historical service owns range validation, including its
two-calendar-year bound described above.

HTTP 200 returns the existing `HistoricalResult`, including fictional/demo labels,
unknown adjustment basis, requested/returned/fixture ranges, coverage, limitations,
timezone-aware fetch time, and ordered OHLCV bars with nullable volume. Empty and
partial results also return 200. HTTP 422 rejects missing or malformed dates,
invalid ranges, unsupported symbols, and unknown/repeated query parameters using
a `detail` response. Framework validation errors contain a detail list; calendar,
symbol/range, and query-parameter checks use fixed safe detail strings. This
history input-validation contract does not change the quote endpoint's 400/404
symbol errors.

History is **always fictional demo data**, even when `MARKET_DATA_PROVIDER` selects
a live quote provider. It requires no credentials and works with research disabled.
No quote-provider or model requests are made by this route. The current frontend charts
and historical agent tool consume these same fictional fixtures; real quotes do not change them.

For a local check, stop any old backend and run from `backend/` without loading
an environment file:

```sh
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Successful short range, empty weekend, and invalid reversed range respectively:

```sh
curl -i 'http://127.0.0.1:8000/api/stocks/aapl/history?start_date=2025-01-01&end_date=2025-01-03'
curl -i 'http://127.0.0.1:8000/api/stocks/AAPL/history?start_date=2025-01-04&end_date=2025-01-05'
curl -i 'http://127.0.0.1:8000/api/stocks/AAPL/history?start_date=2025-01-03&end_date=2025-01-01'
```

## Internal descriptive historical metrics

`app.historical_metrics.calculate_historical_metrics(history)` is a pure function
accepting an already validated `HistoricalResult`. It revalidates that model, uses
only its supplied observations, and does not retrieve data, mutate input, fill
dates, read configuration, or call a provider. The agent uses it through the compact
historical-research wrapper; it has no separate endpoint or frontend. No dependency was added.

The typed `HistoricalMetrics` result marks `origin="backend"` and retains the
complete source result under `history`, including symbol, currency, fictional
label, adjustment basis, requested/returned/fixture ranges, coverage, fetch time,
limitations and bars. Calculated fields are separate from those source fields:

| Metric | Definition | Required closes | Unit |
| --- | --- | --- | --- |
| `price_change` | `(last close / first close - 1) * 100`, across all supplied observations | 2 | percent |
| `sma_20` | Arithmetic mean of latest 20 closes | 20 | USD |
| `sma_50` | Arithmetic mean of latest 50 closes | 50 | USD |
| `adjacent_return_volatility_20` | Latest 20 simple returns from 21 closes; sample standard deviation multiplied by 100 | 21 | percent |

For volatility each return is `current close / previous close - 1`. Subtract the
mean return, square the differences, sum, divide by **19**, and take the square
root before multiplying by 100. This is adjacent-observation return volatility,
**not annualized** volatility. Calendar gaps remain gaps, not zero returns.
Observations are not described as trading days for these synthetic fixtures.

Each metric has `status`, `value`, `unit`, `window` (actual first/last observation
dates), `observation_count`, `required_observations`, and `reason`. Insufficient
history produces `status="unavailable"`, null value/window, and an explicit
reason; its count reports available observations. Available metrics report their
actual window count and no reason. `volatility_return_count` is 20 when computed,
otherwise 0. A sufficient constant-price series correctly has available zero
volatility, distinct from unavailable volatility.

Calculations convert closes using `Decimal(str(close))` inside a fresh local
context with **680 significant digits** and half-even rounding. The accepted
positive finite binary64 prices include `5e-324` and `1.7976931348623157e308`.
Their decimal-string ratio is below `3.6e631`; multiplying by 100 gives at most
634 integer digits. The budget is **634 + 6 fractional digits + 40 guard digits**.
Squaring returns increases their exponent; it does not require doubling the
significant-digit budget for the final square-root output. Decimal's exponent
range already accommodates these values, so this is not an overflow workaround.

The previous 1400-digit budget was unnecessarily conservative for the demonstrated
cases. At 28 or 50 digits, an extreme price change fails final `quantize()` with
`InvalidOperation`. Even small magnitudes can need substantial precision: the
mean of one `0.00001` close and nineteen `5e-324` closes is just above `0.0000005`.
At 50 digits the tiny contribution disappears and rounds incorrectly to zero;
680 digits retains it and returns `"0.000001"`. Tests check an exact integer
extreme-price-change oracle and compare extreme volatility outputs with a
2800-digit reference. The guard budget is conservative, not a proof of minimal
precision or exhaustive correctly rounded results at every possible boundary.
Intermediate returns are not quantized; only final values are rounded to **six
decimal places**, half-even, with negative zero normalized to zero. Decimal
values serialize as strings, such as `"25.000000"`. Outputs must be finite; the
caller’s precision, rounding mode and traps do not change results. Syntax and
APIs remain compatible with Python 3.10.

These are descriptive calculations on fictional data, not forecasts, signals or
recommendations. Unknown adjustment basis and unmodeled corporate actions remain
explicit limitations. Price change is **not dividend-inclusive total return**;
future real-provider data needs adjustment checks before use. Partial coverage
retains its source metadata and adds a warning that calculations use only supplied
observations, with actual metric windows rather than the entire requested range.

Illustrative fictional example: 50 weekday observations with every close at
USD 100 yield price change `"0.000000"` percent, SMA20/SMA50 `"100.000000"` USD,
and adjacent-observation return volatility `"0.000000"` percent. All four are
available. This is a hand-authored example, not actual market performance.

## Separate raw real-history metrics foundation

`app.real_history_metrics.calculate_real_history_metrics(history)` accepts only a
`RealHistoryResult` and fully revalidates it, including nested models and instances
created with validation bypasses. Provenance must be
`alpha_vantage / end_of_day / unadjusted / daily`. This is a pure internal function:
no retrieval, configuration, current-time timestamp, mutation, or automatic extra
bars. Existing endpoints, charts, historical agent tools and Gemini behavior are
unchanged. The existing `calculate_historical_metrics()` remains fictional-only;
both calculators reuse a small private arithmetic/window helper.

| Field | Calculation over supplied raw closes | Minimum observations | Unit |
| --- | --- | --- | --- |
| `raw_price_change` | `(last / first - 1) * 100` | 2 | percent |
| `raw_sma_20` | Mean of latest 20 closes | 20 | USD |
| `raw_sma_50` | Mean of latest 50 closes | 50 | USD |
| `raw_return_sample_stddev_20` | Latest 20 adjacent simple returns from 21 closes; sample standard deviation (denominator 19) times 100 | 21 | percent |

The typed, compact `RealHistoryMetrics` result has `origin="backend"` and
`calculation_basis="raw_closing_prices"`. It preserves symbol, currency, source,
data kind, adjustment basis, interval, requested/available/returned ranges, original
`fetched_at`, `cache_hit`, provider timezone, coverage and status. It includes the
supplied `observation_count`, `calendar_completeness="not_verified"`, and
`corporate_actions_checked=false`; no OHLCV arrays are duplicated.

Each metric uses the existing availability/value/unit/window/count/reason shape.
Actual observation dates define its window. Insufficient history yields
`unavailable`, null value/window and a reason with the supplied count, never a
substituted zero. `return_count` is 20 when variability is available, otherwise 0.
Empty input remains explicitly empty. Calendar gaps are not filled or interpreted
as zero returns, and snapshot bounds do not establish exchange-calendar completeness.

Arithmetic retains `Decimal(str(close))`, the isolated **680-digit** context,
unrounded intermediates, six-decimal half-even output and normalized zero described
above. Decimal values serialize as strings. This does not recover provider-string
precision lost during the existing conversion to float.

These are raw descriptive statistics, not forecasts or trading signals. Raw price
change is **not total return or shareholder performance**. Moving averages can mix
pre/post-split price scales. Raw-return variability is **not a reliable investment-risk
measure** and is not annualized. Splits and dividends are neither checked nor handled;
the function does not infer split factors or correct discontinuities. Absence of a
large jump does not establish absence of corporate actions.

`source_limitations` preserves the retrieval service's statements verbatim, separately
from `calculation_limitations`. In particular, its statement that no real-data metrics
are calculated describes the retrieval service and existing fictional-only pipeline;
this separate calculator does not widen that pipeline's boundary. Public-display and
external-LLM permissions remain unresolved; this milestone adds neither integration.

Self-authored synthetic example, **not provider data or an actual investment result**:
ten closes at 100 followed by eleven at 50 produce `raw_price_change="-50.000000"`,
`raw_sma_20="72.500000"`, unavailable SMA50, and
`raw_return_sample_stddev_20="11.180340"`. Interpreting the discontinuity as a
hypothetical 2:1 split demonstrates retained raw arithmetic; it does not establish
a 50% investor loss or equivalent investment risk. The calculator neither detects
nor adjusts this hypothetical split.

## Internal historical-metrics research tool

`app.historical_research.get_historical_metrics(request)` is a synchronous internal
wrapper, with no separate HTTP endpoint. The agent now registers it as a controlled
Gemini tool, as described below. It accepts `HistoricalResearchInput` or a dictionary with exactly
`symbols` (one to three unique AAPL/MSFT/NVDA symbols), `start_date`, and `end_date`.
Python callers supply `date` objects; `HistoricalResearchInput.model_validate_json`
accepts ISO dates. Symbol normalization and duplicate validation reuse `QuotesInput`;
each symbol's dates reuse `HistoricalInput`, including its two-calendar-year bound.
The entire request is validated before any history retrieval. Invalid input raises
`ValidationError`; no symbols are silently dropped.

For every symbol, the wrapper calls the existing `get_history` once and passes
that validated result to `calculate_historical_metrics`. It retains the full
metrics result locally while projecting a typed compact response. No calculations
are repeated, Decimal values are not converted to floats, and raw OHLCV arrays
are absent from the response.

The result includes the normalized `request`, an `evidence` tuple, `errors`, and
explicit fictional labels and limitations. Evidence IDs `hm1`, `hm2`, `hm3` follow
normalized request order and are stable within that invocation; they are separate
from quote IDs `q1`, etc. IDs restart for each invocation and are not global IDs.
Each evidence item includes:

- `origin="backend"` and compact `provenance`: symbol, USD currency, demo source,
  fictional label, unknown adjustment basis, daily interval, synthetic weekday
  calendar, requested/returned/fixture ranges, coverage/status, and fetch timestamp.
- The four unchanged `HistoricalMetric` records: Decimal value (JSON string),
  unit, availability/reason, actual window, and observation counts.
- `volatility_return_count` and all source/metric limitations, including partial
  coverage warnings and the distinction from actual market performance.

Short or empty history is valid evidence with unavailable metrics, not an error
and not a zero substitute. The current fictional history service has **no expected
per-symbol runtime domain failures after input validation**, so `errors` is empty
(typed with the existing `SymbolError` convention). This wrapper deliberately does
not invent provider failures or catch `ValueError`, downstream `ValidationError`,
arithmetic errors, or other programming errors. Such errors propagate, and a
mismatched returned symbol/range is rejected. A future live adapter must define
its expected domain exceptions and safe per-symbol mappings before it is added.

The wrapper itself performs no rankings, signals, recommendations, or cross-stock
calculations. The agent validates pairwise selections separately, checking matching
**actual metric windows, units, adjustment basis, and availability**, not merely
matching requested dates. Unknown adjustment basis remains a limitation; these
descriptive fixture comparisons do not establish suitability of real-provider data.

## Historical metrics in the bounded research agent

`POST /api/research/agent` still accepts only `question`. Natural-language requests
can now select `get_historical_metrics` with this exact tool argument shape:

```json
{"symbols":["AAPL","MSFT"],"start_date":"2025-01-01","end_date":"2025-03-31"}
```

Symbols reuse the existing allowlist/normalization and must be unique after
normalization (one to three). Dates must be explicit `YYYY-MM-DD`, ordered, and
within the existing two-calendar-year request bound. Extra fields are rejected.
The complete request is validated before retrieval. The wrapper owns all history
retrieval and calculations; the loop does not duplicate either. These histories
are always fictional, independently of the configured quote provider.

The instructions state the exact fictional coverage, **2024-01-01 through
2025-12-31**, and require clarification for missing or ambiguous dates. Common
relative periods such as “last month” are also caught before model calls. Requested
dates are never moved into coverage: outside/short intervals retain empty or
unavailable metrics, and partial coverage retains its warnings. The question is
not restricted to exact templates. Unrecognized semantic ambiguity still depends
on the model following instructions; mocked tests do not prove live interpretation.

Both tools share **three model calls, two tool invocations, and 30 seconds total**.
Validation failures/unknown tools consume budget. Execution remains sequential;
the correct `user` function-response role, IDs, original model parts/signatures,
no automatic retries, and shared HTTP concurrency lock are unchanged. Local
historical calculations run in a worker thread so the existing deadline and
cancellation remain responsive. A cancelled calculation may finish locally but
cannot publish evidence or trigger another model call.

The loop memoizes each normalized `(symbol, start_date, end_date)` for the request.
Repeated or reordered requests reuse exactly the same evidence, IDs, and fetch
timestamps; overlaps collect only new symbols. New symbols/ranges append evidence
with unique `hm1`, `hm2`, … IDs across the entire run. Earlier evidence is never
overwritten. Quote IDs stay in the `q` namespace. Historical fixtures and standalone
demo quotes remain separate datasets, never one continuous price series. Nothing
is persisted between agent requests.

Model historical selections contain only:

```json
{"metric":"price_change","evidence_ids":["hm1","hm2"],"relation":"higher"}
```

Allowed metric keys are `price_change`, `sma_20`, `sma_50`, and
`adjacent_return_volatility_20`. A single ID requires `reported`; a pair requires
`higher`, `lower`, or `equal`, describing the first value relative to the second.
At most four total quote/historical findings are accepted. Unknown IDs, duplicate
findings/operands, unavailable metrics, model-supplied numbers/prose, and unsupported
relations are rejected as `invalid_model_output`; retained evidence remains available.

`historical_findings.py` validates availability and actual metric windows, units,
currency, observation/required counts, adjustment basis, source, data kind, fixture
range, interval, and observation calendar (plus return counts for volatility).
Matching requested dates is insufficient. Compatible actual windows may support a
comparison even when the requested ranges differ. Direction uses the canonical
serialized Decimal values: equal six-decimal evidence values require `equal`.
Backend-rendered statements include the actual dates, observation count, unit,
fictional context, unknown adjustment basis, and incomplete-coverage warnings.
Lower volatility describes lower measured return variability, not overall safety.
Nominal SMA levels do not establish better performance; price change is not
dividend-inclusive total return. No forecasts, advice, or historical rankings exist.

### Additive API fields and current UI compatibility

The existing quote fields and `/api/research` contract are unchanged. `AgentResult`
adds these typed fields, also published in OpenAPI:

- `status`: overall `answered`, `clarification`, `unsupported`, or `unavailable`.
- `historical_evidence`: cumulative compact backend metric records, preserving
  Decimal strings, actual windows/counts, requested/returned ranges, source,
  fictional labels, fetch timestamps, unknown adjustment basis, and limitations.
  No raw OHLCV bars are sent.
- `historical_findings`: validated selections plus `statement` and
  `statement_origin="backend"`.
- `historical_tool_outcomes`: validated symbols/dates and safe outcome codes.
  Invalid arguments omit unvalidated fields; empty results are `unavailable`,
  partial coverage is `partial`, and ordinary collection is `ok`. Short history
  may still be `ok` while individual metrics explicitly remain unavailable.

The current frontend parser allows additive fields but only understands quote
findings and quote tool names. Historical activity therefore lives in its own
array. A historical-only success has overall `status="answered"`, its historical
findings, and a legacy quote `explanation` with `status="clarification"`, empty
findings, and code `historical_answer_available`. That is a compatibility notice,
not a claim that the historical answer is unavailable. The current UI displays
the notice under its existing “Clarification needed” heading, without historical
tool activity; **historical evidence/findings/tool rendering is a later milestone**.
Mixed results retain ordinary answered quote findings plus separate historical
findings. Consumers of historical answers must use overall `status` and the new
fields, not only the legacy quote explanation.

HTTP statuses remain 422 for invalid input, 503 for missing/disabled configuration,
429 for shared concurrency rejection, and 200 for completed safe agent outcomes.
Errors, refusals, and deadlines publish no final historical findings. No raw SDK
errors, prompts, hidden reasoning, or credentials are exposed.

For a later user-run **live Gemini / fictional data** check (not an automated test):

```sh
curl --fail-with-body -i http://127.0.0.1:8000/api/research/agent \
  -H 'Content-Type: application/json' \
  -d '{"question":"Compare Apple and Microsoft price change from 2025-01-01 to 2025-03-31 using fictional historical data."}'
```

Mocked tests cover the actual SDK wire exchange, preserved signatures/correlation,
selection validation, memoization and IDs, shared budgets/deadlines, API serialization,
and quote compatibility. No live model/provider calls are part of validation.

## Backend identity verification

`GET /api/me` and the watchlist routes below require a user access token. All existing health, quote,
history, and research routes remain public. Frontend integration is not part of
this milestone; the account route guard does not authorize backend requests.

Configure these backend-only variable names locally (placeholders shown):

```dotenv
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_REPLACE_WITH_YOUR_PUBLIC_KEY
```

Use the same hosted Supabase project as the frontend. Only HTTPS project origins
`https://<project-ref>.supabase.co` (optional trailing slash) are accepted; custom
domains, local Supabase, credentials, ports, query strings, and other paths are
not supported here. Only publishable keys are accepted. Never use a secret or
service-role key, database password, or signing secret. Missing/invalid settings
leave public routes working. No environment file is loaded automatically.

For later manual testing, after setting those variables in your local shell:

```sh
cd /Users/irvin/Documents/MarketSim/backend
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Send the signed-in user's access token in exactly one `Authorization: Bearer`
header to `/api/me` using a trusted local HTTP client. Do not paste tokens into
chat, logs, URLs, or shell history. Scheme matching is case-insensitive. The
entire ASCII header is limited to 8,192 characters; empty, duplicate, comma-joined,
or malformed credentials are rejected. Query, cookie, and body tokens are never
used. This endpoint does not refresh tokens or inspect unverified JWT claims.

The reusable dependency calls the fixed `/auth/v1/user` endpoint with per-request
`apikey` and `Authorization` headers. A separate lifespan-managed HTTPX client has
no retries, redirects, or environment proxies, a two-second connection timeout,
and a five-second overall deadline including response reading. Cancellation
propagates. There is no token-result cache and no shared mutable auth header.

| Result | HTTP response |
| --- | --- |
| Verified UUID from successful Auth response | 200, only `{"user_id":"<uuid>"}` |
| Missing/malformed header or documented user credential rejection | 401, safe detail and `WWW-Authenticate: Bearer` |
| Invalid/missing configuration or verification-service failure | 503, safe detail |

Success and authentication errors include `Cache-Control: no-store`. Documented
rejection codes are `bad_jwt`, `no_authorization`, `session_expired`,
`session_not_found`, `user_banned`, and `user_not_found` on 4xx responses other
than 429. Unknown errors, invalid JSON/user UUID, redirects, timeouts, 429, and
5xx return 503; raw provider details are never exposed or logged. CORS additionally
allows Authorization for the same two local origins; methods and cookie settings
are unchanged.

Official contracts consulted October 21, 2026:
[Supabase JWT verification](https://supabase.com/docs/guides/auth/jwts) and
[Auth error codes](https://supabase.com/docs/guides/auth/debugging/error-codes).
Supabase owns cryptographic verification; this works without assuming the
project's signing algorithm. Mocked rejections test our handling, not Supabase's
cryptographic verification. Tests use mock transports and forbid live requests.
Later manually check a real user UUID, absent/invalid credentials, and unchanged
public routes. Logout must not be treated as guaranteed immediate access-token
revocation: issued access tokens may remain usable until expiry. This milestone
adds no ownership policy, database access, or authorization of existing routes.

## Authenticated personal watchlist API

These routes use the existing SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY settings
and require one user Bearer token under the same validation rules as `/api/me`.
They do not change the public quote/history/research routes or the frontend's
fictional sample watchlist. There is no frontend or agent integration yet.

| Request | Success |
| --- | --- |
| GET /api/watchlist | 200 `{"items":[{"symbol":"AAPL","created_at":"2026-10-22T12:00:00Z"}]}`; sorted by symbol, empty list allowed |
| POST /api/watchlist with `{"symbol":" aapl "}` | 201 `{"symbol":"AAPL","created_at":"..."}` |
| DELETE /api/watchlist/AAPL | Empty 204, whether present or already absent |

The example timestamp is illustrative. Input is trimmed/normalized using the
existing symbol validator and restricted to AAPL/MSFT/NVDA. Extra POST fields,
including user_id, are rejected. Every request verifies identity through Auth.
The request-local context holds the verified UUID and original token; the token
uses SecretStr, is omitted from repr/serialization, and is never a response field.
`/api/me` retains its UUID-only response and existing verification behavior.

The Data API uses a separate lifespan-managed HTTPX client with at most three
connections, no environment proxies, redirects, or automatic retries. Headers
are set per request; no token is stored in shared defaults. A fixed validated
project URL determines `/rest/v1/watchlist_items`. GET/DELETE carry structured
owner filters and DELETE also filters the symbol. POST supplies the verified
owner explicitly, never a client-provided owner. Normal INSERT is used with
`return=representation, missing=default`, not upsert: duplicate saves cannot
update the original timestamp. DELETE requests a representation internally to
validate any returned owner/symbol before discarding it and returning 204.

Returned rows must have the expected UUID owner, supported canonical symbols,
and timezone-aware timestamps. Duplicates, mismatched write symbols, invalid
shapes/cardinality, and malformed data become safe service errors. Only symbol
and created_at are exposed. Database RLS remains authoritative and unchanged.
There is no watchlist or token-result cache.

A route-specific ten-second total deadline includes request processing, identity
verification, database access, and body reading. Auth still has its existing
five-second inner limit. Cancellation propagates to outstanding work. A timed-out
write may have completed: refresh the list before deciding whether to retry.

All handled watchlist responses, including validation errors, use
`Cache-Control: no-store`. Error details never echo input or upstream bodies:

- 422: invalid input.
- 401 with `WWW-Authenticate: Bearer`: missing/rejected credentials, including
  recognized Data API JWT errors PGRST301/PGRST302/PGRST303.
- 409: POST uniqueness violation 23505 (already saved).
- 403: recognized insufficient-privilege error 42501.
- 503: unavailable configuration/schema, timeout, transport/rate-limit/server
  failure, unrecognized upstream errors, redirects, or malformed results.

CORS now permits DELETE as well as GET/POST for the same two localhost origins;
Authorization/Content-Type and disabled cookie credentials are unchanged.

Official PostgREST documentation consulted October 22, 2026:
[table requests](https://docs.postgrest.org/en/stable/references/api/tables_views.html),
[response preferences](https://docs.postgrest.org/en/stable/references/api/preferences.html),
and [error codes](https://docs.postgrest.org/en/stable/references/errors.html).

Validation uses mocked Auth/Data API HTTPX transports and network guards. It
checks request ownership/headers, concurrent users, validation/error mapping,
response schemas, cancellation, the combined deadline, no write retries, cleanup,
CORS and existing route regressions. These mocks do not prove live Data API
integration or replace the real PostgreSQL/RLS tests under supabase/tests.

Before a later live integration check, separately review hosted migration
application, exposed schema and explicit table grants/RLS. No migration is
applied by this application. Then check two synthetic accounts through list/add/
duplicate/delete, confirm independent ownership, and ensure timestamps survive a
duplicate add. Never use administrative credentials or copy tokens into logs.
This milestone made no live requests and did not access or modify the hosted project.


## Private free end-of-day quote check

User-reported manual verification completed October 29, 2026 with research disabled:
AAPL, MSFT, and NVDA each returned HTTP 200 with `source=alpha_vantage`,
`data_kind=end_of_day`, and reported trading date `2026-10-28`. Repeated AAPL
returned `cache_hit=true` with unchanged quote values and the original `fetched_at`.
These checks establish successful provider responses and cache reuse, not independent
price accuracy, ongoing availability, or public-display permission. Historical data
remains fictional; real-data Gemini research is untested. No provider payloads or
prices were retained as fixtures.

Automated coverage uses synthetic provider payloads and mocked HTTP only. Use only a free
Alpha Vantage key; do not enable billing, buy a plan, or subscribe. The readiness
review checked [free access](https://www.alphavantage.co/support/),
[GLOBAL_QUOTE documentation](https://www.alphavantage.co/documentation/#latestprice),
and [terms](https://www.alphavantage.co/terms_of_service/) on October 27, 2026:
standard free access is 25 requests/day and the default quote is end-of-day.
This adapter does not request premium real-time/delayed entitlements. If free access
is rejected, stop and inspect the safe error; do not upgrade or retry repeatedly.

`MARKET_DATA_PROVIDER=demo` remains the default and explicit fictional mode.
`MARKET_DATA_PROVIDER=alpha_vantage` requires `ALPHA_VANTAGE_API_KEY` exclusively
in backend environment variables. Never put it in React/VITE configuration, URLs
entered in a browser, chat, logs, or committed files. Provider errors never fall
back to fictional quotes.

Use one backend worker, without reload, for this check. Successful quotes remain
cached for six hours; concurrent callers share each symbol's pending request.
The 20-attempt rolling-24-hour budget is process-local and counts failures. Restarting
resets it; additional workers/processes and other uses of the same key consume provider
quota independently. It is not an account-wide limit. Do not restart to evade quotas.
A fresh process plus the sequence below needs at most three provider attempts on success.
Avoid opening watchlist quote panels or using other clients during the check.

Trading date is the provider's reported date, not the retrieval date. Old dates remain
visible and valid; no exchange-calendar freshness guarantee is made. `fetched_at` records
retrieval only and is preserved on cache hits. A six-hour cache can retain an older EOD
quote after a newer one becomes available. The only accepted provenance pairs are
`demo/fictional` and `alpha_vantage/end_of_day`. Research preserves those fields and
cache status; frontend research validation rejects contradictory provenance/fictional flags
or bundle modes. History remains separate fictional 2024–2025 data in either mode.
Public demos must stay in fictional mode until display/redistribution rights are resolved.

Manual verification procedure (not part of automated validation):

1. Stop only your old MarketSim backend. Obtain a free key from the official free-key
   page yourself. In a local **zsh** terminal, enter it at the hidden prompt below;
   the value is not part of command history. Do not enable shell tracing.
2. Start on loopback without loading any environment file:

```zsh
cd /Users/irvin/Documents/MarketSim/backend
read -rs 'ALPHA_VANTAGE_API_KEY?Alpha Vantage free API key (hidden): '
printf '\n'
export ALPHA_VANTAGE_API_KEY
MARKET_DATA_PROVIDER=alpha_vantage RESEARCH_ENABLED=false .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
unset ALPHA_VANTAGE_API_KEY
```

3. In another terminal, run each command once, sequentially. Stop on an error;
   do not treat it as a reason to purchase access or loop retries:

```sh
curl --fail-with-body http://127.0.0.1:8000/api/stocks/AAPL/quote
curl --fail-with-body http://127.0.0.1:8000/api/stocks/MSFT/quote
curl --fail-with-body http://127.0.0.1:8000/api/stocks/NVDA/quote
curl --fail-with-body http://127.0.0.1:8000/api/stocks/AAPL/quote
```

4. Verify each successful response has the requested symbol, USD, `alpha_vantage`,
   `end_of_day`, valid prices, a reported trading date and a timezone-aware fetch time.
   The repeated AAPL response should have `cache_hit=true`, identical original
   `fetched_at`, trading date and values. Do not infer freshness from HTTP 200.
5. Stop the backend with Control-C; the following `unset` clears the key from that
   shell. To return to explicit demo mode, use:

```sh
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

No research submission, history-provider change, live test automation, or public
real-data deployment is authorized by this sequence. The recorded manual result above
is limited to that check; mocked tests cannot establish live entitlement or freshness.

## Internal real-history retrieval foundation

`app.real_history.HistoricalService` is an async service now exposed through the
opt-in `/history/provider` endpoint documented below, not an agent tool.
The original `/history` route, charts, metrics and historical
research still use the fixed fictional 2024–2025 fixtures. Quote configuration
never activates real history. The lifespan creates `app.state.historical_data`
in default demo mode, or alpha_vantage mode only when `REAL_HISTORY_ENABLED=true`,
and shares its HTTPX client and `ProviderBudget` with quotes.

The internal interface is `await service.get_history(HistoryRequest(...))` (a
validated dictionary also works). A caller-owned instance is constructed with
`HistoricalService(client, budget=shared_budget)` for demo mode or explicitly
`HistoricalService(client, budget=shared_budget, mode='alpha_vantage')` for real
retrieval. Close it with `await service.close()` before closing the HTTPX client.
Use the same `ProviderBudget` instance in `MarketData(client, budget=shared_budget)`.
The application lifespan already owns this setup and cleanup. Use the application
client's bounded connections, disabled transport logging, and default zero transport
retries. Custom callers must preserve these settings; redirects are explicitly
disabled on every history request.

Real mode reads only the existing backend `ALPHA_VANTAGE_API_KEY`, or an explicit
backend constructor argument. The endpoint additionally requires `REAL_HISTORY_ENABLED=true`; no keys
belong in frontend configuration. `HistoryRequest` accepts one supported normalized
symbol (AAPL/MSFT/NVDA), inclusive explicit dates and daily interval only. Python
inputs use `date` objects; `HistoryRequest.model_validate_json()` accepts ISO dates.
Extra fields, reversed ranges and intervals exceeding **90 calendar days** fail
before network access. This application bound is not a provider coverage guarantee.
It applies to both modes of this new wrapper; the existing fictional endpoint keeps
its original two-calendar-year contract.

The fixed request uses `TIME_SERIES_DAILY`, `outputsize=compact`, `datatype=json`
at `https://www.alphavantage.co/query`. The official
[daily documentation](https://www.alphavantage.co/documentation/#daily), checked
October 29, 2026, documents free compact access to the latest 100 observations;
full daily history requires premium access. This service uses only compact raw
prices: no billing, subscription, paid endpoint or premium fallback. A limited AAPL
live check is recorded below; MSFT/NVDA live history remains unverified.

The separate `RealHistoryResult` reports `source=alpha_vantage`,
`data_kind=end_of_day`, `adjustment_basis=unadjusted`, USD, requested range,
available snapshot range, actual returned range (null when empty), original UTC
retrieval timestamp, cache status, ordered OHLCV bars, timezone and limitations.
Coverage is `within_snapshot_bounds`, not exchange-calendar completeness. Requests
outside either snapshot boundary raise `HistoryError` with status 422 and typed
`available_range`; there is no silent partial success. An interval inside those
bounds may legitimately have no observations (`status=empty`).

All bars are validated, including those outside the requested subrange. Duplicate
JSON keys/dates fail before decoding can overwrite them. Dates remain dates;
observations are sorted ascending without filling gaps. OHLC must be finite,
positive and range-consistent. Missing OHLC fails. Volume must be a nonnegative
integer string or missing/null (preserved as null); booleans and malformed values
fail. Symbol metadata must match. Recognized IANA timezone metadata is preserved;
missing/unrecognized timezone becomes null, explicitly unknown. Arbitrary provider
text is not forwarded. Neither timezone nor retrieval time proves session completion
or freshness; no daily midnight timestamps or exchange calendar are fabricated.

Raw prices may contain split discontinuities. Splits/dividends are neither detected
nor adjusted. Real results intentionally fail the existing fictional metrics input
boundary; they contain no `fixture_range` or synthetic-weekday labels. No real data
is passed to Gemini or used to calculate returns/volatility in this milestone.

Fetches have a ten-second total network/body deadline and 256 KiB decoded body cap.
At most 100 bars are accepted. Only validated snapshots are cached: one per supported
symbol, at most three, for six hours. Subranges share snapshots and pending fetches.
Cache hits preserve original `fetched_at`; waiters joining a new fetch are not cache
hits. Expired snapshots are replaced, never accumulated into longer history. Failures
do not serve expired or fictional replacements. A range error can leave a valid
snapshot cached for a later narrower request. Cancelling one waiter does not cancel
shared work; shutdown cancels pending work, closes streams and clears the cache.

Quotes and real history share **20 attempted requests per rolling 24 hours**,
reserved before network awaits. Failures count; cache hits do not. Quote caching
and coalescing are unchanged. Use one worker: this process-local budget resets on
restart and cannot track other processes consuming the same provider key. Do not
restart to bypass quotas. No automatic retries are added. Safe errors distinguish
quota (429), provider/malformed data/oversized body (502), unavailable configuration
or closed service (503), and timeout (504), without raw messages or credentials.

Tests use self-authored fixtures and mocked transport for validation, cache/budget,
streaming bounds, cancellation, metrics rejection and unchanged fictional routes/tools.
Public-display, external-LLM and cache-retention
rights remain unresolved: the TTL is an engineering bound, not a license entitlement.
Public demos stay fictional.

### Manual verification — October 29, 2026

The user completed a local AAPL history check for 2026-10-01 through 2026-10-23.
It returned 17 observations with matching returned bounds, `source=alpha_vantage`,
`data_kind=end_of_day`, and `adjustment_basis=unadjusted`. The second identical
request reused the cache with identical bars and the original `fetched_at`.
The check permitted at most one upstream attempt. No Gemini calls or provider data
files were created.

This establishes successful AAPL retrieval and cache reuse, not independent price
accuracy, complete exchange-calendar coverage, MSFT/NVDA live-history verification,
adjustment support, or public-display permission. Existing charts and historical
research remain fictional.

### Procedure for any later local check

After reviewing private cache/storage terms and separately authorizing a minimal check:

1. Stop other provider consumers and keep `RESEARCH_ENABLED=false`. Supply the existing
   free key privately to backend environment variables; never paste it into chat.
2. Use a short local async harness with redirects/retries and transport logging disabled,
   one shared budget, and an explicitly real-mode history service. Do not load actual
   environment files. The original `/history` HTTP endpoint intentionally remains fictional.
3. Make one AAPL request covering at most 90 days and ending on a known past observation
   date. On range-unavailable, review available bounds before narrowing against the
   cached snapshot. Stop on other errors rather than retrying or upgrading.
4. Review summary provenance, count, ranges and timestamps. Repeat the accepted range
   once to verify unchanged bars, original `fetched_at` and `cache_hit=true`. Do not
   save payloads as fixtures, calculate metrics or send the data to Gemini.
5. Close the service/client and remove the key from that shell. Record actual outcomes.
   Further symbols and chart/research integration are separate reviewed milestones.

These steps are a proposal, not authorization to execute live requests.

## Opt-in provider-history endpoint (private local development)

`GET /api/stocks/{symbol}/history/provider?start_date=2026-10-01&end_date=2026-10-23`
returns the service's `RealHistoryResult`. Only the exact environment value
`REAL_HISTORY_ENABLED=true` enables this route, read at startup; unset, false,
misspelled and other values keep it disabled. Restart after changing configuration.
Neither quote mode nor key presence enables it. An absent/blank backend-only
`ALPHA_VANTAGE_API_KEY` produces a safe 503 when called, without breaking startup.
The example configuration defaults to `REAL_HISTORY_ENABLED=false`.

Both dates are required exactly once in YYYY-MM-DD format. Unknown query parameters
(including `interval`) and repeated parameters fail. Symbols normalize to AAPL,
MSFT or NVDA; dates must be ordered and span at most 90 calendar days inclusive.
Validation precedes enablement and retrieval, so malformed requests return 422 even
when disabled. No provider call occurs for invalid or disabled requests.

| HTTP | Meaning and body |
| --- | --- |
| 200 | Typed real result, including `status=ok` or `status=empty` inside snapshot bounds. |
| 422 | Input validation error, or unavailable snapshot range. The latter is `{"detail":"Requested range is unavailable in the compact snapshot.","available_range":{"start":"YYYY-MM-DD","end":"YYYY-MM-DD"}}`. |
| 429 | Shared local attempt budget exhausted or provider quota reached. |
| 502 | Provider HTTP rejection (including redirects), connection failure, malformed data, or oversized body. |
| 503 | Endpoint disabled, missing provider configuration, or closed service. |
| 504 | Provider transport timeout or total fetch deadline exceeded. |

Service failures use `{"detail":"safe application message"}`, with top-level
`available_range` only when supplied by the service. Framework missing/format errors
use FastAPI's usual 422 `detail` list; semantic input errors use a safe detail string.
No raw provider errors, bodies, request URLs or credentials are returned. There are
no retries, premium fallback or fictional substitutions. The same lifespan-owned
client, six-hour snapshot cache and quote/history budget are reused across requests;
there is no per-request client or separate provider allowance.

Responses preserve source, end-of-day labeling, unknown/null timezone where needed,
unadjusted basis, requested/available/returned ranges, nullable volume, retrieval
time, cache status and limitations. Retrieval time does not establish price freshness.
Raw prices have no split/dividend handling. No metric, chart or agent integration is
added: `/history`, charts and historical research remain fictional regardless of this flag.

**The flag is not authentication or a privacy boundary.** Bind the local server to
`127.0.0.1`, use one worker and keep the route disabled in public deployments pending
permissions. Do not expose it through a tunnel/proxy. Display, external-LLM and cache
retention rights remain unresolved. Strictly free: do not add billing or upgrade on errors.

### Manual endpoint verification — October 29, 2026

The user verified AAPL for the requested range October 1–23, 2026. The endpoint
returned 17 observations with `source=alpha_vantage`, `data_kind=end_of_day`, and
`adjustment_basis=unadjusted`. The first response reported `cache_hit=false`;
the repeated response reported `cache_hit=true`, with identical bars and unchanged
`fetched_at`.

This verifies one AAPL endpoint/cache flow, not independent price accuracy, other
symbols, display rights, or real-data metrics. Charts and historical research remain
fictional. No raw provider bars or credentials are stored in this verification record.

### Procedure for a later manual endpoint check

Stop the old backend and other provider consumers first. In Mac zsh, enter the key
at the silent prompt; no actual environment files are loaded. This starts only a local
backend, with fictional quotes and research disabled:

```zsh
(
  unsetopt XTRACE
  cd /Users/irvin/Documents/MarketSim/backend || exit 1
  trap 'unset ALPHA_VANTAGE_API_KEY' EXIT
  read -rs 'ALPHA_VANTAGE_API_KEY?Alpha Vantage API key: ' || exit 1
  print
  export ALPHA_VANTAGE_API_KEY
  MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false REAL_HISTORY_ENABLED=true \
    .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
)
```

In another terminal, request one AAPL range without saving the response to a file:

```zsh
curl --silent --show-error --fail-with-body \
  'http://127.0.0.1:8000/api/stocks/AAPL/history/provider?start_date=2026-10-01&end_date=2026-10-23'
```

Only after a successful response, repeat that exact command once while the same
server/cache is running. Verify `source=alpha_vantage`, `data_kind=end_of_day`,
`adjustment_basis=unadjusted`, identical bars and original `fetched_at`, with
`cache_hit=true` on the repeat. No automatic retry is configured. Stop on failure;
do not repeatedly retry or restart to bypass quotas. The date window is explicit,
not permanently valid: the compact snapshot moves over time. If unavailable, review
the returned bounds before separately deciding on a supported range.

Stop the server with Ctrl-C; the subshell removes its key. If a key was previously
exported in the parent shell, run `unset ALPHA_VANTAGE_API_KEY` there too. The manual
endpoint result above is separate from the earlier internal-service check; no
additional live requests were made while recording it. No Gemini calls are needed.

## Opt-in raw real-history metrics endpoint

`GET /api/stocks/{symbol}/history/provider/metrics?start_date=2026-10-01&end_date=2026-10-30`
returns the existing typed `RealHistoryMetrics` result. It uses the same startup
setting as provider history: only literal `REAL_HISTORY_ENABLED=true` enables it.
Missing provider configuration returns safe 503 without breaking public/demo startup.
This flag is not authentication or public-display permission. Keep it disabled in
public deployments; private local testing binds to `127.0.0.1` with one worker.

Both dates are required exactly once in exact YYYY-MM-DD format, ordered, with at
most 90 calendar days inclusive. Only AAPL/MSFT/NVDA are supported (case normalized).
Unknown/repeated parameters are rejected. Validation precedes enablement and any
provider access, using the same handling as `/history/provider`.

| HTTP | Meaning |
| --- | --- |
| 200 | Calculated result, including empty history or unavailable metrics when observations are insufficient. |
| 422 | Invalid input, or requested range outside snapshot bounds; the latter includes top-level `available_range`. |
| 429 | Shared local attempt budget or provider quota exhausted. |
| 502 | Upstream HTTP/connection, malformed data or oversized-response failure. |
| 503 | Disabled, missing configuration, or unavailable service. |
| 504 | Upstream timeout or fetch deadline exceeded. |

Service errors retain the safe `detail` response described above; no raw provider
bodies, URLs, credentials or exception details are exposed. Unexpected calculator
defects remain server errors, not caller validation failures.

The route retrieves history once from the lifespan-managed service, then calls
`calculate_real_history_metrics()`. It shares the HTTPX client, snapshot cache,
request coalescing and quote/history attempt budget. Calculation consumes no provider
attempts and fetches no extra observations for SMA/variability windows. Matching
cached history is reused with its original `fetched_at`; there are no retries.

The response includes raw-statistic names, Decimal strings, units, actual observation
windows/counts, provenance, requested/available/returned ranges, original fetch time,
cache metadata, and separate source/calculation limitations. It does not duplicate
bars or fabricate adjusted prices. Insufficient metrics have null values/windows and
explicit reasons, never substituted zeros. Raw price change is not total return;
corporate actions are unchecked. Raw-return variability is not a reliable
investment-risk measure and is not annualized. Calendar gaps are not filled, and
snapshot coverage does not prove exchange-calendar completeness.

The existing fictional `/history` and provider `/history/provider` contracts remain
unchanged. This milestone does not change frontend or Gemini integration; the
historical agent tool remains fictional. The earlier pure-calculator description
refers to the function itself; this route now provides its opt-in HTTP access.

For a **later separately authorized manual check**, use the silent-key local startup
command in the provider-history section above (research disabled, demo quotes, no
actual environment files). In another terminal, run the following history request
once, then the metrics request only if history succeeded. Do not save provider bars:

```zsh
curl --silent --show-error --fail-with-body \
  'http://127.0.0.1:8000/api/stocks/AAPL/history/provider?start_date=2026-10-01&end_date=2026-10-30'

curl --silent --show-error --fail-with-body \
  'http://127.0.0.1:8000/api/stocks/AAPL/history/provider/metrics?start_date=2026-10-01&end_date=2026-10-30'
```

With the same running service/cache, verify the metrics result has `cache_hit=true`,
the same `fetched_at` and ranges as history, unadjusted Alpha Vantage provenance,
string values and explicit unavailable reasons for any insufficient windows. Stop on
failure; do not automatically retry. The compact snapshot moves over time, so this
explicit window is not permanently valid; review available bounds if rejected.

### Manual metrics endpoint verification — November 2, 2026

The user verified AAPL history for October 1–30, 2026, returning 22 observations.
The subsequent metrics request returned `cache_hit=true` with the same `fetched_at`
as history. Provenance, ranges, string metric values, and explicit unavailable
SMA50 were preserved.

This verifies one endpoint/cache flow, not independent provider accuracy,
corporate-action adjustment, other symbols, or display permissions. No raw provider
bars or credentials are stored in this record. No additional live requests were
made while recording these user-reported results.

### Internal planning-only real-history research

`RealResearch(model, service, enabled=False).run(RealResearchInput(question=...))`
(in `app.real_research`) is a separate **planning-and-execution workflow**, not
an adaptive agent that inspects real results. It has no HTTP endpoint, startup
registration, frontend integration, or new environment flag. Internal callers
must explicitly pass `enabled=True`, an available `GeminiClient`, and the
existing `HistoricalService` configured as `alpha_vantage`. Demo mode, missing
configuration and closed clients fail before external calls. The caller retains
ownership of both clients and closes them using their existing lifecycle.

The order is fixed: validate instruction → one structured Gemini plan → validate
all plan fields → sequential history retrieval → existing raw calculator →
deterministic backend statements. Model content contains only the instruction,
static restrictions and the schema. Provider observations, metadata, metrics,
errors, accounts, sessions and watchlists are never added to model content.
There is no model call after retrieval starts, including on failures. Tests
capture the installed SDK's outbound HTTP body with mocked transport and check
sentinels on both success and failure. User-reported live planning and retrieval
status is recorded below; mocked tests alone do not verify live compatibility.

Questions must be trimmed, 1–1000 characters, and contain instructions only:
no personal information or pasted provider datasets. Extra fields and obvious
JSON/CSV datasets are rejected before planning. This small heuristic is **not**
a confidentiality guarantee for arbitrary user text. Exactly two explicit
YYYY-MM-DD date mentions in start/end order are required (same-day ranges are
allowed); missing/ambiguous dates yield clarification. The backend also checks
that planned dates match those mentions, are ordered and span no more than 90
calendar days inclusive. Interpreting the remaining natural-language intent is
model-dependent, not a guarantee that every unsupported phrase is detected.

The strict plan contains `status`, a fixed `reason`, `symbols`, `start_date`,
`end_date`, and `intents`. `planned/ready` requires one or two unique supported
symbols and one or two unique intents. Reports allow `raw_price_change`,
`raw_sma_20`, `raw_sma_50`, and `raw_return_sample_stddev_20`; comparison allows
only `raw_price_change` for exactly two symbols. Clarification/unsupported plans
have empty lists and null dates, with fixed reason codes and backend messages.
Arbitrary model prose, numerical findings, executable fields and extra fields
are rejected. Rankings, forecasts, advice and other comparisons are deferred.

Limits per invocation: one model request, 1,024 output tokens, at most 20 seconds
for planning, and at most 30 seconds overall (callers can shorten the overall
limit). There are no tools, continuations, repair calls or retries. At most two
history retrievals run sequentially, once per symbol, with no extra warm-up
observations. The injected service retains its snapshot cache, request coalescing
and shared quote/history attempt budget; calculation consumes no attempts.
Timeout/cancellation cleans up workflow tasks. As in the history service, a
shielded shared provider fetch may finish/cache after its waiter is cancelled;
the service owner remains responsible for final shutdown.

The compact `RealResearchResult` includes the validated plan when available,
`status`, safe `code/message`, `model_calls`, `history_retrievals`, per-symbol
errors, omissions, limitations, `rh1`/`rh2` evidence, and backend findings linked
to evidence IDs and metric keys. Evidence is existing `RealHistoryMetrics`,
without raw bars: Decimal strings, actual windows/counts, source timestamps,
cache flags, ranges and source/calculation limitations are preserved. Evidence
is revalidated and must match the requested symbol/range. Partial failures keep
successful evidence; empty/short history has unavailable metrics rather than
zero findings. Unexpected execution defects return `research_failed`, not a
misleading input error. Public results contain no raw provider/SDK error text.

Comparisons require available metrics with matching actual windows, counts,
units, currency, interval, source, data kind and adjustment basis. Fetch times
may differ. Relations use the serialized Decimal values, so displayed ties
remain ties. Incompatible inputs produce an omission rather than a comparison.
Raw descriptions retain `alpha_vantage/end_of_day/unadjusted` provenance:
corporate actions and calendar completeness remain unchecked, raw change is not
total return or shareholder performance, raw-return variability is not annualized
or a reliable investment-risk measure, and nominal SMAs do not rank investments.

This path does not change existing research flows: configured real quote values
**can still be sent to Gemini by existing quote explanation/agent flows**. Keep
`RESEARCH_ENABLED=false` when using real quotes pending the separate data-use
decision. Planning-only access does not establish public-display or external-model
permissions, nor does it sanitize arbitrary user-supplied text. Public demos
remain fictional; do not use this internal foundation as permission to deploy.

### Opt-in real-research HTTP endpoint

`POST /api/research/real` accepts only `{"question": "..."}` using the internal
`RealResearchInput` contract above. Questions are trimmed, nonempty, at most
1,000 characters, and instruction-only; extra fields and obvious pasted JSON/CSV
are rejected. The explicit response model is `RealResearchResult`: validated
plan, compact evidence (`rh1`, `rh2`), Decimal-string metrics, backend findings,
limitations, safe per-symbol errors, omissions and execution counts. Raw bars
are not returned. Gemini makes at most one planning call before retrieval and
never receives the retrieved observations, derived values or provider errors.

Enablement is independent: only literal `REAL_RESEARCH_ENABLED=true` enables
this route, and literal `REAL_HISTORY_ENABLED=true` is also required, together
with nonempty valid Gemini configuration and the backend Alpha Vantage key.
`RESEARCH_ENABLED=false` keeps `/api/research` and `/api/research/agent` disabled
even while the new route is enabled. Missing optional configuration does not
prevent health or fictional demo startup. There is one lifespan-managed Gemini
client shared when both workflows need it, and the existing real-history service,
HTTPX client, snapshot cache and shared quote/history budget are reused.

HTTP behavior (all expected responses have `Cache-Control: no-store`):

- **422:** invalid body; safe message without echoing rejected input.
- **503:** disabled, required history flag missing, or unavailable configuration.
- **429:** the shared process-local research slot is already occupied.
- **200:** completed workflow attempt. Inspect `status` and `code`, not HTTP status
  alone: clarification, unsupported, partial, unavailable and deadline timeout
  are valid outcomes. Provider failures remain safe per-symbol errors within
  this result; they do not trigger fictional substitution or another model call.
- **500:** unexpected execution defects, including the executor's
  `research_failed` outcome; a safe error is returned rather than claiming a
  successful attempt. The shared slot is released on failures and cancellation.

All three research routes share one non-queuing admission slot per process.
Existing limits remain one model call (maximum 20 seconds/1,024 output tokens),
two sequential history retrievals and 30 seconds overall; no retries, extra
warm-up data or background workflow is added. Snapshot reuse retains original
fetch timestamps. Run one backend worker: concurrency and provider attempt
budgets are process-local, not shared across processes or restarts. Shared history
fetches retain their existing shielded cancellation semantics.

This flag is not authentication or public-display permission. Bind to localhost,
keep public deployments disabled, and do not interpret the planning-only data
boundary as resolving provider/model data-use rights. Corporate actions remain
unchecked; raw price change is not total return, nominal SMA values do not rank
investment performance, and raw-return variability is not annualized or a
reliable investment-risk measure. Existing frontend and Gemini research flows
are unchanged. Mocked tests alone do not establish live Gemini compatibility;
see the user-reported verification status below.

Later manual check (not performed during implementation): ensure your private
backend environment has your keys for `ALPHA_VANTAGE_API_KEY` and `GEMINI_API_KEY`
and the configured `GEMINI_MODEL`. Never place key values in shell commands or
share them. Stop any old backend first. From the repository root:

```sh
cd /Users/irvin/Documents/MarketSim/backend
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false REAL_HISTORY_ENABLED=true REAL_RESEARCH_ENABLED=true \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --env-file .env
```

`.env` is loaded only when you later execute that startup command; no actual
environment file was read during implementation or validation. In a second
terminal, send one explicit request:

```sh
curl -i --max-time 40 http://127.0.0.1:8000/api/research/real \
  -H 'Content-Type: application/json' \
  --data '{"question":"Compare Apple and Microsoft raw closing-price change from 2026-10-01 to 2026-10-30."}'
```

Check `Cache-Control`, status/code, plan, execution counts, provenance, actual
windows and limitations. The compact provider snapshot moves over time; this
explicit window may become unavailable. An unavailable/partial result is not a
reason to automatically retry or change dates silently. This manual command can
consume one Gemini request and up to two shared provider attempts; it is not an
automatic validation step. Do not enable legacy research with real quotes pending
the separate evidence-to-model permission decision.

### Safe real-history failure diagnostics

The `app.real_history` warning logger emits only fixed diagnostic categories and
allowlisted metadata. It does not log provider notice text, response bodies,
headers, URLs, keys, exception messages, questions or financial observations.
Diagnostics do not change public message text, caches, provider budgets or retries.
HTTP-200 notice classification now uses the conservative shared quote/history
rule described below.

- `local_budget_exhausted`: the shared process-local budget rejected the attempt
  before upstream access. `upstream_status=None`; the local count is normally 20.
- `upstream_http_429`: the upstream HTTP status itself was 429.
- `upstream_notice_quota_match`: a provider notice matched explicit rejection
  wording. In service requests the upstream status is 200. `rule` is
  `explicit_quota_exhaustion` or `explicit_throttling`.
- `upstream_notice_other`: a provider notice did not match those quota rules;
  the existing 502 response remains unchanged and `rule=None`.

`symbol` is restricted to AAPL/MSFT/NVDA; unsupported values are omitted as
`None`. `upstream_status` and `local_attempt_count` are included when known.
Direct parser calls lack HTTP/budget context unless explicitly supplied. Counts
are a snapshot of the existing shared process budget at the diagnostic point,
not an upstream quota balance or a per-symbol counter. Concurrent work can also
contribute to that count. A failure emits one category at its known source.

HTTP-200 notices produce 429 only for explicit quota/limit exhaustion or reaching
wording, or explicit throttling (such as “too many requests”). Generic “rate
limit”, “requests per” and “call frequency” text alone is insufficient. Recognized
premium/access restrictions take precedence, including mixed restriction/limit
notices. Negated and hypothetical language, non-string notices and unknown text
remain safe 502 provider errors. This deliberately favors uncertainty over
claiming quota exhaustion and may leave unfamiliar genuine throttling text as 502.
Local budget exhaustion and upstream HTTP 429 are unchanged. No retries, fallback,
new provider attempts or limit increases are introduced.

Official [support](https://www.alphavantage.co/support/) and
[API documentation](https://www.alphavantage.co/documentation/) were checked on
November 7, 2026. They describe request allowances and premium access; the consulted
pages do not establish a formal machine-readable contract for these notice texts.
These rules are conservative application heuristics, not exact provider error
codes. New notice examples in tests are synthetic, not captured live responses.

The cause of the observed live MSFT notice remains unverified. The earlier
`rule=rate_limit`, HTTP 200, count 2 diagnostic proves only a match under the old
broad classifier, not daily exhaustion or the actual notice wording. New logs
still cannot establish full account entitlement or a particular quota window.
The research wrapper preserves successful evidence and withholds comparisons
when another symbol is unavailable. It continues to use safe status-based error
messages; raw notice text never reaches results, logs or Gemini.

Use only the safe categories for later diagnostics. Do not enable wire logging,
print provider bodies, automatically retry, or bypass provider restrictions.


### Real-research verification status — November 7, 2026

User-reported manual attempts on November 6 and 7 successfully completed live
Gemini planning for AAPL/MSFT and retrieved AAPL history with `cache_hit=false`.
MSFT returned an upstream HTTP-200 notice. The safe diagnostic recorded a match
under the earlier broad `rate_limit` rule with a local attempt count of 2; it did
not reveal the notice text or establish daily quota exhaustion.

The precise MSFT notice cause remains unverified. A successful live two-stock
comparison remains pending. The latest conservative classification changes were
tested offline only (234 mocked backend tests, Ruff and whitespace checks passed);
they have not been validated by another live request. No independent price
accuracy, public-display permission or corporate-action adjustment is established
by these checks. No raw provider bars, notice bodies or credentials are stored
in this verification record.

## Opt-in stock discovery (provisional compatibility)

`GET /api/stocks/search?q=company-or-ticker` requires literal
`STOCK_SEARCH_ENABLED=true` and backend-only `ALPHA_VANTAGE_API_KEY`, independent
of quote mode. Default is disabled. Queries are trimmed, 1–80 Unicode characters,
without control/format characters; only one `q` parameter is accepted. Names and
ticker punctuation are allowed. Invalid input returns 422 before provider access;
disabled/missing configuration or busy service returns 503, quota/budget 429,
provider/structure/size/connection failures 502, and timeout 504.

Results contain `query`, `source=alpha_vantage`, timezone-aware `fetched_at`,
`cache_hit`, and at most 20 matches. Each match contains exact `symbol`, `name`,
`instrument_type`, `region`, `currency`, `market_open`, `market_close`,
`provider_timezone`, and string `match_score`. Scores indicate search relevance,
not investment quality. Only exact Equity / United States / USD rows survive
filtering. All rows are structurally validated first: malformed out-of-scope rows
fail the request, while valid out-of-scope rows can produce a successful empty list.
Unknown fields, duplicate symbols/JSON keys, missing metadata and oversized results
fail safely. Metadata is not proof of an exchange, active listing or price access.

The provisional upstream fields are `bestMatches` and numbered fields `1. symbol`
through `9. matchScore` (name, type, region, marketOpen, marketClose, timezone,
currency in between). These names, the exact Equity/United States values and
punctuation handling are provisional beyond the limited live checks recorded below.
Synthetic fixtures reflect examples, not captured provider observations. Strict
validation intentionally fails closed if the actual contract differs.

Official [SYMBOL_SEARCH documentation](https://www.alphavantage.co/documentation/#symbolsearch)
checked November 14, 2026 establishes function/keywords/JSON/key parameters and
relevance scores; its static page does not embed the response schema. Public
[example reference](https://contextqmd.com/libraries/claude-scientific-skills/versions/2.34.1/pages/scientific-skills/database-lookup/references/alphavantage)
informed the provisional numbered schema; it is not official documentation.
[Official support](https://www.alphavantage.co/support/) lists a standard free
25-request daily allowance; no enhanced allowance is assumed for this project.

Search shares the existing 20-attempt rolling-24-hour process budget with quotes
and history (failures count). Exact trimmed queries coalesce; cache hits cost no
attempt. The LRU cache holds at most 32 results for 15 minutes using monotonic expiry,
retaining original fetch timestamps. At most three distinct searches are in flight.
The existing lifespan HTTPX client disables redirects/environment proxies; a
10-second total deadline and 64 KiB decoded-body ceiling bound retrieval. No retries,
prefetch, demo substitution, new client, or budget. Shutdown cancels pending work.
Use one local worker. Flags do not authenticate the route or establish display rights.

For one later user-run compatibility check, supply your key privately in the local
backend environment (never in a URL, chat, logs or command argument). Start:

```sh
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false REAL_HISTORY_ENABLED=false \
REAL_RESEARCH_ENABLED=false STOCK_SEARCH_ENABLED=true \
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Then make exactly one request, without retrying errors:

```sh
curl --get --data-urlencode 'q=Apple' http://127.0.0.1:8000/api/stocks/search
```

Check the normalized output for source, matches, exact metadata and fetch time.
A 502 may indicate provisional-schema incompatibility; do not enable raw provider
logging or loosen the filter. No such live check was run during implementation.
Existing quotes/charts/research and the database watchlist constraint still accept
only AAPL/MSFT/NVDA. Search selection does not extend their supported universe; the separate discovered-history
route described below is the only new-symbol retrieval flow.

### Search validation diagnostics

The reported live Apple search returned `Search provider returned invalid data.`;
a later manual diagnostic identified `field=provider_timezone rule=timezone_format`.
The rejected value and row remain unknown. This message covers malformed JSON/duplicate keys,
root/list/row shape, field validation, typed result validation, and the decoded-body
size ceiling. Provider notices use a different public error message.

The `app.stock_search` logger emits only fixed `stage`, `field`, and `rule`
identifiers. No values, queries, bodies, URLs or exception text are included.
`notice` distinguishes quota notices from other notices without their contents.
Valid empty results emit `empty/no_matches` or `empty/filtered` at INFO; they
remain successful. The helper rejects identifiers outside its allowlists.

All nine fields remain required strings. Search timezone metadata is now treated
as provider-reported display text: 1–200 characters, no surrounding whitespace or
control/format characters. It is not verified as an IANA identifier or UTC offset,
never used for timestamp conversion, and proves no trading-session completeness.
The frontend applies the same text checks. No other field rules or scope filter
changed; malformed out-of-scope rows still fail before filtering. Invalid timezone
text reports `field=provider_timezone rule=text`; missing fields report `missing`.
Synthetic tests cover multiple display formats, not the unknown rejected live value.
Limited user-reported live verification is recorded below; universal compatibility remains unverified.

After loading the updated code yourself, make at most one explicit local search
and share only the fixed diagnostic line and HTTP status. Do not enable HTTPX
debug logs, dump provider bodies, or share credentials. The diagnostic narrows
the failed rule but does not prove that relaxing it is correct. This investigation
made no live requests or server restarts.

Name failures distinguish fixed rules: `missing`, `wrong_type`, `empty`,
`over_length`, `control_character`, and `surrounding_whitespace`. Names now remove
only ordinary ASCII leading/trailing spaces before returning the result. Raw type,
200-character length and control/format-character checks run before trimming, so
padding cannot bypass the length limit and tabs/newlines are never silently removed.
Empty-after-trimming names fail. Other surrounding whitespace remains rejected.
Internal spacing, punctuation and Unicode letters are preserved exactly. Symbols
and other metadata are not normalized. Missing fields still fail before filtering.
No name value, query, provider text or exception is logged.

A later user diagnostic established `field=name rule=surrounding_whitespace`, but
not the precise value or row. This narrow normalization is covered by synthetic
tests, including malformed out-of-scope rows; limited live results are recorded below. The frontend already accepts the normalized contract and is unchanged.
The exact Equity/United States/USD filter is unchanged; no ETF support was added.


### User-reported manual search verification — November 19, 2026

- Apple search returned HTTP 200 with normalized equity matches.
- Browser AAPL search displayed Apple Inc and a local selection summary.
- After name normalization, QQQ search returned HTTP 200 with `matches: []`.

These checks confirm only those tested responses, not universal compatibility
or ETF support. The exact Equity / United States / USD filter remains unchanged.
Network-tab verification was not reported. Earlier rejected names/timezone values
and row identities remain unknown; no raw provider responses are stored here.

## Discovered-stock daily history

Search results now include an opaque `selection_ref` (32 random hexadecimal
characters) tied to the existing validated search-cache entry. It is eligibility
evidence, not a user credential or authentication. A reference permits only exact
symbols already present in that entry's Equity / United States / USD matches.
The server ignores no client metadata: extra name/currency/type/region parameters
are rejected. Currency is taken from the validated match, not inferred from a ticker.

`GET /api/stocks/discovered/history?selection_ref=…&symbol=…&start_date=…&end_date=…`
requires all four parameters exactly once, with exact YYYY-MM-DD inclusive bounds
and at most 90 calendar dates. Both `STOCK_SEARCH_ENABLED=true` and
`REAL_HISTORY_ENABLED=true`, plus the backend provider key, are required. Existing
quote mode can remain demo. A valid reference is required even on a history cache hit.
Do not use this route as a way to expand other endpoints' symbol contracts.

References expire with the search result after 15 minutes, do not renew on cache
hits, and become invalid on search-cache LRU eviction (32 entries), replacement,
shutdown or process restart. HTTP 409 means explicitly search and select again;
there is no automatic re-search. Missing parameters are 422. Disabled/missing
configuration or three occupied history fetch slots returns safe 503. Other statuses:
200 for data or an explicitly empty interval within snapshot bounds; 422 for invalid
input/range-unavailable (with `available_range` when known); 429 budget/quota;
502 upstream/connection/invalid-data failure; 504 timeout. No raw provider errors.

History retrieval reuses the same fixed TIME_SERIES_DAILY request, parser, lifespan
HTTPX client and shared quote/search/history 20-attempt budget. Provider symbol
punctuation is forwarded unchanged and response identity must match exactly. The
shared history cache is now a 32-symbol LRU with the existing six-hour monotonic
TTL; cache hits preserve fetched_at. At most three distinct history fetches are
in flight, with same-symbol coalescing. Cancelling one waiter does not cancel a
shared fetch; shutdown cancels and drains tasks and clears caches. No retries or
extra warm-up observations. Use one local worker; caches/references/budgets are
process-local, so restarts invalidate selections and multiple workers do not share state.

The separate `DiscoveredHistoryResult` preserves raw/unadjusted provenance, exact
symbol, USD currency, requested/available/returned ranges, timestamps, nullable
volume, coverage and ordered OHLCV bars. A separate explicit metrics request can
calculate raw descriptions for this same validated selection. `RealHistoryResult`, existing history/metrics endpoints, quotes,
research tools and demo fixtures remain three-symbol contracts. Watchlist membership
is separately broadened by the saved-ticker migration described below. Selection does not prove an active listing, history availability,
exchange-calendar completeness, adjustment support or public-display rights.

### Later private-local check (not executed automatically)

Privately configure the existing backend key, then run one backend worker bound to
127.0.0.1 with search/history enabled, demo quotes, and both research flags disabled.
In the frontend enable search and real history with the existing API base URL.
Search explicitly for one equity outside AAPL/MSFT/NVDA (for example, IBM), select
an eligible returned row, then choose a recent short range and click **Load price
history** once. Search and an uncached Load each consume an upstream attempt.
Inspect exact symbol, provenance, ranges, nullable data, chart/table and limitations.
A repeat Load within cache expiry should reuse fetched_at; do not automatically
retry provider/quota failures. A stale selection requires explicit Search again.
No live compatibility for discovered-symbol history is established by mocked tests.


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

## Explicit raw metrics for discovered equities

`GET /api/stocks/discovered/history/metrics?selection_ref=…&symbol=…&start_date=…&end_date=…`
uses exactly the discovered-history query rules and both `STOCK_SEARCH_ENABLED=true`
and `REAL_HISTORY_ENABLED=true`. All four parameters are required once; no other
parameters or client prices/metadata are accepted. Dates are exact YYYY-MM-DD,
ordered, inclusive, at most 90 calendar days. Cached discovery must still contain
the exact symbol: expired, evicted, forged or restarted references return safe 409
even if history is cached. References are eligibility evidence, not authentication.

The route retrieves history once and calls the separate
`calculate_discovered_history_metrics(DiscoveredHistoryResult)` adapter. It shares
the original calculator's arithmetic and rounding; the original
`calculate_real_history_metrics` still requires its three-symbol result type.
No formulas, budgets, retries, warm-up retrievals or research tools are added.
The same snapshot cache, coalescing, HTTPX client and provider attempt budget apply.
History followed by metrics can reuse the snapshot with its original `fetched_at`;
calculation itself consumes no provider attempts.

The compact `DiscoveredHistoryMetrics` response contains no bars. It preserves
exact symbol/USD, alpha_vantage/end_of_day/unadjusted provenance, requested,
available and returned ranges, timestamp/cache metadata, observation counts and
separate source/calculation limitations. Four raw statistics retain six-decimal
strings, actual windows, units and explicit unavailability reasons. Empty or short
history is a successful calculation result, not a substituted zero.

Both success and safe errors use `Cache-Control: no-store`. Statuses: 200 result;
409 missing/expired eligibility; 422 malformed query or range unavailable (with
available bounds when known); 429 local/provider quota; 502 upstream/invalid data;
503 disabled, missing configuration or concurrency limit; 504 timeout.
Unexpected calculator defects are not reclassified as user input failures.

Raw price change is not total return. Corporate actions remain unchecked; raw
variability is not a reliable investment-risk measure. Public display permissions
remain unresolved; keep this opt-in flow private-local. Offline mocked coverage is supplemented by the user-reported IBM metrics check
below. The November 20 check above did not exercise discovered metrics.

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

### Single selected-stock planning research

`POST /api/research/real/discovered` accepts exactly `selection_ref`, `symbol`,
and `question`. Use a current reference and exact symbol from discovery; for
example, an instruction is “Report raw price change and SMA20 from 2026-12-01
to 2026-12-10.” Exactly two explicit ISO dates, in order, spanning at most
90 inclusive calendar days are required. Only one stock and one or two
report-only metric intents are supported. Comparisons are rejected. Natural-language
target mismatch/ambiguity detection remains model-dependent; explicit plan symbol
and date binding is enforced by backend validation.

Requires existing `STOCK_SEARCH_ENABLED=true`, `REAL_HISTORY_ENABLED=true`,
`REAL_RESEARCH_ENABLED=true`, and backend-only Alpha Vantage/Gemini configuration.
All remain opt-in; flags are not authentication or public-display permission.
The resolver validates eligibility before taking the shared research slot or
calling external services. Accepted selection metadata is copied into request-local
state: subsequent reference expiry/eviction does not invalidate that bounded request.
Invalid/expired references require an explicit new search, never automatic renewal.

One structured Gemini call receives only the exact selected symbol and instruction
(no discovery reference, account metadata, retrieved prices, bars or calculated
values). Its validated plan precedes at most one history retrieval. Backend code
calculates and renders findings with `drh1` evidence references, exact Decimal
strings, actual windows, counts and unavailable reasons. No provider results are
returned to Gemini. The existing snapshot cache, coalescing, HTTPX lifecycle and
shared quote/history/search attempt budget are reused. Model timeout is at most
20 seconds and the workflow deadline is 30 seconds; there are no retries.
Cancellation releases the shared research slot, but cancelling a waiter cannot
undo an already-started request or necessarily cancel a coalesced provider fetch.

Responses use `Cache-Control: no-store`: 422 for invalid input, 409 for an
unavailable reference, 503 for disabled/unavailable configuration, 429 when the
shared research slot is occupied, and safe 500 for unexpected execution defects.
HTTP 200 carries typed answered/partial/unavailable/clarification/unsupported
outcomes, counters, plan, evidence, findings, omitted reasons and limitations.
Provider failures are safe per-symbol errors within that result; empty/short
history retains evidence and explicit unavailable metrics. No fictional fallback.
Raw price change is not total return, corporate actions remain unchecked, and
raw-return variability is neither annualized nor a reliable investment-risk measure.
Existing three-stock research, fictional tools and watchlist contracts are unchanged.

Offline tests use synthetic fixtures and captured mocked SDK requests. One
user-reported live success is recorded below; broader live compatibility and
comprehensive mounted-browser behavior remain unverified.
Structured-output behavior follows the [Gemini documentation](https://ai.google.dev/gemini-api/docs/structured-output)
and installed SDK configuration (one attempt, bounded timeout, no tools); schema
compliance alone does not establish semantic target accuracy.

Later manual check (not automated): configure backend-only keys privately, then from
`backend`, start one local worker:

```sh
MARKET_DATA_PROVIDER=demo RESEARCH_ENABLED=false STOCK_SEARCH_ENABLED=true REAL_HISTORY_ENABLED=true REAL_RESEARCH_ENABLED=true DISCOVERED_QUOTES_ENABLED=false .venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000 --workers 1
```

Use the frontend procedure below/in its README. Searching consumes a provider
attempt; submitting research consumes one model call and potentially one history
attempt. Choose dates inside the moving compact snapshot. Never paste provider
bars or account credentials into the instruction. Public deployment and external
data-use permissions remain separate unresolved concerns.

Selected-stock planner diagnosis: a manual IBM instruction for 2026-11-02 through
2026-11-30 returned `invalid_model_output` after one model call and zero history
retrievals. The actual rejected output is unknown; no cause or live compatibility
is inferred from that result. A synthetic valid plan for the same instruction passes
offline. The captured outbound schema matches `DiscoveredPlan`; cross-field status,
unique intents and exact request binding are additional backend checks.

Safe server diagnostics now emit only fixed `category`/`field` identifiers:
`malformed_json`, `schema_invalid`, `unsupported_intent`, `inconsistent_plan`,
`duplicate_intent`, `date_mismatch`, `symbol_mismatch`, `response_shape`, or
`response_size`. Symbol mismatch retains its clarification behavior. No actual
field values, output, instruction, reference or exception strings are logged.
One later explicit manual attempt can identify the first failing stage; share only
that diagnostic category/field and the safe public outcome, never raw model output.
These diagnostics do not loosen validation or add retries/provider retrievals.

A subsequent manual attempt returned `model_unavailable` with no invalid-plan log.
That public message also covers failures inside the SDK call, before plan extraction.
`Discovered planner call failure` now reports fixed categories and, only when valid,
a numeric HTTP status: timeout, transport, authentication rejection (401), permission
(403), quota/throttling (429), model-or-resource-not-found (404), service unavailable
(503), other request/server errors, response JSON decoding, SDK validation or unknown
failure. A 404 does not prove a model was removed; 403 does not establish bad credentials;
429 does not distinguish daily quota from throttling. SDK validation may concern
request configuration or response deserialization. Unknown exceptions stay unknown.
No message/body/status string is inspected or logged. Public outcome mapping, model,
limits, timeouts and retries remain unchanged. The live cause is still unverified;
one later explicit attempt can expose only the fixed category and numeric status.

An earlier user-reported attempt reached plan validation and logged only
`unsupported_intent field=kind`. This establishes a rejected intent operation,
not its actual value. Offline capture showed the installed SDK passed Pydantic's
`kind: {type: string, const: report}` through unchanged; response extraction does
not rename or convert kinds. Backend validation still requires literal `report`.
The dedicated outgoing schema now represents that same restriction with
`enum: [report]`, documented for strings in Google's
[structured-output guide](https://ai.google.dev/gemini-api/docs/structured-output)
(checked December 12, 2026). The supported-subset list does not list `const`;
this is compatibility hardening, not proof that the live service ignored it.
The prompt explicitly distinguishes operation `kind` from `metric`, gives a static
raw-change/SMA20 intent example, and forbids converting comparisons into reports.
Captured mocked HTTP tests cover this transmitted schema and the unchanged strict
parser, missing/invalid/wrong-type kinds, one model call, zero history retrievals
on rejection, no evidence in model requests and one-attempt SDK configuration.
The actual rejected value and the cause of earlier failures remain unknown despite
the later success recorded below. No arbitrary kinds are accepted or repaired.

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

### Paper-trading cash account

After the [database migration and isolation checks](../supabase/README.md), use
the same Supabase project URL, publishable key and verified user token as the
watchlist. Both methods on `/api/paper-account` accept no body or query parameters.

- GET returns 200 with `{"account":null}` when the account has never been opened.
- Explicit POST invokes the no-argument initialization RPC once and reads back the
  result. First creation and repeats return 200 with the same account structure.
- An account contains `currency` (USD), `cash`, `created_at`, and `opening_funding`
  with `amount` and `created_at`. Monetary values are two-place decimal strings.
  Opening funding is exactly `100000.00` virtual USD. This endpoint does not
  place orders or calculate portfolio value.

Responses are no-store. Missing/rejected credentials yield 401, denied access 403,
unexpected parameters 422, and unavailable configuration, database failures,
invalid representations or deadline expiry 503. The ten-second deadline includes
authentication and readback. A failed POST may already have committed. Reconcile
with GET before another explicit attempt. No automatic write retries, quotes or AI
requests are involved. Database grants and RLS also protect direct Data API access.

#### Local verification — December 17, 2026

All 292 backend tests, Ruff and pip check previously passed. The mocked Data API
tests cover account creation, exact decimal serialization and readback after a lost response.

The hosted migration was applied and its history and catalog metadata verified.
In a manual browser check, the user reported that creating the paper account
displayed `100000.00` USD and one opening-funding entry. Refreshing, reloading,
and signing out and back in preserved the balance and creation timestamp.
Two-account browser isolation and network-request inspection remain pending.
The browser check did not independently inspect the raw PostgREST response.

## Paper orders — opt-in backend

These routes simulate whole-share orders at a recorded Alpha Vantage end-of-day
price. There is no market fill, valuation, corporate-action adjustment, short
selling or margin. The frontend controls require a separate opt-in. Keep the feature
disabled outside reviewed private testing.

### Configuration

- Only `PAPER_TRADING_ENABLED=true` enables these five routes. They require the
  existing Supabase project URL, publishable key and per-request bearer token.
  The backend verifies the user anew and derives the owner from that identity.
- Preview additionally requires `STOCK_SEARCH_ENABLED=true`,
  `DISCOVERED_QUOTES_ENABLED=true` and the backend Alpha Vantage key. Legacy
  quotes can stay in demo mode. There is no demo execution price or Gemini call.
- Preview, confirm and status require the [restricted database login and
  migration](../supabase/README.md#paper-order-api-integration). Keep
  `PAPER_ORDER_DB_PASSWORD` backend-only. Set `PAPER_ORDER_DB_HOST` to the
  matching `db.<project-ref>.supabase.co` or dashboard-confirmed
  `aws-<number>-<region>.pooler.supabase.com` session host. The database is
  `postgres` on port 5432. The username is fixed to `marketsim_order_api`
  with the project suffix added for the pooler. Hosted connections require
  TLS with certificate and hostname verification.
- Leave `PAPER_ORDER_DB_CA_FILE` empty or unset to use Python's default trust
  store. If the project CA is missing, download the PEM certificate from
  [Supabase Database Settings → SSL Configuration](https://supabase.com/docs/guides/platform/ssl-enforcement)
  and set `PAPER_ORDER_DB_CA_FILE=/absolute/path/to/supabase-ca.crt` on the
  backend. Use a file outside the repository that only trusted users can
  modify. This adds trust only to the order database SSL context and preserves
  its default roots and verification settings. If the configured file is
  missing, unreadable or invalid, the execution pool stays unavailable.
  There is no fallback to a connection without the configured CA.
  The CA setting alone does not enable trading.
- Only the isolated test harness should use `PAPER_ORDER_LOCAL_TEST=true`.
  This accepts only `127.0.0.1:55432` without TLS. It does not redirect Auth or
  the Data API to localhost. The test replaces those transports with fixtures.
- The [asyncpg 0.31.0 driver](https://pypi.org/project/asyncpg/0.31.0/) supports
  the project's Python 3.10+ baseline and PostgreSQL 17. Its
  [pool and transaction API](https://magicstack.github.io/asyncpg/current/api/index.html)
  manages a lazy pool of at most three connections per worker. Connect, acquire,
  database statement and driver command timeouts are 2, 3, 3 and 4 seconds
  respectively. Each route has a 20-second deadline including verification.
  Missing execution settings leave the rest of the application available.

### HTTP contract

All five routes use `Cache-Control: no-store`. Supply no query parameters except
the optional read cursor. Successful requests return HTTP 200.

1. `POST /api/paper-orders/preview` accepts only `selection_ref` (the current
   search reference), exact `symbol`, `side` (`buy` or `sell`) and integer
   `quantity` (1–10000). An existing paper account and eligible discovered
   US equity in USD are required before quote retrieval. The quote uses the
   shared cache, coalescing, concurrency cap and attempt budget. Execution
   uses Decimal parsed directly from the original fixed-point price string,
   with up to eight fractional digits. The public float remains display-only.
2. Show the pending terms before confirmation. The response includes the
   preview UUID, symbol, side, shares, eight-place unit price, two-place
   total and fees, source, data kind, currency, instrument type, region,
   trading date, original fetch time, creation time and expiry. Money uses
   strings. Fees are zero and the final total rounds half up to cents.
   No funds or shares are reserved. The database caps validity at 120 seconds,
   six hours since retrieval and the end of the fourth New York calendar day
   after the trading date, whichever comes first.
3. After explicit user confirmation, send an empty
   `POST /api/paper-orders/{preview_id}/confirm`. The database commits
   `executed`, `expired`, `insufficient_cash`, `insufficient_shares` or
   `overflow`. Only execution has non-null `executed_at` and `cash_after`.
   Repeated confirmation of the same preview returns the stored decision,
   including the original execution receipt after expiry.
4. Use `GET /api/paper-orders/{preview_id}` to reconcile uncertain outcomes.
   Cancellation or lost responses cannot reverse a commit. With the
   [reconciliation migration](../supabase/README.md#order-reconciliation-and-deployment-order),
   status may finalize an elapsed preview as expired under the account lock.
   Use the writable READ COMMITTED execution pool. Status never places an order.
   A two-second lock timeout returns HTTP 503 without a decision. A pending or
   unavailable response leaves the outcome unresolved. Check again explicitly before
   considering another order. Never retry a write automatically. Neither status
   nor confirmation requests a quote or requires a current discovery reference.
5. `GET /api/paper-holdings` and `GET /api/paper-trades` use the user-scoped
   Data API and RLS independently of the execution pool. Each returns
   `{items, next_cursor}` with at most 25 items and one-row lookahead.
   Pass the returned cursor URL-encoded as `?cursor=...` until null. Holdings
   use ascending exact symbols and string quantities for BIGINT precision.
   Trades use descending execution time and preview UUID, bounded integer shares
   and decimal strings. Cursors are positions only. Refresh for concurrent changes.

Errors include 401 for missing or rejected authentication, 403 for denied
Data API access, 404 for unknown or foreign previews, 409 for missing accounts
or stale selections, 422 for invalid input, 429 for provider limits, 502 for
unusable quotes, 504 for provider timeout and 503 for disabled, unavailable or
uncertain operations. A confirmation failure after submission directs the user
to status. No client-supplied price, cash, user ID or replacement terms are accepted.

### Local verification — December 18, 2026

305 mocked backend tests passed, along with Ruff and pip check. A separate
[local integration run](../supabase/README.md#paper-order-api-integration)
used the real restricted login and functions with synthetic quotes and mocked
HTTP.

### Hosted database connectivity

The user reported a successful TLS connection through the hosted session
pooler with trading disabled. The check used `connection_settings()` with
the configured CA and passed `check_login()`. Both identities started as
`marketsim_order_api`. In a read-only transaction, `SET LOCAL ROLE
marketsim_execution` changed `current_user` while `session_user` remained
`marketsim_order_api`. After the transaction, `current_user` reverted to
`marketsim_order_api` and the connection closed.

The check accessed no financial records and called no account or order
functions. [Direct HTTP isolation](../supabase/README.md#local-http-isolation-verification)
passed locally with synthetic JWTs. The [grant correction](../supabase/README.md#paper-account-grant-review)
was deployed and verified on the hosted project.

In one [hosted browser check on December 30, 2026](../frontend/README.md#hosted-ibm-paper-trading-verification),
the user reported distinct receipts for a simulated one-share IBM buy and
sale using the same end-of-day snapshot. Both trades persisted after reload.
Hosted two-user isolation and recovery after an uncertain confirmation
remain unverified.

### Private order check configuration

Keep orders disabled during security review. For a later approved check, use
the following backend process settings from `backend/`. Supply the publishable
key, Alpha Vantage key and restricted login password privately through a
password manager or hidden prompts. Never put secrets in command arguments.

```ini
SUPABASE_URL=https://qptlizibcvoswotrdhrh.supabase.co
SUPABASE_PUBLISHABLE_KEY=<project publishable key>
PAPER_ORDER_DB_HOST=aws-0-us-east-1.pooler.supabase.com
PAPER_ORDER_DB_PASSWORD=<marketsim_order_api password>
PAPER_ORDER_DB_CA_FILE=/Users/irvin/.postgresql/marketsim-supabase-ca.crt
PAPER_ORDER_LOCAL_TEST=false
ALPHA_VANTAGE_API_KEY=<private provider key>
MARKET_DATA_PROVIDER=demo
RESEARCH_ENABLED=false
REAL_RESEARCH_ENABLED=false
REAL_HISTORY_ENABLED=false
STOCK_SEARCH_ENABLED=true
DISCOVERED_QUOTES_ENABLED=true
PAPER_TRADING_ENABLED=false
```

The CA path is specific to the verified local Mac. Keep certificate and
hostname verification enabled. The legacy quote mode stays fictional while
discovery and explicit previews use Alpha Vantage. Start one local worker
with the settings already in its environment.

```sh
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Only after separate authorization for the two simulated trades, change
`PAPER_TRADING_ENABLED` to `true` for that process and follow the
[browser checklist](../frontend/README.md#first-hosted-paper-order-check).
