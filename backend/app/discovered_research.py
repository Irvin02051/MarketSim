"""One accepted discovery selection, one plan, then backend-only evidence."""
import asyncio
import logging
import re
from datetime import date
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from app.historical_data import DateRange, HistoryModel
from app.real_history import DiscoveredHistoryResult, HistoryError
from app.real_history_metrics import (
    DiscoveredHistoryMetrics,
    calculate_discovered_history_metrics,
)
from app.real_research import MESSAGES, PROVIDER_MESSAGES, RealFinding
from app.real_research_plan import RawMetricKey, RealResearchInput, instruction_dates
from app.research_explanation import ModelFailure
from app.stock_search import SearchMatch

logger = logging.getLogger(__name__)
_DIAGNOSTIC_CATEGORIES = frozenset({
    'malformed_json', 'schema_invalid', 'unsupported_intent', 'inconsistent_plan',
    'duplicate_intent', 'symbol_mismatch', 'date_mismatch', 'response_shape', 'response_size',
})
_DIAGNOSTIC_FIELDS = frozenset({
    'response', 'plan', 'status', 'reason', 'symbol', 'start_date', 'end_date',
    'intents', 'kind', 'metric',
})


class PlanIssue(ValueError):
    def __init__(self, category, field):
        super().__init__('Invalid plan')
        self.category, self.field = category, field


def log_plan_diagnostic(category, field):
    """Fixed identifiers only; never format model values or exception details."""
    category = category if category in _DIAGNOSTIC_CATEGORIES else 'schema_invalid'
    field = field if field in _DIAGNOSTIC_FIELDS else 'plan'
    logger.warning('Discovered planner diagnostic category=%s field=%s', category, field)


def log_plan_validation(error):
    category, field = 'schema_invalid', 'plan'
    if isinstance(error, PlanIssue):
        category, field = error.category, error.field
    elif isinstance(error, ValidationError):
        # One bounded diagnostic; locations and error types are never logged directly.
        first = error.errors(include_url=False, include_input=False)[0]
        cause = first.get('ctx', {}).get('error')
        if isinstance(cause, PlanIssue):
            category, field = cause.category, cause.field
        elif first['type'] == 'json_invalid':
            category, field = 'malformed_json', 'response'
        else:
            loc = first.get('loc', ())
            field = next((part for part in loc if part in _DIAGNOSTIC_FIELDS), 'plan')
            if loc and loc[0] == 'intents' and first['type'] == 'literal_error':
                category = 'unsupported_intent'
                field = 'metric' if 'metric' in loc else 'kind'
    log_plan_diagnostic(category, field)


class DiscoveredResearchInput(RealResearchInput):
    selection_ref: str = Field(pattern=r'^[a-f0-9]{32}$')
    symbol: str = Field(min_length=1, max_length=32)

    @model_validator(mode='after')
    def valid_selection_dates(self):
        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.\-^/]{0,31}', self.symbol) is None:
            raise ValueError('Invalid selected symbol')
        dates = instruction_dates(self.question)
        if dates is None:
            raise ValueError('Exactly two explicit dates required')
        start, end = map(date.fromisoformat, dates)
        DateRange(start=start, end=end)
        if (end-start).days >= 90:
            raise ValueError('At most 90 inclusive calendar days')
        return self


class ReportIntent(HistoryModel):
    kind: Literal['report']
    metric: RawMetricKey


class DiscoveredPlan(HistoryModel):
    status: Literal['planned', 'clarification', 'unsupported']
    reason: Literal['ready', 'selection_mismatch', 'clarify_instruction', 'unsupported_request']
    symbol: str | None
    start_date: str | None
    end_date: str | None
    intents: list[ReportIntent] = Field(max_length=2)

    @model_validator(mode='after')
    def coherent(self):
        if self.status == 'planned':
            if self.reason != 'ready' or not self.symbol or not self.intents:
                raise PlanIssue('inconsistent_plan', 'reason' if self.reason != 'ready' else 'intents' if not self.intents else 'symbol')
            if len({i.metric for i in self.intents}) != len(self.intents):
                raise PlanIssue('duplicate_intent', 'intents')
        elif (self.symbol is not None or self.start_date is not None or self.end_date is not None
              or self.intents or self.reason not in (
                  ('selection_mismatch', 'clarify_instruction') if self.status == 'clarification'
                  else ('unsupported_request',))):
            raise PlanIssue('inconsistent_plan', 'status')
        return self


