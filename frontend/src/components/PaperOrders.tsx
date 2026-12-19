import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/authContext'
import { getBrowserAuthClient } from '../lib/auth'
import { ledgerController, orderController, paperClient, shares } from '../lib/paperOrders'
import type { ListState, OrderState } from '../lib/paperOrders'
import type { Draft, Ledger, Order, Selection, Trade } from '../lib/paperOrderData'
import UserCash from './UserCash'
import '../styles/PaperOrders.css'

const outcomes = {
  executed: 'Simulated order executed',
  expired: 'Preview expired',
  insufficient_shares: 'Order rejected — insufficient shares',
  insufficient_cash: 'Order rejected — insufficient virtual cash',
  overflow: 'Order rejected — account limit exceeded',
  pending: 'Review simulated order',
}

function Details({ order }: { order: Order | Trade }) {
  return <article className="paper-details">
    <h3>{order.side === 'buy' ? 'Buy' : 'Sell'} {order.quantity} × {order.symbol}</h3>
    <dl>
      <div><dt>Unit price</dt><dd>{order.unit_price} USD</dd></div>
      <div><dt>Fees</dt><dd>{order.fees} USD</dd></div>
      <div><dt>Total</dt><dd>{order.total} USD</dd></div>
      <div><dt>Trading date</dt><dd>{order.trading_date}</dd></div>
      <div><dt>Price source</dt><dd>Alpha Vantage · End of day</dd></div>
      <div><dt>Retrieved</dt><dd><time dateTime={order.fetched_at}>{order.fetched_at}</time></dd></div>
      {'expires_at' in order && <div><dt>Preview expiration</dt><dd><time dateTime={order.expires_at}>{order.expires_at}</time></dd></div>}
      {order.executed_at && <>
        <div><dt>Simulated execution</dt><dd><time dateTime={order.executed_at}>{order.executed_at}</time></dd></div>
        <div><dt>Cash after trade</dt><dd>{order.cash_after} USD</dd></div>
        <div><dt>Receipt ID</dt><dd>{order.preview_id}</dd></div>
      </>}
    </dl>
  </article>
}

function LedgerList({ owner, kind, executed }: { owner: string; kind: Ledger; executed: boolean }) {
  const [state, setState] = useState<ListState>({ items: [], next_cursor: null, busy: true, failed: false })
  const control = useRef<ReturnType<typeof ledgerController> | null>(null)
  useLayoutEffect(() => {
    const auth = getBrowserAuthClient()?.auth ?? null
    const current = ledgerController(paperClient(import.meta.env.VITE_API_BASE_URL, auth, owner), kind, setState)
    control.current = current
    const sub = auth?.onAuthStateChange((_event, session) => {
      if (session?.user.id !== owner) {
        current.dispose()
        setState({ items: [], next_cursor: null, busy: true, failed: false })
      }
    }).data.subscription
    void current.refresh()
    return () => { current.dispose(); sub?.unsubscribe(); control.current = null }
  }, [owner, kind])
  const title = kind === 'holdings' ? 'Holdings' : 'Trade history'
  return <section className="paper-card" aria-label={title}>
    <div className="paper-row"><h2>{title}</h2>
      <button type="button" disabled={state.busy} onClick={() => void control.current?.refresh()}>Refresh {title.toLowerCase()}</button>
    </div>
    {state.failed && <p role="alert">Could not load {title.toLowerCase()}. {executed && 'Your order executed. '}
      Balances and history may need refreshing.</p>}
    <p role="status">{state.busy ? 'Loading ' + title.toLowerCase() + '…' : state.failed ? '' :
      state.items.length ? state.items.length + ' shown' + (state.next_cursor ? ' · More available' : '') :
      'No simulated ' + kind + ' yet.'}</p>
    {state.items.map(item => 'preview_id' in item ? <Details key={item.preview_id} order={item} /> :
      <div key={item.symbol} className="paper-row paper-position">
        <strong>{item.symbol}</strong><span>{item.quantity} {item.quantity === '1' ? 'share' : 'shares'}</span>
        <small>Updated <time dateTime={item.updated_at}>{item.updated_at}</time></small>
      </div>)}
    {state.next_cursor && <button type="button" disabled={state.busy} onClick={() => void control.current?.more()}>
      Load more {kind}</button>}
  </section>
}

function Review({ order, waiting, confirm, cancel }: {
  order: Order; waiting: boolean; confirm: () => void; cancel: () => void
}) {
  const until = Date.parse(order.expires_at)
  const [expired, setExpired] = useState(() => Date.now() >= until)
  useEffect(() => {
    const timer = setTimeout(() => setExpired(true), Math.max(0, until - Date.now()))
    return () => clearTimeout(timer)
  }, [until])
  return <>
    <Details order={order} />
    <p role="status">{waiting ? 'Confirming simulated order…' : expired
      ? 'Preview expired. Return to the form for a new preview.' : 'Review all terms before confirming.'}</p>
    <div className="paper-row">
      <button type="button" className="paper-primary" disabled={waiting || expired} onClick={confirm}>Confirm simulated {order.side}</button>
      <button type="button" disabled={waiting} onClick={cancel}>Cancel preview</button>
    </div>
  </>
}

