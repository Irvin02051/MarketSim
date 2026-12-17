import { identityUrl } from './identity.ts'
import type { SessionAccess } from './watchlist.ts'

export type PaperAccount = {
  currency: 'USD'
  cash: string
  created_at: string
  opening_funding: { amount: string; created_at: string }
}
type Method = 'GET' | 'POST'
type State = { status: 'loading' | 'creating' | 'absent' | 'cleared' }
  | { status: 'error'; message: string }
  | { status: 'ready'; account: PaperAccount }

function timestamp(value: unknown) {
  return typeof value === 'string' && /^\d{4}-\d\d-\d\dT.*(Z|[+-]\d\d:\d\d)$/.test(value)
    && Number.isFinite(Date.parse(value))
}

class Rejected extends Error {}

export async function requestPaperAccount(base: unknown, auth: SessionAccess | null, owner: string,
  method: Method, signal: AbortSignal): Promise<PaperAccount | null> {
  const url = identityUrl(base).replace(/\/api\/me$/, '/api/paper-account')
  const session = await auth?.getSession()
  signal.throwIfAborted()
  const current = session?.data.session
  if (session?.error || !current || current.user.id !== owner || !current.access_token || current.access_token.length > 8185 || !/^[A-Za-z0-9._~+/-]+=*$/.test(current.access_token))
    throw new Rejected()
  const response = await fetch(url, { method, signal, credentials: 'omit', cache: 'no-store', redirect: 'error',
    headers: { Authorization: 'Bearer ' + current.access_token } })
  if (response.status === 401) throw new Rejected()
  if (response.status !== 200 || response.redirected) throw new Error()
  const { account } = await response.json()
  if (account === null && method === 'GET') return null
  if (account?.currency !== 'USD' || typeof account.cash !== 'string'
    || !/^(0|[1-9]\d{0,15})\.\d{2}$/.test(account.cash) || !timestamp(account.created_at)
    || account.opening_funding?.amount !== '100000.00' || !timestamp(account.opening_funding.created_at)) throw new Error()
  return account
}

export function paperController(run: (method: Method, signal: AbortSignal) => Promise<PaperAccount | null>,
  publish: (state: State) => void, deadline = 12000) {
  let pending: AbortController | null = null
  let disposed = false, canCreate = false
  async function execute(method: Method) {
    if (disposed || pending || (method === 'POST' && !canCreate)) return
    const controller = new AbortController()
    pending = controller
    canCreate = false
    publish({ status: method === 'GET' ? 'loading' : 'creating' })
    const interrupted = new Promise<never>((_, reject) =>
      controller.signal.addEventListener('abort', () => reject(new Error()), { once: true }))
    const timer = setTimeout(() => controller.abort(), deadline)
    try {
      const account = await Promise.race([run(method, controller.signal), interrupted])
      if (disposed) return
      if (!account && method === 'POST') throw new Error()
      canCreate = account === null
      publish(account ? { status: 'ready', account } : { status: 'absent' })
    } catch (error) {
      if (!disposed) publish({ status: 'error', message: error instanceof Rejected
        ? 'Your session was not accepted. Log in again and refresh.'
        : method === 'POST' ? 'Creation could have completed. Refresh to check before trying again.'
        : 'Could not load your paper account. Refresh to try again.' })
    } finally {
      clearTimeout(timer)
      pending = null
    }
  }
  return { refresh: () => execute('GET'), create: () => execute('POST'),
    dispose() { disposed = true; pending?.abort(); publish({ status: 'cleared' }) } }
}
export type PaperState = State
