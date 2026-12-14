"""Synthetic fixtures and captured offline HTTP transports only."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import ValidationError
from test_real_history import payload
from test_real_research_plan import response_payload

from app.discovered_research import (
    DiscoveredPlan,
    DiscoveredResearch,
    DiscoveredResearchInput,
    discovered_plan_schema,
)
from app.gemini_client import GeminiClient
from app.market_data import ProviderBudget
from app.real_history import HistoricalService
from app.stock_search import SearchMatch

QUESTION = 'Report raw price change from 2026-10-23 to 2026-10-28.'
BODY = {'selection_ref': 'a'*32, 'symbol': 'New/A', 'question': QUESTION}


def selected():
    return SearchMatch(symbol='New/A', name='Synthetic', instrument_type='Equity', region='United States',
                       currency='USD', match_score='1', market_open='09:30', market_close='16:00', provider_timezone='UTC-05')


def plan(**changes):
    return dict(status='planned', reason='ready', symbol='New/A', start_date='2026-10-23', end_date='2026-10-28',
                intents=[{'kind': 'report', 'metric': 'raw_price_change'}, {'kind': 'report', 'metric': 'raw_sma_50'}], **changes)


class DiscoveredTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls, self.providers = [], []
        self.output = plan()
        self.provider_status = 200
        def model(req):
            self.calls.append(json.loads(req.content))
            return httpx.Response(200, json=response_payload(self.output))
        def provider(req):
            self.providers.append(req)
            return httpx.Response(self.provider_status, json=payload(req.url.params['symbol']))
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(model))
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
        self.model = GeminiClient('SENTINEL_MODEL_KEY', http_client=self.http)
        self.service = HistoricalService(self.client, budget=ProviderBudget(), mode='alpha_vantage', api_key='SENTINEL_PROVIDER_KEY')
        self.workflow = DiscoveredResearch(self.model, self.service)
        self.request = DiscoveredResearchInput(**BODY)

    async def asyncTearDown(self):
        await self.service.close()
        await self.client.aclose()
        await self.model.close()

    async def test_captured_model_request_is_instruction_only_and_cache_reused(self):
        result = await self.workflow.run(self.request, selected())
        self.assertEqual(result.status, 'partial')
        self.assertEqual(result.evidence[0].metrics.symbol, 'New/A')
        self.assertEqual(result.evidence[0].metrics.raw_price_change.model_dump(mode='json')['value'], '1.000000')
        self.assertEqual(result.findings[0].evidence_ids, ('drh1',))
        self.assertEqual((result.model_calls, result.history_retrievals), (1,1))
        again = await self.workflow.run(self.request, selected())
        self.assertTrue(again.evidence[0].metrics.cache_hit)
        self.assertEqual(again.evidence[0].metrics.fetched_at, result.evidence[0].metrics.fetched_at)
        self.assertEqual(len(self.providers), 1)
        for body in self.calls:
            self.assertEqual(json.loads(body['contents'][0]['parts'][0]['text']), {'selected_symbol':'New/A', 'question':QUESTION})
            for forbidden in ['SENTINEL', 'selection_ref', '1.000000', 'Time Series', 'Synthetic']:
                self.assertNotIn(forbidden, json.dumps(body))
            self.assertFalse(body.get('tools'))
            self.assertEqual(body['generationConfig']['maxOutputTokens'],1024)

    async def test_mismatch_dates_comparisons_and_unsupported_never_fetch(self):
        for changes, code in [({'symbol':'IBM'}, 'selection_mismatch'), ({'start_date':'2026-10-24'}, 'invalid_model_output'),
                              ({'intents':[{'kind':'compare','metric':'raw_price_change'}]}, 'invalid_model_output')]:
            self.output = plan() | changes
            result = await self.workflow.run(self.request, selected())
            self.assertEqual(result.code, code)
        self.output = {'status':'unsupported','reason':'unsupported_request','symbol':None,'start_date':None,'end_date':None,'intents':[]}
        self.assertEqual((await self.workflow.run(self.request, selected())).status,'unsupported')
        self.assertEqual(self.providers, [])

    async def test_request_boundary(self):
        for changes in [{'symbol':' New/A'}, {'question':'missing dates'}, {'question':'2026-10-30 to 2026-10-01'},
                        {'question':'2026-01-01 to 2026-10-30'}, {'question':'2026-02-30 to 2026-03-01'},
                        {'selection_ref':'forged'}, {'user_id':'SENTINEL'}, {'question':'{"price": 99}'}]:
            with self.assertRaises(ValidationError):
                DiscoveredResearchInput(**(BODY | changes))
        self.assertEqual(self.calls+self.providers, [])

    async def test_provider_error_is_safe_and_never_returns_to_model(self):
        self.provider_status = 429
        result = await self.workflow.run(self.request, selected())
        self.assertEqual(result.errors[0].status,429)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(result.findings,())
        self.assertNotIn('SENTINEL',result.model_dump_json())

    async def test_empty_short_timeout_and_cancel(self):
        short = DiscoveredResearchInput(**(BODY | {'question':'Report SMA50 from 2026-10-24 to 2026-10-25.'}))
        self.output = plan() | {'start_date':'2026-10-24','end_date':'2026-10-25'}
        result = await self.workflow.run(short,selected())
        self.assertEqual(result.status,'unavailable')
        self.assertEqual(result.evidence[0].metrics.observation_count,0)
        self.output = plan()
        async def slow(*args, **kwargs):
            await asyncio.sleep(10)
        with patch.object(self.model,'plan_discovered_research',side_effect=slow):
            timed = await DiscoveredResearch(self.model,self.service,deadline=.01).run(self.request,selected())
            self.assertEqual(timed.code,'research_timeout')
            work=asyncio.create_task(self.workflow.run(self.request,selected()))
            await asyncio.sleep(0)
            work.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await work

    async def test_accepted_copy_survives_source_mutation_and_bad_evidence_fails(self):
        selection = selected()
        async def planning(*args, **kwargs):
            object.__setattr__(selection,'symbol','OTHER')
            return DiscoveredPlan(**plan())
        with patch.object(self.model,'plan_discovered_research',side_effect=planning):
            result = await self.workflow.run(self.request,selection)
        self.assertEqual(result.evidence[0].metrics.symbol,'New/A')
        with patch.object(self.service,'get_discovered_history',new=AsyncMock(return_value=object())):
            result=await self.workflow.run(self.request,selected())
            self.assertEqual(result.code,'research_failed')

    async def test_model_failure_modes_are_safe_and_do_not_retrieve(self):
        from app.research_explanation import ModelFailure
        for code in ['model_refusal','model_truncated','model_quota','model_unavailable','invalid_model_output']:
            with patch.object(self.model,'plan_discovered_research',new=AsyncMock(side_effect=ModelFailure(code))):
                result=await self.workflow.run(self.request,selected())
                self.assertEqual(result.code,code)
        self.assertEqual(self.providers,[])

    async def test_provider_timeout_and_all_unavailable_metrics(self):
        from app.real_history import HistoryError
        for status in [422,502,503,504]:
            with patch.object(self.service,'get_discovered_history',new=AsyncMock(side_effect=HistoryError(status,'SECRET'))):
                result=await self.workflow.run(self.request,selected())
                self.assertEqual(result.errors[0].status,status)
                self.assertNotIn('SECRET',result.model_dump_json())
        self.output=plan() | {'intents':[{'kind':'report','metric':'raw_sma_50'}]}
        result=await self.workflow.run(self.request,selected())
        self.assertEqual(result.status,'unavailable')
        self.assertEqual(len(result.evidence),1)
        self.assertIsNone(result.evidence[0].metrics.raw_sma_50.value)

    async def test_plan_diagnostics_are_fixed_and_secret_free(self):
        sentinel = 'SECRET https://private.invalid/?key=SECRET'
        cases = [
            (plan() | {'intents': [{'kind': 'compare', 'metric': 'raw_price_change'}]}, 'unsupported_intent', 'kind'),
            (plan() | {'intents': [{'kind': 'report', 'metric': sentinel}]}, 'unsupported_intent', 'metric'),
            (plan() | {'reason': 'clarify_instruction'}, 'inconsistent_plan', 'reason'),
            (plan() | {'start_date': sentinel}, 'date_mismatch', 'start_date'),
            (plan() | {'end_date': sentinel}, 'date_mismatch', 'end_date'),
            (plan() | {'intents': [plan()['intents'][0]] * 2}, 'duplicate_intent', 'intents'),
            (plan() | {sentinel: sentinel}, 'schema_invalid', 'plan'),
            (plan() | {'status': sentinel}, 'schema_invalid', 'status'),
            (plan() | {'symbol': sentinel}, 'symbol_mismatch', 'symbol'),
        ]
        for output, category, field in cases:
            with self.subTest(category=category, field=field):
                self.output = output
                with self.assertLogs('app.discovered_research', level='WARNING') as captured:
                    result = await self.workflow.run(self.request, selected())
                self.assertEqual(captured.output, [
                    f'WARNING:app.discovered_research:Discovered planner diagnostic category={category} field={field}'
                ])
                self.assertNotIn('SECRET', result.model_dump_json())
                self.assertEqual(result.history_retrievals, 0)
                self.assertEqual(result.model_calls, 1)
        self.assertEqual(self.providers, [])

    async def test_json_and_extraction_diagnostics(self):
        from google.genai import types

        for text, category in [('SECRET {not json', 'malformed_json'), ('x'*16001, 'response_size')]:
            response = types.GenerateContentResponse(candidates=[types.Candidate(
                finish_reason='STOP', content=types.Content(role='model', parts=[types.Part(text=text)]))])
            with patch.object(self.model.client.aio.models, 'generate_content', new=AsyncMock(return_value=response)), \
                    self.assertLogs('app.discovered_research', level='WARNING') as captured:
                result = await self.workflow.run(self.request, selected())
            self.assertEqual(result.code, 'invalid_model_output')
            self.assertEqual(captured.output, [
                f'WARNING:app.discovered_research:Discovered planner diagnostic category={category} field=response'
            ])
        response = types.GenerateContentResponse(candidates=[])
        with patch.object(self.model.client.aio.models, 'generate_content', new=AsyncMock(return_value=response)), \
                self.assertLogs('app.discovered_research', level='WARNING') as captured:
            result = await self.workflow.run(self.request, selected())
        self.assertIn('category=response_shape field=response', captured.output[0])
        self.assertEqual(result.history_retrievals, 0)
        self.assertEqual(self.providers, [])

    async def test_manual_instruction_contract_offline(self):
        # Synthetic valid plan, not a reconstruction of the unobserved live output.
        question = 'Report raw closing-price change and SMA20 for IBM from 2026-11-02 to 2026-11-30.'
        self.output = plan() | {'symbol': 'IBM', 'start_date': '2026-11-02', 'end_date': '2026-11-30',
                               'intents': [{'kind': 'report', 'metric': 'raw_price_change'},
                                           {'kind': 'report', 'metric': 'raw_sma_20'}]}
        accepted = await self.model.plan_discovered_research('IBM', question)
        self.assertEqual(accepted.symbol, 'IBM')
        self.assertEqual(accepted.start_date, '2026-11-02')
        schema = self.calls[0]['generationConfig']['responseJsonSchema']
        self.assertEqual(schema, discovered_plan_schema())
        intent_schema = schema['$defs']['ReportIntent']
        self.assertEqual(set(intent_schema['required']), {'kind', 'metric'})
        self.assertEqual(intent_schema['properties']['kind']['enum'], ['report'])
        self.assertNotIn('const', intent_schema['properties']['kind'])
        self.assertEqual(intent_schema['properties']['kind']['type'], 'string')
        self.assertEqual(accepted.intents[0].kind, 'report')
        self.assertEqual(accepted.intents[1].metric, 'raw_sma_20')
        self.assertEqual(schema['properties']['intents']['items']['$ref'], '#/$defs/ReportIntent')
        prompt = self.calls[0]['systemInstruction']['parts'][0]['text']
        self.assertIn('"kind" is always the literal string "report"', prompt)
        self.assertIn('never convert comparisons into reports', prompt)
        self.assertEqual(DiscoveredPlan.model_json_schema()['$defs']['ReportIntent']['properties']['kind']['const'], 'report')
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.providers, [])

    async def test_sdk_boundary_failures_have_safe_fixed_diagnostics(self):
        from google.genai import errors

        secret = 'SENTINEL https://secret.invalid/?key=SENTINEL prompt reference provider-data'
        validation = None
        try:
            DiscoveredPlan.model_validate({'status': secret})
        except ValidationError as error:
            validation = error
        cases = [
            (httpx.ReadTimeout(secret), 'timeout', 'research_timeout'),
            (asyncio.TimeoutError(secret), 'timeout', 'research_timeout'),
            (httpx.ConnectError(secret), 'transport_failure', 'model_unavailable'),
            (json.JSONDecodeError(secret, secret, 0), 'response_json_decode', 'model_unavailable'),
            (validation, 'sdk_validation', 'model_unavailable'),
            (RuntimeError(secret), 'unknown_failure', 'model_unavailable'),
        ]
        for status, category in [(400, 'request_rejected'), (401, 'authentication_rejected'),
                                 (403, 'permission_denied'), (404, 'model_or_resource_not_found'),
                                 (429, 'quota_or_throttling'), (500, 'provider_server_error'),
                                 (503, 'service_unavailable'), (504, 'timeout')]:
            cases.append((errors.APIError(status, {'error': {'message': secret, 'status': secret}}),
                          f'{category} status={status}', 'model_quota' if status == 429 else 'model_unavailable'))
        for error, diagnostic, code in cases:
            with self.subTest(diagnostic=diagnostic), \
                    patch.object(self.model.client.aio.models, 'generate_content', new=AsyncMock(side_effect=error)) as generate, \
                    self.assertLogs('app.gemini_client', level='WARNING') as captured:
                result = await self.workflow.run(self.request, selected())
            self.assertEqual(captured.output, [
                f'WARNING:app.gemini_client:Discovered planner call failure category={diagnostic}'
            ])
            self.assertEqual(result.code, code)
            self.assertEqual((result.model_calls, result.history_retrievals), (1, 0))
            self.assertNotIn('SENTINEL', result.model_dump_json())
            generate.assert_awaited_once()
        self.assertEqual(self.providers, [])

    async def test_sdk_boundary_rejects_untrusted_status_metadata(self):
        from google.genai import errors

        from app.gemini_client import log_discovered_planner_failure

        for status in ['401 SENTINEL', True, 999, None]:
            error = errors.APIError(500, {'message': 'SENTINEL'})
            error.code = status
            with self.assertLogs('app.gemini_client', level='WARNING') as captured:
                log_discovered_planner_failure(error)
            self.assertEqual(captured.output, [
                'WARNING:app.gemini_client:Discovered planner call failure category=sdk_provider_error'
            ])
        request = httpx.Request('POST', 'https://secret.invalid/?key=SENTINEL')
        error = httpx.HTTPStatusError('SENTINEL', request=request, response=httpx.Response(502, request=request))
        with self.assertLogs('app.gemini_client', level='WARNING') as captured:
            log_discovered_planner_failure(error)
        self.assertEqual(captured.output, [
            'WARNING:app.gemini_client:Discovered planner call failure category=provider_server_error status=502'
        ])


    async def test_invalid_kinds_through_sdk_transport_never_fetch_or_retry(self):
        # Synthetic adversarial outputs, not a reconstruction of the live failure.
        bad_intents = [{'metric': 'raw_sma_20'}] + [
            {'kind': value, 'metric': 'raw_price_change'}
            for value in ['compare', 'raw_price_change', 'SENTINEL', '', None, 1, True, [], {}]
        ]
        for intent in bad_intents:
            with self.subTest(kind_type=type(intent.get('kind')).__name__):
                self.output = plan() | {'intents': [intent]}
                before = len(self.calls)
                with self.assertLogs('app.discovered_research', level='WARNING') as captured:
                    result = await self.workflow.run(self.request, selected())
                self.assertEqual(result.code, 'invalid_model_output')
                self.assertEqual((result.model_calls, result.history_retrievals), (1, 0))
                self.assertEqual(len(self.calls), before + 1)
                self.assertEqual(self.providers, [])
                self.assertNotIn('SENTINEL', str(captured.output) + result.model_dump_json())
                self.assertEqual(json.loads(self.calls[-1]['contents'][0]['parts'][0]['text']),
                                 {'selected_symbol': 'New/A', 'question': QUESTION})

    async def test_sdk_retry_configuration_remains_one_attempt(self):
        generate = self.model.client.aio.models.generate_content
        with patch.object(self.model.client.aio.models, 'generate_content', wraps=generate) as spy:
            await self.model.plan_discovered_research('New/A', QUESTION)
        config = spy.call_args.kwargs['config']
        self.assertEqual(config.http_options.retry_options.attempts, 1)
        self.assertEqual(config.http_options.timeout, 20000)
        self.assertTrue(config.automatic_function_calling.disable)
        self.assertFalse(config.automatic_continuation)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.providers, [])