type Props = { selection?: Selection; accountPage?: boolean }
function Workspace({ owner, selection, accountPage }: Props & { owner: string }) {
  const [side, setSide] = useState<Draft['side']>('buy')
  const [quantity, setQuantity] = useState('1')
  const [state, setState] = useState<OrderState>({ phase: 'idle' })
  const [cleared, setCleared] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const control = useRef<ReturnType<typeof orderController> | null>(null)
  useLayoutEffect(() => {
    const auth = getBrowserAuthClient()?.auth ?? null
    const current = orderController(paperClient(import.meta.env.VITE_API_BASE_URL, auth, owner), owner, setState)
    control.current = current
    const sub = auth?.onAuthStateChange((_event, session) => {
      if (session?.user.id !== owner) { current.dispose(); setCleared(true) }
    }).data.subscription
    return () => { current.dispose(); sub?.unsubscribe(); control.current = null }
  }, [owner])
  useEffect(() => {
    if (state.phase === 'review' || state.phase === 'complete' || state.phase === 'uncertain') heading.current?.focus()
  }, [state.phase])
  if (cleared) return null
  const phase = state.phase
  const count = shares(quantity)
  const receipt = phase === 'complete' ? state.order : null
  const executed = receipt?.status === 'executed'
  const form = selection && ['idle', 'previewing', 'review', 'confirming'].includes(phase)
  const resolving = phase === 'uncertain' || phase === 'checking'
  return <>
    {(form || resolving || receipt || phase === 'blocked') && <section className="paper-card" aria-label="Paper order">
      <p className="paper-label">Paper trading · Virtual USD</p>
      <h2 ref={heading} tabIndex={-1}>{receipt ? outcomes[receipt.status] : resolving ? 'Unresolved confirmation' :
        phase === 'blocked' ? 'Trading unavailable' : phase === 'review' || phase === 'confirming'
          ? 'Review simulated order' : 'Simulate a trade in ' + selection?.symbol}</h2>
      <p>Simulated orders use recorded end-of-day prices, never live fills. Splits and dividends are not handled.</p>
      {form && selection && <form onSubmit={event => {
        event.preventDefault()
        if (count) void control.current?.preview({ ...selection, side, quantity: count })
      }}>
        <label>Side
          <select value={side} disabled={phase === 'confirming'} onChange={event => {
            control.current?.edit(); setSide(event.target.value === 'sell' ? 'sell' : 'buy')
          }}><option value="buy">Buy</option><option value="sell">Sell</option></select>
        </label>
        <label>Whole shares
          <input type="text" inputMode="numeric" required aria-describedby="paper-size" aria-invalid={!count}
            value={quantity} disabled={phase === 'confirming'} onChange={event => {
              control.current?.edit(); setQuantity(event.target.value)
            }} />
        </label>
        {(phase === 'idle' || phase === 'previewing') && <button className="paper-primary" disabled={!count || phase === 'previewing'}>
          Preview simulated order</button>}
        <small id="paper-size">Enter 1 to 10,000 whole shares. Previewing checks your paper account and may request a quote. It reserves no funds or shares.</small>
      </form>}
      {phase === 'previewing' && <p role="status">Preparing preview…</p>}
      {'message' in state && state.message && <p role="alert">{state.message}</p>}
      {(phase === 'review' || phase === 'confirming') && <Review order={state.order} waiting={phase === 'confirming'}
        confirm={() => void control.current?.confirm()} cancel={() => { control.current?.edit(); heading.current?.focus() }} />}
      {resolving && <>
        <p>Leaving this page or cancelling a request cannot reverse a completed trade.</p>
        <button type="button" disabled={phase === 'checking'} onClick={() => void control.current?.check()}>
          {phase === 'checking' ? 'Checking status…' : 'Check order status'}</button>
      </>}
      {receipt && <>
        <Details order={receipt} />
        <button type="button" onClick={() => { control.current?.reset(); heading.current?.focus() }}>Dismiss result</button>
      </>}
      {!accountPage && <p><Link to="/paper-trading">Open paper account and trade history</Link></p>}
    </section>}
    {(accountPage || executed) && <div key={executed ? receipt.preview_id : 'account'}>
      <UserCash owner={owner} executed={executed} />
      <LedgerList owner={owner} kind="holdings" executed={executed} />
      <LedgerList owner={owner} kind="trades" executed={executed} />
    </div>}
  </>
}

export default function PaperOrders(props: Props) {
  const auth = useAuth()
  if (auth.status !== 'signed_in') {
    if (!props.selection) return null
    if (auth.status === 'signed_out') return <p><Link to="/login">Log in</Link> to simulate an order with a paper account.</p>
    return <p role="status">{auth.status === 'loading' ? 'Checking session…' : 'Paper trading is unavailable.'}</p>
  }
  return <Workspace key={auth.user.id + ':' + (props.selection?.selection_ref ?? '') + ':' + (props.selection?.symbol ?? '')}
    owner={auth.user.id} {...props} />
}
