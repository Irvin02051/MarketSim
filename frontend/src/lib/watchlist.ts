import { identityUrl } from './identity.ts'

export const symbols = ['AAPL', 'MSFT', 'NVDA'] as const
export type Symbol = typeof symbols[number]
export type Item = { symbol: string; created_at: string }
export type Operation = { method: 'GET'; cursor?: string } | { method: 'POST'; symbol: Symbol }
  | { method: 'DELETE'; symbol: string } | { method: 'POST'; symbol: string; selection_ref: string }
export type Page = { items: Item[]; next_cursor: string | null }
export function savedSymbol(value: unknown): value is string {
  return typeof value === 'string' && value.trim() === value && /^[A-Za-z0-9][A-Za-z0-9.\-^/]{0,31}$/.test(value)
}
export type Code = 'expired' | 'authentication' | 'forbidden' | 'configuration' | 'unavailable' | 'network' | 'timeout' | 'malformed' | 'invalid' | 'duplicate'
export const messages: Record<Code, string> = {
  expired: 'Selection expired or unavailable. Search again explicitly before saving.',
  authentication: 'Your session was not accepted. Please log in again.',
  forbidden: 'Access to your watchlist was denied. Please try again later.',
  configuration: 'Personal watchlists are unavailable with the current configuration.',
  unavailable: 'The watchlist service is unavailable. Please try again later.',
  network: 'Could not reach your watchlist. Check your connection and refresh.',
  timeout: 'The watchlist request timed out.',
  malformed: 'Your watchlist could not be verified. Please refresh.',
  invalid: 'Invalid ticker or watchlist request.',
  duplicate: 'This symbol is already saved. Refresh to see the current list.',
}
export class WatchlistError extends Error {
  code: Code
  uncertain: boolean
  constructor(code: Code, uncertain = false) {
    super(messages[code]); this.code = code; this.uncertain = uncertain
  }
}
type Session = { access_token: string; user: { id: string } }
export type SessionAccess = {
  getSession: () => Promise<{ data: { session: Session | null }; error: unknown }>
  onAuthStateChange: (callback: (event: string, session: Session | null) => void) => {
    data: { subscription: { unsubscribe: () => void } }
  }
}
function supported(value: unknown): value is Symbol {
  return typeof value === 'string' && symbols.some(symbol => symbol === value)
}
function item(value: unknown): Item {
  if (!value || typeof value !== 'object' || !('symbol' in value) || !savedSymbol(value.symbol)
    || !('created_at' in value) || typeof value.created_at !== 'string') throw new WatchlistError('malformed')
  const stamp = value.created_at
  // Require a real calendar date and explicit offset, not Date.parse's date repair.
  const match = /^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(stamp)
  if (!match || !Number.isFinite(Date.parse(stamp))
    || new Date(`${match[1]}T00:00:00Z`).toISOString().slice(0, 10) !== match[1]) throw new WatchlistError('malformed')
  return { symbol: value.symbol, created_at: stamp }
}
export function parseItems(value: unknown): Item[] {
  if (!value || typeof value !== 'object' || !('items' in value) || !Array.isArray(value.items)
    || value.items.length > 100) throw new WatchlistError('malformed')
  const items = value.items.map(item)
  if (new Set(items.map(row => row.symbol)).size !== items.length) throw new WatchlistError('malformed')
  return items
}

