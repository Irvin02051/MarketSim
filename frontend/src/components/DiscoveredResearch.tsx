import { useEffect, useId, useRef, useState } from 'react'
import { createSelectedResearch } from '../lib/discoveredResearch'
import type { SelectedState } from '../lib/discoveredResearch'
import { metricLabels } from '../lib/realResearch'

export default function DiscoveredResearch({ reference, symbol, name }: { reference: string; symbol: string; name: string }) {
  const [question, setQuestion] = useState(''), [state, setState] = useState<SelectedState>({ kind: 'idle' })
  const control = useRef<ReturnType<typeof createSelectedResearch> | null>(null)
  const id = useId(), evidenceId = `${id}-evidence`
  useEffect(() => {
    const current = createSelectedResearch(reference, symbol, setState); control.current = current
    return () => { current.dispose(); control.current = null }
  }, [reference, symbol])
  const result = state.kind === 'result' ? state.result : null
  return <section aria-labelledby={`${id}-heading`}>
    <h2 id={`${id}-heading`}>Research selected stock: {name} ({symbol})</h2>
    <p>Gemini plans an instruction for this exact selection. The backend retrieves and calculates; provider results never return to Gemini.</p>
    <p>Private local use only. Feature flags are not authentication or public-display permission. Unadjusted raw price change is not total return; corporate actions are unchecked. Raw-return variability is not annualized or a reliable risk measure.</p>
    <form onSubmit={event => { event.preventDefault(); void control.current?.submit(import.meta.env.VITE_API_BASE_URL, question) }}>
      <label htmlFor={`${id}-question`}>Research instruction for {symbol}</label>
      <p id={`${id}-help`}>Instructions only, no personal information or datasets. Include exactly two YYYY-MM-DD dates in order, within 90 calendar days. Request one or two raw descriptive metrics; no comparisons or recommendations. To research another stock, select it explicitly.</p>
      <textarea id={`${id}-question`} aria-describedby={`${id}-help`} required maxLength={1000} value={question} onChange={e => setQuestion(e.target.value)} />
      <button disabled={state.kind === 'loading'}>{state.kind === 'loading' ? 'Planning and retrieving…' : `Submit research for ${symbol}`}</button>
    </form>
    <p role="status" aria-live="polite">{state.kind === 'idle' ? 'No research request sent.' : state.kind === 'loading' ? 'Planning and retrieving.' : state.kind === 'error' ? state.message : `${state.result.status}: ${state.result.message}`}</p>
    <p>One model call and at most one history retrieval per submission. No retries or polling. Leaving or changing selection cancels waiting, but upstream work may complete. Target interpretation remains model-dependent.</p>
    {result && <>
      <p>Model calls: {result.model_calls} · History retrievals: {result.history_retrievals}</p>
      <ul>{result.findings.map(f => <li key={f.metric}>{f.statement} <a href={`#${evidenceId}`}>Evidence drh1</a></li>)}</ul>
      {result.evidence.map(e => <section id={evidenceId} key={e.id} aria-label={`Evidence for ${symbol}`}>
        <h3>{symbol} · {e.id} · Backend calculations</h3>
        <p>{e.metrics.source} / {e.metrics.data_kind} / {e.metrics.adjustment_basis} · {e.metrics.currency}</p>
        <p>Requested: {e.metrics.requested_range.start} – {e.metrics.requested_range.end}. Returned: {e.metrics.returned_range ? `${e.metrics.returned_range.start} – ${e.metrics.returned_range.end}` : 'Empty'}.</p>
        <p>Available snapshot: {e.metrics.available_range.start} – {e.metrics.available_range.end}. Observations: {e.metrics.observation_count}.</p>
        <p>Fetched: {e.metrics.fetched_at} (retrieval time, not market freshness). {e.metrics.cache_hit ? 'Cached snapshot' : 'New snapshot'}.</p>
        <dl>{Object.entries(metricLabels).map(([key, label]) => { const m = e.metrics[key as keyof typeof metricLabels]; return <div key={key}><dt>{label}</dt><dd>{m.value === null ? `Unavailable: ${m.reason}` : `${m.value} ${m.unit}`} · {m.observation_count} observations (requires {m.required_observations}) · {m.window ? `${m.window.start} – ${m.window.end}` : 'No available window'}</dd></div> })}</dl>
        <details><summary>Source and calculation limitations</summary><ul>{[...e.metrics.source_limitations, ...e.metrics.calculation_limitations].map((s,i) => <li key={i}>{s}</li>)}</ul></details>
      </section>)}
      <ul>{result.errors.map(e => <li key={e.symbol}>{e.symbol}: {e.message} ({e.status}){e.available_range && ` Available: ${e.available_range.start} – ${e.available_range.end}`}</li>)}{result.omitted.map((s,i) => <li key={i}>{s}</li>)}</ul>
      <details><summary>Workflow limitations</summary><ul>{result.limitations.map((s,i) => <li key={i}>{s}</li>)}</ul></details>
    </>}
  </section>
}
