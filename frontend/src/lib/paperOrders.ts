import { identityUrl } from './identity.ts'
import { parseOrder, parsePage, uuid, validateCursor } from './paperOrderData.ts'
import type { Draft, Ledger, Order, Page } from './paperOrderData.ts'
import { savedSymbol, type SessionAccess } from './watchlist.ts'

export const uncertain = 'The confirmation may have completed. Check order status before placing another order.'
const storageProblem = 'Cannot safely track this order in this tab. Check your paper account and session storage.'
const unavailable = 'Paper trading is unavailable. Check your connection and account.'
class OrderError extends Error {}

export function shares(text: string) {
  return /^(?:[1-9]\d{0,3}|10000)$/.test(text) ? Number(text) : null
}

export function paperClient(base: unknown, auth: SessionAccess | null, owner: string) {
  async function send(path: string, signal: AbortSignal, method = 'GET', draft?: Draft, beforeSend?: () => void) {
    const root = identityUrl(base).replace(/\/api\/me$/, '')
    signal.throwIfAborted()
    const session = await auth?.getSession()
    signal.throwIfAborted()
    const current = session?.data.session
    if (session?.error || !current || current.user.id !== owner || !current.access_token
      || current.access_token.length > 8185 || !/^[A-Za-z0-9._~+/-]+=*$/.test(current.access_token)) {
      throw new OrderError('Check your session and sign in again.')
    }
    const headers: Record<string, string> = { Authorization: 'Bearer ' + current.access_token }
    if (draft) headers['Content-Type'] = 'application/json'
    beforeSend?.()
    const response = await fetch(root + path, {
      signal, method, credentials: 'omit', cache: 'no-store', redirect: 'error', headers,
      ...(draft ? { body: JSON.stringify(draft) } : {}),
    })
    if (response.redirected) throw new OrderError(unavailable)
    if (response.status === 401) throw new OrderError('Sign in again to access your paper account.')
    if (draft && response.status === 409) {
      const error = await response.json()
      throw new OrderError(error?.detail === 'Create a paper account first.'
        ? 'Create a paper account before previewing an order.' : 'Selection unavailable. Search and select the stock again.')
    }
    if (response.status === 429) throw new OrderError('Quote request limit reached. Try later.')
    if (response.status === 502 || response.status === 504) throw new OrderError('No usable end-of-day quote is available.')
    if (response.status !== 200) throw new OrderError(unavailable)
    const data: unknown = await response.json()
    signal.throwIfAborted()
    return data
  }

  return {
    async preview(input: Draft, signal: AbortSignal) {
      const { symbol, selection_ref, side, quantity } = input
      if (!savedSymbol(symbol) || !/^[0-9a-f]{32}$/.test(selection_ref) || !Number.isInteger(quantity)
        || !shares(String(quantity)) || (side !== 'buy' && side !== 'sell')) throw new OrderError('Invalid order.')
      const draft = { symbol, selection_ref, side, quantity }
      // The preview endpoint checks the account before requesting a provider quote.
      return parseOrder(await send('/api/paper-orders/preview', signal, 'POST', draft), draft)
    },
    async confirm(order: Order, signal: AbortSignal, remember: () => void) {
      if (!uuid(order.preview_id)) throw new Error()
      return parseOrder(await send('/api/paper-orders/' + order.preview_id + '/confirm',
        signal, 'POST', undefined, remember), order)
    },
    async status(id: string, signal: AbortSignal) {
      if (!uuid(id)) throw new Error()
      return parseOrder(await send('/api/paper-orders/' + id, signal), id)
    },
    async page(kind: Ledger, cursor: string | undefined, signal: AbortSignal) {
      if (cursor !== undefined) validateCursor(kind, cursor)
      const suffix = cursor ? '?' + new URLSearchParams({ cursor }) : ''
      return parsePage(await send('/api/paper-' + kind + suffix, signal), kind, cursor)
    },
  }
}

type Client = ReturnType<typeof paperClient>
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
export type OrderState =
  | { phase: 'idle' | 'previewing' | 'checking' | 'blocked' | 'uncertain'; message?: string }
  | { phase: 'review' | 'confirming' | 'complete'; order: Order }

