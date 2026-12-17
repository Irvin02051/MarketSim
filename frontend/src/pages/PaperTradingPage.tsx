import { useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/authContext'
import { getBrowserAuthClient } from '../lib/auth'
import { paperController, requestPaperAccount, type PaperState } from '../lib/paperAccount'
import '../styles/DashboardPage.css'
import '../styles/WatchlistPage.css'

function UserCash({ owner }: { owner: string }) {
  const [state, setState] = useState<PaperState>({ status: 'loading' })
  const control = useRef<ReturnType<typeof paperController> | null>(null)
  useLayoutEffect(() => {
    document.title = 'Paper trading | MarketSim'
    const auth = getBrowserAuthClient()?.auth ?? null
    const current = paperController((method, signal) =>
      requestPaperAccount(import.meta.env.VITE_API_BASE_URL, auth, owner, method, signal), setState)
    control.current = current
    const subscription = auth?.onAuthStateChange((_event, session) => {
      if (session?.user.id !== owner) current.dispose()
    }).data.subscription
    void current.refresh()
    return () => { subscription?.unsubscribe(); current.dispose(); control.current = null }
  }, [owner])
  const busy = state.status === 'loading' || state.status === 'creating'
  return <div className="dashboard-page"><main className="dashboard-main">
    <div className="dashboard-intro"><h1>Paper trading</h1>
      <p>All funds are virtual. Trading is unavailable. Your cash balance excludes any portfolio valuation.</p></div>
    <nav className="watchlist-navigation"><Link to="/account">Account</Link><Link to="/dashboard">Demo dashboard</Link></nav>
    <section className="personal-watchlist" aria-label="Virtual cash">
      <p role="status">{state.status === 'loading' ? 'Loading account…' : state.status === 'creating'
        ? 'Creating account…' : state.status === 'ready' ? 'Paper account loaded.' : ''}</p>
      {state.status === 'error' && <p role="alert">{state.message}</p>}
      {state.status === 'absent' && <><p>Start with a one-time virtual balance of 100,000.00 USD.</p>
        <button onClick={() => void control.current?.create()}>Create paper-trading account</button></>}
      {state.status === 'ready' && <>
        <h2>Virtual cash · {state.account.cash} USD</h2>
        <p>Created <time dateTime={state.account.created_at}>{new Date(state.account.created_at).toLocaleString()}</time></p>
        <h3>Opening funding</h3>
        <p>+{state.account.opening_funding.amount} USD · <time dateTime={state.account.opening_funding.created_at}>
          {new Date(state.account.opening_funding.created_at).toLocaleString()}</time></p>
      </>}
      <button disabled={busy || state.status === 'cleared'} onClick={() => void control.current?.refresh()}>Refresh account</button>
    </section>
  </main></div>
}

export default function PaperTradingPage() {
  const auth = useAuth()
  return auth.status === 'signed_in' ? <UserCash key={auth.user.id} owner={auth.user.id} /> : null
}
