import { validateRealQuestion, metricLabels } from './realResearch.ts'
import type { MetricKey } from './realResearch.ts'
import { parseDiscoveredHistoryMetrics } from './historyMetrics.ts'
import type { DiscoveredHistoryMetrics } from './historyMetrics.ts'
import { validateProviderDates, utcDate } from './history.ts'
import { identityUrl } from './identity.ts'

export type SelectedRequest = { selection_ref: string; symbol: string; question: string }
export type SelectedPlan = { status: 'planned' | 'clarification' | 'unsupported'; reason: string;
  symbol: string | null; start_date: string | null; end_date: string | null; intents: { kind: 'report'; metric: MetricKey }[] }
export type SelectedResult = { symbol: string; plan: SelectedPlan | null; status: string; code: string; message: string;
  evidence: { id: 'drh1'; metrics: DiscoveredHistoryMetrics }[];
  errors: { symbol: string; status: number; message: string; available_range: { start: string; end: string } | null }[];
  findings: { evidence_ids: string[]; metric: MetricKey; relation: 'reported'; statement: string; statement_origin: 'backend' }[];
  omitted: string[]; limitations: string[]; model_calls: number; history_retrievals: number }
export class SelectedResearchError extends Error {}
const fail = (): never => { throw new SelectedResearchError('The selected-stock research response could not be verified.') }
function obj(v: unknown, fields: string): Record<string, unknown> {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return fail()
  const d = v as Record<string, unknown>
  if (Object.keys(d).sort().join(' ') !== fields.split(' ').sort().join(' ')) return fail()
  return d
}
function text(v: unknown): string { return typeof v === 'string' && v.trim() ? v : fail() }
function array(v: unknown, max: number): unknown[] { return Array.isArray(v) && v.length <= max ? v : fail() }
function strings(v: unknown): string[] { return array(v, 32).map(text) }
function metric(v: unknown): MetricKey { return typeof v === 'string' && Object.hasOwn(metricLabels, v) ? v as MetricKey : fail() }
export function selectedInput(reference: string, symbol: string, question: string): SelectedRequest {
  if (!/^[a-f0-9]{32}$/.test(reference) || !/^[A-Za-z0-9][A-Za-z0-9.\-^/]{0,31}$/.test(symbol) || symbol.trim() !== symbol) return fail()
  question = validateRealQuestion(question)
  const dates = question.match(/(?<![0-9])\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b(?![0-9])/g)
  if (dates?.length !== 2 || /\b(?:last|previous|next|this)\s+(?:week|month|year)|\byesterday\b/i.test(question)) throw new Error('Use exactly two explicit YYYY-MM-DD dates in start/end order.')
  validateProviderDates({ start: dates[0], end: dates[1] })
  return { selection_ref: reference, symbol, question }
}
export function parseSelectedResult(value: unknown, request: SelectedRequest): SelectedResult {
  const d = obj(value, 'symbol plan status code message evidence errors findings omitted limitations model_calls history_retrievals')
  if (d.symbol !== request.symbol || ![0, 1].includes(d.model_calls as number) || ![0, 1].includes(d.history_retrievals as number)) return fail()
  const code = text(d.code), status = text(d.status)
  if (!['answered', 'partial', 'unavailable', 'clarification', 'unsupported'].includes(status)
    || !['answered', 'partial', 'unavailable', 'selection_mismatch', 'clarify_instruction', 'unsupported_request',
      'model_refusal', 'model_truncated', 'model_quota', 'model_unavailable', 'invalid_model_output', 'research_timeout'].includes(code)) return fail()
  let plan: SelectedPlan | null = null
  if (d.plan !== null) {
    const p = obj(d.plan, 'status reason symbol start_date end_date intents')
    const intents = array(p.intents, 2).map(v => { const i = obj(v, 'kind metric'); if (i.kind !== 'report') return fail(); return { kind: 'report' as const, metric: metric(i.metric) } })
    if (new Set(intents.map(i => i.metric)).size !== intents.length || d.model_calls !== 1) return fail()
    if (p.status === 'planned') {
      const dates = request.question.match(/\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b/g)!
      if (p.reason !== 'ready' || p.symbol !== request.symbol || !intents.length || p.start_date !== dates[0] || p.end_date !== dates[1]) return fail()
    } else if (!['clarification', 'unsupported'].includes(text(p.status)) || p.symbol !== null || p.start_date !== null || p.end_date !== null || intents.length
      || !(p.status === 'clarification' ? ['selection_mismatch', 'clarify_instruction'] : ['unsupported_request']).includes(text(p.reason))) return fail()
    plan = { status: p.status as SelectedPlan['status'], reason: text(p.reason), symbol: p.symbol as string | null,
      start_date: p.start_date as string | null, end_date: p.end_date as string | null, intents }
  }
  const evidence = array(d.evidence, 1).map(v => {
    const e = obj(v, 'id metrics'), metrics = parseDiscoveredHistoryMetrics(e.metrics, request.symbol)
    if (e.id !== 'drh1' || plan?.status !== 'planned' || metrics.requested_range.start !== plan.start_date || metrics.requested_range.end !== plan.end_date) return fail()
    return { id: 'drh1' as const, metrics }
  })
  const errors = array(d.errors, 1).map(v => {
    const e = obj(v, 'symbol status message available_range')
    if (e.symbol !== request.symbol || ![422,429,502,503,504].includes(e.status as number)) return fail()
    const range = e.available_range === null ? null : obj(e.available_range, 'start end')
    const available_range = range ? { start: text(range.start), end: text(range.end) } : null
    if (available_range && utcDate(available_range.start) > utcDate(available_range.end)) return fail()
    return { symbol: request.symbol, status: e.status as number, message: text(e.message), available_range }
  })
  if (evidence.length + errors.length > 1 || (d.history_retrievals as number) < evidence.length + errors.length
    || (d.history_retrievals === 1 && (plan?.status !== 'planned' || d.model_calls !== 1))) return fail()
  const findings = array(d.findings, 2).map(v => {
    const f = obj(v, 'evidence_ids metric relation statement statement_origin'), m = metric(f.metric)
    const ids = strings(f.evidence_ids)
    if (ids.length !== 1 || ids[0] !== 'drh1' || f.relation !== 'reported' || f.statement_origin !== 'backend'
      || !plan?.intents.some(i => i.metric === m) || evidence[0]?.metrics[m].status !== 'available') return fail()
    return { evidence_ids: ids, metric: m, relation: 'reported' as const, statement: text(f.statement), statement_origin: 'backend' as const }
  })
  if (plan?.status !== 'planned' && (evidence.length || errors.length || findings.length || d.history_retrievals !== 0)) return fail()
  if (new Set(findings.map(f => f.metric)).size !== findings.length) return fail()
  const omitted = strings(d.omitted), limitations = strings(d.limitations)
  if (!limitations.length || (status === 'answered' && (!findings.length || omitted.length || errors.length))
    || (status === 'partial' && !evidence.length) || (status === 'unavailable' && findings.length)
    || (['clarification','unsupported'].includes(status) && (plan?.status !== status || code !== plan.reason || d.history_retrievals !== 0))) return fail()
  if (['answered', 'partial', 'unavailable'].includes(code) && code !== status) return fail()
  if ((status === 'answered' || status === 'partial') && plan?.status !== 'planned') return fail()
  if (status === 'partial' && code !== 'research_timeout' && (!findings.length || !omitted.length)) return fail()
  if (['model_refusal', 'model_truncated', 'model_quota', 'model_unavailable', 'invalid_model_output'].includes(code)
    && (status !== 'unavailable' || plan !== null || d.history_retrievals !== 0)) return fail()
  if (status === 'answered' && findings.length !== plan?.intents.length) return fail()
  if (plan && plan.status !== 'planned' && (status !== plan.status || code !== plan.reason)) return fail()
  return { symbol: request.symbol, plan, status, code, message: text(d.message), evidence, errors, findings, omitted, limitations,
    model_calls: d.model_calls as number, history_retrievals: d.history_retrievals as number }
}
export async function requestSelectedResearch(base: unknown, request: SelectedRequest, signal: AbortSignal, timeoutMs = 35000) {
  const url = identityUrl(base).replace(/\/api\/me$/, '/api/research/real/discovered')
  const controller = new AbortController(), abort = () => controller.abort()
  signal.addEventListener('abort', abort, { once: true }); if (signal.aborted) abort()
  const timer = setTimeout(abort, timeoutMs)
  let rejectAbort: () => void = () => {}
  const cancelled = new Promise<never>((_, reject) => { rejectAbort = () => reject(new SelectedResearchError('Research waiting cancelled or timed out; upstream work may still complete.')) })
  controller.signal.addEventListener('abort', rejectAbort, { once: true })
  try {
    controller.signal.throwIfAborted()
    const work = async () => {
      const response = await fetch(url, { method: 'POST', body: JSON.stringify(request), headers: { 'Content-Type': 'application/json' },
        signal: controller.signal, credentials: 'omit', cache: 'no-store', redirect: 'error' })
      if (response.status !== 200 || response.redirected) throw new SelectedResearchError(({409:'Selection expired or unavailable. Search again explicitly.',422:'Check the instruction, selected stock and explicit dates.',429:'Research is busy. Try again explicitly later.',503:'Selected-stock research is disabled or unavailable.'} as Record<number,string>)[response.status] ?? 'Selected-stock research failed. No automatic retry was made.')
      const result = parseSelectedResult(await response.json(), request)
      controller.signal.throwIfAborted(); return result
    }
    return await Promise.race([work(), cancelled])
  } finally { clearTimeout(timer); signal.removeEventListener('abort', abort); controller.signal.removeEventListener('abort', rejectAbort) }
}
export type SelectedState = { kind: 'idle' } | { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'result'; result: SelectedResult }
export function createSelectedResearch(reference: string, symbol: string, publish: (s: SelectedState) => void, retrieve = requestSelectedResearch) {
  let pending: AbortController | null = null, generation = 0, disposed = false
  return {
    dispose() { disposed = true; generation++; pending?.abort(); pending = null },
    async submit(base: unknown, question: string) {
      if (disposed || pending) return
      let request: SelectedRequest
      try { request = selectedInput(reference, symbol, question) } catch { publish({ kind: 'error', message: 'Use an instruction of 1–1000 characters and exactly two explicit dates within 90 calendar days. No pasted datasets.' }); return }
      const token = ++generation, controller = new AbortController(); pending = controller; publish({ kind: 'loading' })
      try { const result = await retrieve(base, request, controller.signal); if (!disposed && token === generation) publish({ kind: 'result', result }) }
      catch (error) { if (!disposed && token === generation) publish({ kind: 'error', message: error instanceof SelectedResearchError ? error.message : 'Research could not complete. Check configuration, selection expiry and dates before an explicit retry. Other discovery controls remain available.' }) }
      finally { if (token === generation) pending = null }
    },
  }
}