// One active action per mounted owner/selection. Abort also bounds SDK session lookup.
function gate() {
  let active: AbortController | null = null
  let disposed = false
  return {
    get busy() { return disposed || active !== null },
    cancel() { active?.abort(); active = null },
    dispose() { disposed = true; this.cancel() },
    async run<T>(work: (signal: AbortSignal) => Promise<T>, done: (value: T) => void, fail: (error: unknown) => void) {
      if (disposed || active) return
      const request = new AbortController()
      active = request
      const timeout = setTimeout(() => request.abort(), 25000)
      const aborted = new Promise<never>((_, reject) =>
        request.signal.addEventListener('abort', () => reject(new Error()), { once: true }))
      try {
        const value = await Promise.race([work(request.signal), aborted])
        if (active === request) done(value)
      } catch (error) {
        if (active === request) fail(error)
      } finally {
        clearTimeout(timeout)
        if (active === request) active = null
      }
    },
  }
}

export function orderController(client: Client, owner: string, publish: (state: OrderState) => void,
  storage: () => Store = () => window.sessionStorage) {
  const key = 'marketsim:paper-confirmation:' + owner
  const lock = gate()
  let state: OrderState = { phase: 'idle' }
  let ticket: string | null = null
  let reviewed: Order | undefined
  function update(next: OrderState) { state = next; publish(next) }
  function recover(message = uncertain) { update({ phase: 'uncertain', message }) }
  try {
    ticket = storage().getItem(key)
    if (ticket !== null && !uuid(ticket)) throw new Error()
    if (ticket) recover()
    else update({ phase: 'idle' })
  } catch { update({ phase: 'blocked', message: storageProblem }) }

  function finish(order: Order) {
    if (order.status === 'pending') {
      recover('The order is still pending. Check its status again later.')
      return
    }
    if (reviewed) parseOrder(order, reviewed)
    if (order.preview_id !== ticket) throw new Error()
    try {
      if (storage().getItem(key) === ticket) storage().removeItem(key)
    } catch { /* A later read can safely reconcile the same receipt. */ }
    ticket = null
    reviewed = undefined
    update({ phase: 'complete', order })
  }

  return {
    edit() {
      if (ticket || state.phase === 'blocked' || state.phase === 'complete') return
      lock.cancel()
      update({ phase: 'idle' })
    },
    preview(draft: Draft) {
      if (lock.busy || state.phase !== 'idle') return
      update({ phase: 'previewing' })
      return lock.run(signal => client.preview(draft, signal), order => {
        if (Date.parse(order.expires_at) <= Date.now()) update({ phase: 'idle', message: 'Preview expired. Request a new preview.' })
        else update({ phase: 'review', order })
      }, error => update({ phase: 'idle', message: error instanceof OrderError ? error.message : unavailable }))
    },
    confirm() {
      if (lock.busy || state.phase !== 'review') return
      const order = state.order
      function checkTime() {
        if (Date.now() >= Date.parse(order.expires_at)) throw new OrderError('Preview expired. Request a new preview.')
      }
      update({ phase: 'confirming', order })
      return lock.run(async signal => {
        checkTime()
        return client.confirm(order, signal, () => {
          signal.throwIfAborted()
          checkTime()
          // Persist immediately before dispatch. Never send if recovery is unavailable.
          try {
            const store = storage()
            if (store.getItem(key) !== null) throw new Error()
            store.setItem(key, order.preview_id)
            ticket = order.preview_id
            reviewed = order
          } catch { throw new OrderError(storageProblem) }
        })
      }, finish, error => {
        if (ticket) recover()
        else update({ phase: 'idle', message: error instanceof OrderError ? error.message : unavailable })
      })
    },
    check() {
      if (lock.busy || state.phase !== 'uncertain' || !ticket) return
      const id = ticket
      update({ phase: 'checking' })
      return lock.run(signal => client.status(id, signal), finish, () => recover('Status could not be verified. ' + uncertain))
    },
    reset() { if (state.phase === 'complete') update({ phase: 'idle' }) },
    dispose() { lock.dispose() },
  }
}

export type ListState = Page & { busy: boolean; failed: boolean }
export function ledgerController(client: Client, kind: Ledger, publish: (state: ListState) => void) {
  const lock = gate()
  let page: Page = { items: [], next_cursor: null }
  function read(more: boolean) {
    if (lock.busy || (more && !page.next_cursor)) return
    const cursor = more ? page.next_cursor! : undefined
    publish({ ...page, busy: true, failed: false })
    return lock.run(signal => client.page(kind, cursor, signal), next => {
      const items = more ? [...page.items, ...next.items] : next.items
      if (new Set(items.map(item => 'preview_id' in item ? item.preview_id : item.symbol)).size !== items.length) throw new Error()
      page = { items, next_cursor: next.next_cursor }
      publish({ ...page, busy: false, failed: false })
    }, () => publish({ ...page, busy: false, failed: true }))
  }
  return { refresh: () => read(false), more: () => read(true), dispose: () => lock.dispose() }
}
