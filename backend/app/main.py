import logging
import os
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.auth import Identity, IdentityVerifier, require_identity
from app.discovered_research import (
    DiscoveredResearch,
    DiscoveredResearchInput,
    DiscoveredResearchResult,
)
from app.gemini_client import DEFAULT_MODEL, GeminiClient, configured_client
from app.historical_data import HistoricalInput, HistoricalResult, get_history
from app.market_data import (
    DiscoveredQuote,
    MarketData,
    ProviderBudget,
    Quote,
    QuoteError,
)
from app.order_database import execution_pool
from app.paper_account import PaperAccounts
from app.paper_account import router as paper_router
from app.paper_orders import router as orders_router
from app.real_history import (
    DiscoveredHistoryResult,
    HistoricalService,
    HistoryError,
    HistoryRequest,
    RealHistoryResult,
)
from app.real_history_metrics import (
    DiscoveredHistoryMetrics,
    RealHistoryMetrics,
    calculate_discovered_history_metrics,
    calculate_real_history_metrics,
)
from app.real_research import MESSAGES, RealResearch, RealResearchResult
from app.real_research_plan import RealResearchInput
from app.research_agent import AgentInput, AgentResult, ResearchAgent
from app.research_explanation import ResearchExplanation, ResearchInput, ResearchResult
from app.research_explanation import explanation as research_outcome
from app.stock_search import SearchResult, StockSearch
from app.watchlist import WatchlistService
from app.watchlist import router as watchlist_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # HTTPX INFO logs include request URLs; suppress transport logs containing keys.
    for name in ('httpx', 'httpcore', 'google.genai', 'google.genai._api_client', 'google.genai.models'):
        logging.getLogger(name).disabled = True
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0), follow_redirects=False,
                                 trust_env=False, limits=httpx.Limits(max_connections=3)) as client, httpx.AsyncClient(
            timeout=httpx.Timeout(5.0, connect=2.0), follow_redirects=False, trust_env=False,
            transport=httpx.AsyncHTTPTransport(retries=0, trust_env=False),
    ) as auth_client, httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=2.0), follow_redirects=False, trust_env=False,
            transport=httpx.AsyncHTTPTransport(retries=0, trust_env=False,
                                             limits=httpx.Limits(max_connections=3)),
    ) as data_client, execution_pool() as pool:
        app.state.order_pool = pool
        app.state.paper_accounts = PaperAccounts(data_client)
        app.state.watchlist = WatchlistService.configured(data_client)
        app.state.identity = IdentityVerifier.configured(auth_client)
        budget = ProviderBudget()
        search = StockSearch(client, budget=budget,
                             enabled=os.environ.get("STOCK_SEARCH_ENABLED", "false") == "true",
                             api_key=os.environ.get("ALPHA_VANTAGE_API_KEY", ""))
        app.state.stock_search = search
        service = MarketData(client, budget=budget)
        app.state.market_data = service
        app.state.discovered_quotes_enabled = os.environ.get('DISCOVERED_QUOTES_ENABLED', 'false') == 'true'
        app.state.real_history_enabled = os.environ.get('REAL_HISTORY_ENABLED', 'false') == 'true'
        history = HistoricalService(client, budget=budget,
                                    mode='alpha_vantage' if app.state.real_history_enabled else 'demo')
        app.state.historical_data = history
        legacy_model = configured_client()
        model = legacy_model
        real_enabled = os.environ.get('REAL_RESEARCH_ENABLED', 'false') == 'true'
        if model is None and real_enabled:
            key = os.environ.get('GEMINI_API_KEY', '').strip()
            model_name = os.environ.get('GEMINI_MODEL', DEFAULT_MODEL).strip()
            if key and model_name:
                try:
                    model = GeminiClient(key, model_name)
                except (ValueError, TypeError, RuntimeError, OSError):
                    # Missing/invalid optional configuration must not break demo startup.
                    model = None
        app.state.research = ResearchExplanation(legacy_model)
        app.state.research_agent = ResearchAgent(legacy_model)
        app.state.real_research = RealResearch(model, history, enabled=real_enabled)
        try:
            yield
        finally:
            try:
                if model is not None:
                    await model.close()
            finally:
                try:
                    await history.close()
                finally:
                    try:
                        await search.close()
                    finally:
                        await service.close()


app = FastAPI(title='MarketSim API', lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
    allow_methods=['GET', 'POST', 'DELETE'],
    allow_headers=['Content-Type', 'Authorization'],
    allow_credentials=False,
)

app.include_router(watchlist_router)
app.include_router(paper_router)
app.include_router(orders_router)