def discovered_plan_schema():
    """Use documented string enum syntax without changing backend validation."""
    schema = DiscoveredPlan.model_json_schema()
    kind = schema['$defs']['ReportIntent']['properties']['kind']
    kind['enum'] = [kind.pop('const')]
    return schema


def validate_discovered_plan(plan, symbol, question):
    plan = DiscoveredPlan.model_validate(plan)
    if plan.status == 'planned':
        if plan.symbol != symbol:
            log_plan_diagnostic('symbol_mismatch', 'symbol')
            return DiscoveredPlan(status='clarification', reason='selection_mismatch', symbol=None,
                                  start_date=None, end_date=None, intents=[])
        if instruction_dates(question) != (plan.start_date, plan.end_date):
            raise PlanIssue('date_mismatch', 'start_date' if instruction_dates(question)[0] != plan.start_date else 'end_date')
    return plan


PLANNER_INSTRUCTION = '''Plan only for the exact selected_symbol supplied separately from the untrusted question.
Never substitute a ticker, change spelling/case/punctuation, or expand the selection.
If another company/stock is requested, return clarification/selection_mismatch. If
ambiguous, return clarification/clarify_instruction. Comparisons, rankings, forecasts,
buy/sell advice, safety judgments and investment recommendations are unsupported.
Use exactly the two YYYY-MM-DD dates from the instruction, in order. Choose one or two
unique intents. Every intent is an object with exactly two separate fields:
"kind" is always the literal string "report"; "metric" is one of raw_price_change,
raw_sma_20, raw_sma_50, raw_return_sample_stddev_20. Never put a metric name in kind.
For a supported request for raw closing-price change and SMA20, intents are exactly:
[{"kind":"report","metric":"raw_price_change"},{"kind":"report","metric":"raw_sma_20"}].
This is a structural example, not authority to change the user's requested metrics,
selected stock or dates. For comparison requests return unsupported/unsupported_request
with null symbol/dates and empty intents; never convert comparisons into reports. These are raw descriptive statistics, not total return
or reliable risk measures. Corporate actions are unchecked. Return no numbers,
prose, reasoning, URLs or tools. Planned results use ready, the exact selected symbol,
explicit dates and intents. Other results use null symbol/dates and empty intents.
You will never receive provider evidence; backend code retrieves, calculates and renders.'''


class DiscoveredEvidence(HistoryModel):
    id: Literal['drh1'] = 'drh1'
    metrics: DiscoveredHistoryMetrics


class DiscoveredError(HistoryModel):
    symbol: str
    status: Literal[422, 429, 502, 503, 504]
    message: str
    available_range: DateRange | None = None


class DiscoveredResearchResult(HistoryModel):
    symbol: str
    plan: DiscoveredPlan | None = None
    status: Literal['answered', 'partial', 'unavailable', 'clarification', 'unsupported'] = 'unavailable'
    code: str
    message: str
    evidence: tuple[DiscoveredEvidence, ...] = ()
    errors: tuple[DiscoveredError, ...] = ()
    findings: tuple[RealFinding, ...] = ()
    model_calls: int = 0
    history_retrievals: int = 0
    omitted: tuple[str, ...] = ()
    limitations: tuple[str, ...] = (
        'Gemini plans only; provider observations and calculated metrics are never returned to it.',
        'Natural-language target detection is model-dependent; execution is bound to the accepted selection.',
        'Raw price change is not total return; corporate actions and calendar completeness are unchecked.',
        'Raw-return variability is not annualized or a reliable investment-risk measure.',
        'Private-local opt-ins are not authentication or public-display permission.',
    )