/** Twelve seconds total: session lookup, fetch and response reading; no retries. */
export async function requestWatchlist(base: unknown, auth: SessionAccess | null, userId: string,
  operation: Operation, signal: AbortSignal, timeoutMs = 12000): Promise<Page> {
  let url: string
  try { url = identityUrl(base).replace(/\/api\/me$/, '/api/watchlist') }
  catch { throw new WatchlistError('configuration') }
  if (!auth) throw new WatchlistError('configuration')
  if (operation.method === 'GET') {
    if (operation.cursor !== undefined) {
      if (!savedSymbol(operation.cursor)) throw new WatchlistError('invalid')
      url += '?' + new URLSearchParams({ cursor: operation.cursor })
    }
  } else {
    if (!savedSymbol(operation.symbol)) throw new WatchlistError('invalid')
    if (operation.method === 'DELETE') url += '?' + new URLSearchParams({ symbol: operation.symbol })
    else if ('selection_ref' in operation) {
      if (!/^[a-f0-9]{32}$/.test(operation.selection_ref)) throw new WatchlistError('invalid')
      url += '/discovered'
    } else if (!supported(operation.symbol)) throw new WatchlistError('invalid')
  }
  const controller = new AbortController()
  let sent = false
  let rejectAbort: (error: unknown) => void = () => {}
  const interrupted = new Promise<never>((_, reject) => { rejectAbort = reject })
  const abort = () => { controller.abort(); rejectAbort(new DOMException('Cancelled', 'AbortError')) }
  const timer = setTimeout(() => {
    controller.abort(); rejectAbort(new WatchlistError('timeout', sent && operation.method !== 'GET'))
  }, timeoutMs)
  signal.addEventListener('abort', abort, { once: true })
  let unsubscribe: (() => void) | undefined
  try {
    if (signal.aborted) abort()
    const work = async () => {
      controller.signal.throwIfAborted()
      // Synchronous invalidation prevents a delayed getSession from sending an old token.
      unsubscribe = auth.onAuthStateChange((_event, session) => {
        if (!session || session.user.id !== userId) abort()
      }).data.subscription.unsubscribe
      const { data, error } = await auth.getSession()
      controller.signal.throwIfAborted()
      if (error) throw new WatchlistError('authentication')
      const session = data.session
      if (!session || session.user.id !== userId || !/^[A-Za-z0-9._~+/-]+=*$/.test(session.access_token)
        || session.access_token.length > 8185) throw new WatchlistError('authentication')
      const headers: Record<string, string> = { Authorization: `Bearer ${session.access_token}` }
      if (operation.method === 'POST') headers['Content-Type'] = 'application/json'
      sent = true
      const response = await fetch(url, { method: operation.method, headers, signal: controller.signal,
        credentials: 'omit', cache: 'no-store', redirect: 'error',
        ...(operation.method === 'POST' ? { body: JSON.stringify({ symbol: operation.symbol, ...('selection_ref' in operation ? { selection_ref: operation.selection_ref } : {}) }) } : {}) })
      controller.signal.throwIfAborted()
      if (response.redirected || (response.status >= 300 && response.status < 400)) throw new WatchlistError('network')
      const codes: Record<number, Code> = { 401: 'authentication', 403: 'forbidden', 422: 'invalid', 503: 'unavailable' }
      if (operation.method === 'POST' && response.status === 409) {
        // The discovery route uses 409 for stale eligibility; duplicate DB writes
        // retain the existing fixed safe message.
        if ('selection_ref' in operation) {
          const body = await response.json().catch(() => null)
          throw new WatchlistError(body?.detail === 'Symbol is already saved.' ? 'duplicate' : 'expired')
        }
        throw new WatchlistError('duplicate')
      }
      if (codes[response.status]) throw new WatchlistError(codes[response.status])
      const expected = operation.method === 'GET' ? 200 : operation.method === 'POST' ? 201 : 204
      if (response.status !== expected) throw new WatchlistError('unavailable')
      if (operation.method === 'DELETE') return { items: [], next_cursor: null } // A 204 has no JSON body.
      let body: unknown
      try { body = await response.json() } catch { throw new WatchlistError('malformed') }
      controller.signal.throwIfAborted()
      if (operation.method === 'GET') {
        const items = parseItems(body)
        const cursor = (body as Record<string, unknown>).next_cursor
        if (cursor !== null && (!savedSymbol(cursor) || items.length !== 100 || cursor !== items.at(-1)?.symbol
          || cursor === operation.cursor)) throw new WatchlistError('malformed')
        return { items, next_cursor: cursor as string | null }
      }
      const added = item(body)
      if (added.symbol !== operation.symbol) throw new WatchlistError('malformed')
      return { items: [added], next_cursor: null }
    }
    return await Promise.race([interrupted, work()])
  } catch (error) {
    if (signal.aborted || (controller.signal.aborted && !(error instanceof WatchlistError))) {
      throw new DOMException('Cancelled', 'AbortError')
    }
    const safe = error instanceof WatchlistError ? error : new WatchlistError('network')
    if (sent && operation.method !== 'GET' && ['network', 'timeout', 'unavailable', 'malformed'].includes(safe.code)) safe.uncertain = true
    throw safe
  } finally {
    clearTimeout(timer); signal.removeEventListener('abort', abort); unsubscribe?.()
  }
}

export type WatchlistState = {
  items: Item[]; nextCursor: string | null; loaded: boolean; busy: 'GET' | 'POST' | 'DELETE' | null;
  code: Code | null; notice: string; needsRefresh: boolean
}
export const initialState: WatchlistState = { items: [], nextCursor: null, loaded: false, busy: null, code: null, notice: '', needsRefresh: false }
/** One component-owned queue gate; reads and writes cannot race. Disposal clears private data. */
export function createWatchlist(run: (op: Operation, signal: AbortSignal) => Promise<Page>,
  publish: (state: WatchlistState) => void) {
  let state = { ...initialState }
  let pending: AbortController | null = null
  let disposed = false
  const update = (next: Partial<WatchlistState>) => { state = { ...state, ...next }; publish(state) }
  return {
    async execute(op: Operation) {
      if (disposed || pending || (op.method === 'GET' && op.cursor !== undefined && (state.needsRefresh || op.cursor !== state.nextCursor)) || (op.method !== 'GET' && (!state.loaded || state.needsRefresh))) return
      const controller = new AbortController(); pending = controller
      update({ busy: op.method, code: null, notice: state.needsRefresh ? state.notice : '' })
      try {
        const page = await run(op, controller.signal)
        const rows = page.items
        if (disposed || controller.signal.aborted) return
        const items = op.method === 'GET' ? (op.cursor ? [...state.items.filter(item => !rows.some(row => row.symbol === item.symbol)), ...rows] : rows) : op.method === 'DELETE'
          ? state.items.filter(row => row.symbol !== op.symbol)
          : [...state.items.filter(row => row.symbol !== op.symbol), ...rows].sort((a, b) => a.symbol.localeCompare(b.symbol))
        update({ items, nextCursor: op.method === 'GET' ? page.next_cursor : state.nextCursor, loaded: true, needsRefresh: false, notice: op.method === 'GET' ? 'Watchlist refreshed.'
          : op.method === 'POST' ? `${op.symbol} saved.` : `${op.symbol} removed.` })
      } catch (error) {
        if (disposed || controller.signal.aborted) return
        const safe = error instanceof WatchlistError ? error : new WatchlistError('network', op.method !== 'GET')
        update({ code: safe.code, needsRefresh: state.needsRefresh || safe.uncertain || safe.code === 'duplicate',
          ...(safe.code === 'authentication' ? { items: [], nextCursor: null, loaded: false } : {}),
          notice: safe.uncertain ? 'This change may have completed. Refresh your watchlist before trying another change.' : state.needsRefresh ? state.notice : '' })
      } finally {
        if (pending === controller) { pending = null; if (!disposed) update({ busy: null }) }
      }
    },
    dispose() { disposed = true; pending?.abort(); pending = null; update({ ...initialState }) },
  }
}