@app.get('/api/me', response_model=Identity, responses={
    401: {'description': 'Missing or rejected user credential'},
    503: {'description': 'Identity verification unavailable'},
})
async def get_me(response: Response, identity: Annotated[Identity, Depends(require_identity)]) -> Identity:
    response.headers['Cache-Control'] = 'no-store'
    return identity


@app.get('/health')
def get_health() -> dict[str, str]:
    """Confirm the API responds, without checking external services."""
    return {'status': 'ok', 'service': 'marketsim-api'}


@app.get('/api/stocks/search', response_model=SearchResult)
async def search_stocks(request: Request, response: Response, q: str = '') -> SearchResult:
    response.headers['Cache-Control'] = 'no-store'
    if set(request.query_params) != {'q'} or len(request.query_params.getlist('q')) != 1:
        raise HTTPException(status_code=422, detail='Supply only q, once.')
    try:
        return await request.app.state.stock_search.search(q)
    except QuoteError as error:
        raise HTTPException(status_code=error.status, detail=error.detail) from None


@app.get('/api/stocks/discovered/quote', response_model=DiscoveredQuote)
async def discovered_quote(request: Request, response: Response, selection_ref: str = '', symbol: str = ''):
    headers = {'Cache-Control': 'no-store'}
    response.headers.update(headers)
    if set(request.query_params) != {'selection_ref', 'symbol'} or any(
        len(request.query_params.getlist(field)) != 1 for field in ('selection_ref', 'symbol')
    ):
        raise HTTPException(422, 'Supply only selection_ref and symbol, once each.', headers=headers)
    if not request.app.state.discovered_quotes_enabled:
        raise HTTPException(503, 'Discovered quotes are disabled.', headers=headers)
    try:
        selection = request.app.state.stock_search.resolve(selection_ref, symbol)
        return await request.app.state.market_data.get_discovered_quote(selection)
    except QuoteError as error:
        raise HTTPException(error.status, error.detail, headers=headers) from None


@app.get('/api/stocks/discovered/history', response_model=DiscoveredHistoryResult, responses={
    409: {'description': 'Selection evidence unavailable; perform an explicit search again'},
    422: {'description': 'Invalid input or snapshot range unavailable; available_range when known'},
    429: {'description': 'Shared attempt budget or provider quota exhausted'},
    502: {'description': 'Safe provider failure'},
    503: {'description': 'Disabled, unconfigured or busy'},
    504: {'description': 'Provider timeout'},
})
async def discovered_history(request: Request, response: Response,
                             selection_ref: str = '', symbol: str = '', start_date: str = '', end_date: str = ''):
    return await _discovered_history(request, response, selection_ref, symbol, start_date, end_date)


async def _discovered_history(request, response, selection_ref, symbol, start_date, end_date):
    response.headers['Cache-Control'] = 'no-store'
    fields = {'selection_ref', 'symbol', 'start_date', 'end_date'}
    if set(request.query_params) != fields or any(len(request.query_params.getlist(f)) != 1 for f in fields):
        raise HTTPException(422, 'Supply only selection_ref, symbol, start_date and end_date, once each.', headers={'Cache-Control': 'no-store'})
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start.isoformat() != start_date or end.isoformat() != end_date or not 0 <= (end-start).days < 90:
            raise ValueError('Invalid range')
    except ValueError:
        raise HTTPException(422, 'Use exact YYYY-MM-DD dates, ordered and at most 90 calendar days inclusive.', headers={'Cache-Control': 'no-store'}) from None
    if not request.app.state.real_history_enabled:
        raise HTTPException(503, 'Provider history is disabled.', headers={'Cache-Control': 'no-store'})
    try:
        selection = request.app.state.stock_search.resolve(selection_ref, symbol)
        return await request.app.state.historical_data.get_discovered_history(selection, start, end)
    except QuoteError as error:
        content = {'detail': error.detail}
        if isinstance(error, HistoryError) and error.available_range is not None:
            content['available_range'] = error.available_range.model_dump(mode='json')
        return JSONResponse(status_code=error.status, content=content, headers={'Cache-Control': 'no-store'})


@app.get('/api/stocks/discovered/history/metrics', response_model=DiscoveredHistoryMetrics)
async def discovered_metrics(request: Request, response: Response,
                             selection_ref: str = '', symbol: str = '', start_date: str = '', end_date: str = ''):
    history = await _discovered_history(request, response, selection_ref, symbol, start_date, end_date)
    if isinstance(history, JSONResponse):
        return history
    return calculate_discovered_history_metrics(history)