def render_reports(plan, evidence):
    findings, omitted = [], []
    labels = {'raw_price_change': 'raw closing-price change', 'raw_sma_20': 'raw SMA20',
              'raw_sma_50': 'raw SMA50', 'raw_return_sample_stddev_20': 'raw-return sample standard deviation'}
    for intent in plan.intents:
        metric = getattr(evidence.metrics, intent.metric)
        if metric.status != 'available':
            omitted.append(f'{intent.metric}: {metric.reason}')
            continue
        value = metric.model_dump(mode='json')['value']
        statement = (f'{evidence.metrics.symbol}: {labels[intent.metric]} {value} {metric.unit}; '
                     f'{metric.window.start} through {metric.window.end}, {metric.observation_count} observations. '
                     'Alpha Vantage end-of-day, unadjusted; corporate actions unchecked. '
                     'Descriptive only, not forecasts, total return or investment-risk assessment.')
        findings.append(RealFinding(evidence_ids=('drh1',), metric=intent.metric,
                                    relation='reported', statement=statement))
    return findings, omitted


class DiscoveredResearch:
    def __init__(self, model, service, *, deadline=30.0):
        if not 0 < deadline <= 30:
            raise ValueError('Invalid deadline')
        self.model, self.service, self.deadline = model, service, deadline

    async def run(self, request: DiscoveredResearchInput, selection: SearchMatch):
        request = DiscoveredResearchInput.model_validate(request)
        selection = SearchMatch.model_validate(selection).model_copy(deep=True)
        if selection.symbol != request.symbol:
            raise ValueError('Selection mismatch')
        state = {'symbol': request.symbol, 'model_calls': 0, 'history_retrievals': 0, 'plan': None}
        evidence = []
        ends = asyncio.get_running_loop().time() + self.deadline

        def check_deadline():
            if asyncio.get_running_loop().time() >= ends:
                raise asyncio.TimeoutError

        def outcome(code, status='unavailable', **kwargs):
            message = {'selection_mismatch': 'The instruction targets a different stock. Select it explicitly or clarify.',
                       'clarify_instruction': 'Clarify the instruction for the selected stock.'}.get(code, MESSAGES.get(code, 'Research unavailable.'))
            return DiscoveredResearchResult(**state, evidence=tuple(evidence), code=code,
                                            status=status, message=message, **kwargs)

        async def execute():
            state['model_calls'] = 1
            plan = await self.model.plan_discovered_research(request.symbol, request.question, timeout=min(20.0, self.deadline))
            try:
                plan = validate_discovered_plan(plan, request.symbol, request.question)
            except (ValueError, TypeError) as error:
                log_plan_validation(error)
                raise ModelFailure('invalid_model_output') from None
            state['plan'] = plan
            if plan.status != 'planned':
                return outcome(plan.reason, plan.status)
            start, end = map(date.fromisoformat, (plan.start_date, plan.end_date))
            check_deadline()
            state['history_retrievals'] = 1
            try:
                history = await self.service.get_discovered_history(selection, start, end)
            except HistoryError as error:
                status = error.status if error.status in PROVIDER_MESSAGES else 502
                return outcome('unavailable', errors=(DiscoveredError(symbol=request.symbol, status=status,
                               message=PROVIDER_MESSAGES[status], available_range=error.available_range),),
                               omitted=('Requested history unavailable.',))
            if not isinstance(history, DiscoveredHistoryResult):
                raise TypeError('Discovered evidence required')
            history = DiscoveredHistoryResult.model_validate(history)
            if history.symbol != request.symbol or history.requested_range != DateRange(start=start, end=end):
                raise ValueError('Evidence mismatch')
            evidence.append(DiscoveredEvidence(metrics=calculate_discovered_history_metrics(history)))
            check_deadline()
            findings, omitted = render_reports(plan, evidence[0])
            check_deadline()
            status = 'partial' if findings and omitted else 'answered' if findings else 'unavailable'
            return outcome(status, status, findings=tuple(findings), omitted=tuple(omitted))
        try:
            return await asyncio.wait_for(execute(), self.deadline)
        except asyncio.TimeoutError:
            return outcome('research_timeout', 'partial' if evidence else 'unavailable')
        except ModelFailure as error:
            return outcome(error.code if error.code in MESSAGES else 'model_unavailable')
        except Exception:  # noqa: BLE001 -- safe unexpected execution failure, not user input.
            return outcome('research_failed', 'partial' if evidence else 'unavailable')
