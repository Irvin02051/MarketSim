import { useEffect, useRef, useState } from 'react'
import { createQuoteRequest, requestDiscoveredQuote } from '../lib/quotes'
import type { QuoteState } from '../lib/quotes'
import { QuoteView } from './WatchlistQuote'
import '../styles/WatchlistPage.css'

export default function DiscoveredQuote({ reference, symbol }: { reference: string; symbol: string }) {
  const [state, setState] = useState<QuoteState | null>(null)
  const control = useRef<ReturnType<typeof createQuoteRequest> | null>(null)
  useEffect(() => {
    const current = createQuoteRequest(signal => requestDiscoveredQuote(import.meta.env.VITE_API_BASE_URL, reference, symbol, signal), setState)
    control.current = current
    return () => { current.dispose(); control.current = null }
  }, [reference, symbol])
  return <section aria-label="Discovered end-of-day quote">
    <h2>End-of-day quote: {symbol}</h2>
    <p>Explicit provider request. Trading date and retrieval time are separate; this is not real-time data.</p>
    {state ? <QuoteView symbol={symbol} state={state} refresh={() => { void control.current?.refresh() }} />
      : <><button type="button" onClick={() => { void control.current?.refresh() }}>Load end-of-day quote</button>
        <p role="status">No quote request sent.</p></>}
  </section>
}
