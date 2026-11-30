import { useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/authContext'
import { getBrowserAuthClient } from '../lib/auth'
import { messages, requestWatchlist } from '../lib/watchlist'
import { createDiscoveredSave } from '../lib/discoveredSave'
import type { SaveState } from '../lib/discoveredSave'

function Save({ userId, reference, symbol }: { userId: string; reference: string; symbol: string }) {
  const [state, setState] = useState<SaveState>({ phase: 'idle' })
  const control = useRef<ReturnType<typeof createDiscoveredSave> | null>(null)
  useLayoutEffect(() => {
    const auth = getBrowserAuthClient()?.auth ?? null
    const current = createDiscoveredSave(signal => requestWatchlist(import.meta.env.VITE_API_BASE_URL,
      auth, userId, { method: 'POST', symbol, selection_ref: reference }, signal), setState)
    control.current = current
    const sub = auth?.onAuthStateChange((_event, session) => {
      if (!session || session.user.id !== userId) { current.dispose(); setState({ phase: 'idle' }) }
    }).data.subscription
    return () => { current.dispose(); sub?.unsubscribe(); control.current = null }
  }, [userId, reference, symbol])
  const locked = ['saving', 'saved', 'duplicate', 'uncertain'].includes(state.phase) || state.code === 'expired'
  return <section aria-label="Save selected ticker">
    <p>Save {symbol} as a personal ticker bookmark, not a provider-approved instrument or investment recommendation.</p>
    <button disabled={locked} onClick={() => { void control.current?.save() }}>Add to my watchlist</button>
    <p role="status" aria-live="polite">{state.phase === 'saving' ? 'Saving…' : state.phase === 'saved' ? 'Ticker saved.'
      : state.phase === 'uncertain' ? 'This write may have completed. Refresh your watchlist before trying again.'
      : state.code ? messages[state.code] : 'No save request sent.'}</p>
    <Link to="/watchlist">Open my watchlist to check or refresh saved tickers</Link>
  </section>
}
export default function DiscoveredWatchlistSave({ reference, symbol }: { reference: string; symbol: string }) {
  const auth = useAuth()
  if (auth.status === 'loading') return <p role="status">Checking your session…</p>
  if (auth.status === 'unavailable') return <p role="status">Account access is unavailable. Saving requires a working session.</p>
  if (auth.status === 'signed_out') return <p><Link to="/login">Log in</Link> to save a ticker. No save will resume automatically.</p>
  return <Save key={`${auth.user.id}:${reference}:${symbol}`} userId={auth.user.id} reference={reference} symbol={symbol} />
}