@app.get('/api/stocks/{symbol}/quote', response_model=Quote)
async def get_stock_quote(symbol: str, request: Request) -> Quote:
    try:
        return await request.app.state.market_data.get_quote(symbol)
    except QuoteError as error:
        raise HTTPException(status_code=error.status, detail=error.detail) from None


@app.get('/api/stocks/{symbol}/history', response_model=HistoricalResult)
def get_stock_history(
    symbol: str, request: Request,
    start_date: Annotated[str, Query(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', max_length=10)],
    end_date: Annotated[str, Query(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', max_length=10)],
) -> HistoricalResult:
    """Fictional daily history, independent of quote-provider and research configuration."""
    if set(request.query_params) != {'start_date', 'end_date'} or any(
        len(request.query_params.getlist(name)) != 1 for name in ('start_date', 'end_date')
    ):
        raise HTTPException(status_code=422, detail='Supply only start_date and end_date, once each.')
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except ValueError:
        raise HTTPException(status_code=422, detail='Dates must be valid YYYY-MM-DD dates.') from None
    try:
        validated = HistoricalInput(symbol=symbol, start_date=start, end_date=end)
    except ValidationError:
        raise HTTPException(
            status_code=422,
            detail='Use AAPL, MSFT, or NVDA and an ordered date range of at most two calendar years.',
        ) from None
    return get_history(validated)


async def _provider_history(symbol: str, request: Request, start_date: str, end_date: str):
    """Shared validated retrieval and safe service errors for both provider routes."""
    if set(request.query_params) != {'start_date', 'end_date'} or any(
        len(request.query_params.getlist(name)) != 1 for name in ('start_date', 'end_date')
    ):
        raise HTTPException(status_code=422, detail='Supply only start_date and end_date, once each.')
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except ValueError:
        raise HTTPException(status_code=422, detail='Dates must be valid YYYY-MM-DD dates.') from None
    try:
        validated = HistoryRequest(symbol=symbol, start_date=start, end_date=end)
    except ValidationError:
        raise HTTPException(status_code=422, detail=(
            'Use AAPL, MSFT, or NVDA and an ordered inclusive range of at most 90 calendar days.'
        )) from None
    if not request.app.state.real_history_enabled:
        raise HTTPException(status_code=503, detail='Provider history is disabled.')
    try:
        return await request.app.state.historical_data.get_history(validated)
    except HistoryError as error:
        content = {'detail': error.detail}
        if error.available_range is not None:
            content['available_range'] = error.available_range.model_dump(mode='json')
        return JSONResponse(status_code=error.status, content=content)


@app.get('/api/stocks/{symbol}/history/provider', response_model=RealHistoryResult, responses={
    422: {'description': 'Invalid input or range unavailable; available_range supplied when known'},
    429: {'description': 'Local attempt budget or provider quota exhausted'},
    502: {'description': 'Provider HTTP, connection, malformed data or oversized response error'},
    503: {'description': 'Provider history disabled or configuration unavailable'},
    504: {'description': 'Provider request timed out'},
})
async def get_provider_history(
    symbol: str, request: Request,
    start_date: Annotated[str, Query(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', max_length=10)],
    end_date: Annotated[str, Query(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', max_length=10)],
):
    """Opt-in raw daily history for private local use; this flag is not authentication."""
    return await _provider_history(symbol, request, start_date, end_date)


@app.get('/api/stocks/{symbol}/history/provider/metrics', response_model=RealHistoryMetrics, responses={
    422: {'description': 'Invalid input or range unavailable; available_range supplied when known'},
    429: {'description': 'Local attempt budget or provider quota exhausted'},
    502: {'description': 'Provider HTTP, connection, malformed data or oversized response error'},
    503: {'description': 'Provider history disabled or configuration unavailable'},
    504: {'description': 'Provider request timed out'},
})
async def get_provider_history_metrics(
    symbol: str, request: Request,
    start_date: Annotated[str, Query(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', max_length=10)],
    end_date: Annotated[str, Query(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', max_length=10)],
):
    """Raw descriptive statistics only; corporate actions and completeness are unchecked."""
    history = await _provider_history(symbol, request, start_date, end_date)
    if isinstance(history, JSONResponse):
        return history
    # Outside input/service error handling: calculator defects are server errors.
    return calculate_real_history_metrics(history)


@app.post('/api/research', response_model=ResearchResult, responses={
    429: {'model': ResearchResult, 'description': 'Research request already active'},
    503: {'model': ResearchResult, 'description': 'Research unavailable'},
})
async def research(body: ResearchInput, request: Request):
    status, result = await request.app.state.research.run(request.app.state.market_data, body)
    return JSONResponse(status_code=status, content=result.model_dump(mode='json'))


@app.post('/api/research/agent', response_model=AgentResult, responses={
    429: {'model': AgentResult, 'description': 'Research request already active'},
    503: {'model': AgentResult, 'description': 'Research unavailable'},
})
async def research_agent(body: AgentInput, request: Request):
    agent = request.app.state.research_agent
    result = AgentResult(question=body.question, explanation=research_outcome('research_unavailable'))
    if agent.model is None:
        return JSONResponse(status_code=503, content=result.model_dump(mode='json'))
    # Share admission with /api/research; never queue or acquire its lock twice.
    active = request.app.state.research.active
    if not active.acquire(blocking=False):
        result.explanation = research_outcome('research_busy')
        return JSONResponse(status_code=429, content=result.model_dump(mode='json'))
    try:
        return await agent.run(request.app.state.market_data, body)
    finally:
        active.release()


@app.exception_handler(RequestValidationError)
async def safe_real_research_validation(request: Request, error: RequestValidationError):
    if request.url.path in ('/api/research/real', '/api/research/real/discovered'):
        # Do not echo pasted datasets or other rejected body fields.
        return JSONResponse(status_code=422, content={'detail': MESSAGES['invalid_instruction']},
                            headers={'Cache-Control': 'no-store'})
    return await request_validation_exception_handler(request, error)


@app.post('/api/research/real', response_model=RealResearchResult, responses={
    429: {'model': RealResearchResult, 'description': 'Shared research slot occupied'},
    503: {'model': RealResearchResult, 'description': 'Disabled or configuration unavailable'},
    500: {'description': 'Unexpected execution failure'},
})
async def real_research(body: RealResearchInput, request: Request):
    workflow = request.app.state.real_research
    headers = {'Cache-Control': 'no-store'}

    def unavailable(code, status):
        result = RealResearchResult(code=code, message=MESSAGES[code])
        return JSONResponse(status_code=status, content=result.model_dump(mode='json'), headers=headers)

    if not workflow.enabled:
        return unavailable('disabled', 503)
    history, model = workflow.service, workflow.model
    if (not request.app.state.real_history_enabled or history is None or model is None
            or history.mode != 'alpha_vantage' or history.closed or not history.api_key.strip()
            or history.client.is_closed or model.http_client.is_closed):
        return unavailable('unconfigured', 503)
    active = request.app.state.research.active
    if not active.acquire(blocking=False):
        result = RealResearchResult(code='research_busy', message='Another research request is active; try again later.')
        return JSONResponse(status_code=429, content=result.model_dump(mode='json'), headers=headers)
    try:
        result = await workflow.run(body)
        if result.code == 'research_failed':
            raise HTTPException(status_code=500, detail='Real research execution failed.', headers=headers)
        status = 503 if result.code in {'disabled', 'unconfigured'} else 200
        return JSONResponse(status_code=status, content=result.model_dump(mode='json'), headers=headers)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 -- keep unexpected implementation details out of HTTP responses.
        raise HTTPException(status_code=500, detail='Real research execution failed.', headers=headers) from None
    finally:
        active.release()


@app.post('/api/research/real/discovered', response_model=DiscoveredResearchResult)
async def discovered_research(body: DiscoveredResearchInput, request: Request):
    headers = {'Cache-Control': 'no-store'}
    workflow = request.app.state.real_research
    history, model = workflow.service, workflow.model
    if (not workflow.enabled or not request.app.state.real_history_enabled
            or history is None or model is None or history.mode != 'alpha_vantage'
            or history.closed or not history.api_key.strip() or history.client.is_closed
            or model.http_client.is_closed):
        raise HTTPException(503, 'Discovered research is disabled or unavailable.', headers=headers)
    try:
        selection = request.app.state.stock_search.resolve(body.selection_ref, body.symbol).model_copy(deep=True)
    except QuoteError as error:
        raise HTTPException(error.status, error.detail, headers=headers) from None
    active = request.app.state.research.active
    if not active.acquire(blocking=False):
        raise HTTPException(429, 'Another research request is active; try again later.', headers=headers)
    try:
        result = await DiscoveredResearch(model, history).run(body, selection)
        if result.code == 'research_failed':
            raise HTTPException(500, 'Discovered research execution failed.', headers=headers)
        return JSONResponse(content=result.model_dump(mode='json'), headers=headers)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 -- never expose unexpected execution details.
        raise HTTPException(500, 'Discovered research execution failed.', headers=headers) from None
    finally:
        active.release()
