import { savedSymbol } from './watchlist.ts'

export type Selection = { selection_ref: string; symbol: string }
export type Draft = Selection & { side: 'buy' | 'sell'; quantity: number }
type Terms = Omit<Draft, 'selection_ref'> & {
  preview_id: string; unit_price: string; total: string; fees: '0.00'; currency: 'USD'
  source: 'alpha_vantage'; data_kind: 'end_of_day'; trading_date: string; fetched_at: string
}
type Execution = { executed_at: string; cash_after: string }
export type Trade = Terms & Execution
export type Holding = { symbol: string; quantity: string; updated_at: string }
export type Order = Terms & {
  created_at: string; expires_at: string; region: 'United States'; instrument_type: 'Equity'
} & (({ status: 'executed' } & Execution) | {
  status: 'pending' | 'expired' | 'insufficient_cash' | 'insufficient_shares' | 'overflow'
  executed_at: null; cash_after: null
})
export type Ledger = 'holdings' | 'trades'
export type Page = { items: (Holding | Trade)[]; next_cursor: string | null }

export function uuid(v: unknown): v is string {
  return typeof v === 'string' && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(v)
}
function check(condition: unknown): asserts condition {
  if (!condition) throw new Error('Invalid paper trading response.')
}
function record(value: unknown, keys: string): asserts value is Record<string, unknown> {
  const fields = keys.split(' ')
  check(value && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value).length === fields.length && fields.every(k => Object.hasOwn(value, k)))
}
function money(value: unknown): value is string {
  return typeof value === 'string' && /^(0|[1-9]\d{0,15})\.\d{2}$/.test(value)
}
function day(value: unknown) {
  check(typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value) && !value.startsWith('0000'))
  const ms = Date.parse(value)
  check(Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 10) === value)
  return ms
}
// PostgreSQL can distinguish trades within the same millisecond.
function instant(value: unknown): bigint {
  check(typeof value === 'string')
  const match = /^(\d{4}-\d\d-\d\d)T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.(\d{1,6}))?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(value)
  check(match)
  day(match[1])
  return BigInt(Date.parse(value)) * 1000n + BigInt((match[2] ?? '').padEnd(6, '0').slice(3))
}
const ny = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
})
function marketDay(time: bigint) {
  const parts = ny.formatToParts(Number(time / 1000n))
  const field = (type: string) => parts.find(part => part.type === type)?.value
  return day([field('year'), field('month'), field('day')].join('-'))
}
const hour = 3600000000n
function checkAge(terms: Terms, at: bigint) {
  const fetched = instant(terms.fetched_at)
  const trading = day(terms.trading_date)
  check(fetched <= at && at < fetched + 6n * hour && trading <= marketDay(fetched)
    && marketDay(at) - trading <= 4 * 86400000)
}

const termsKeys = 'preview_id symbol side quantity unit_price total fees currency source data_kind trading_date fetched_at'
const orderKeys = termsKeys + ' created_at expires_at region instrument_type'
const executionKeys = ' executed_at cash_after'
function terms(row: Record<string, unknown>) {
  check(uuid(row.preview_id) && savedSymbol(row.symbol) && (row.side === 'buy' || row.side === 'sell')
    && typeof row.quantity === 'number' && Number.isInteger(row.quantity) && row.quantity >= 1 && row.quantity <= 10000
    && row.fees === '0.00' && row.currency === 'USD' && row.source === 'alpha_vantage' && row.data_kind === 'end_of_day'
    && typeof row.unit_price === 'string' && /^(0|[1-9]\d{0,11})\.\d{8}$/.test(row.unit_price)
    && money(row.total) && row.total !== '0.00')
  // Verify the backend total in integer hundred-millionths, without changing its display string.
  const gross = BigInt(row.unit_price.replace('.', '')) * BigInt(row.quantity)
  check((gross + 500000n) / 1000000n === BigInt(row.total.replace('.', '')))
}

export function parseOrder(value: unknown, expected: Draft | Order | string): Order {
  record(value, orderKeys + executionKeys + ' status')
  terms(value)
  check(value.region === 'United States' && value.instrument_type === 'Equity')
  const order = value as Order
  const created = instant(order.created_at), expires = instant(order.expires_at)
  checkAge(order, created)
  const fetchLimit = instant(order.fetched_at) + 6n * hour
  const marketLimit = day(order.trading_date) + 5 * 86400000
  check(expires > created && expires <= created + 120000000n && expires <= fetchLimit
    && marketDay(expires - 1n) < marketLimit
    && (expires === created + 120000000n || expires === fetchLimit || marketDay(expires) === marketLimit))
  if (order.status === 'executed') {
    const executed = instant(order.executed_at)
    check(created <= executed && executed < expires && money(order.cash_after))
  } else {
    check(['pending', 'expired', 'insufficient_cash', 'insufficient_shares', 'overflow'].includes(order.status)
      && order.executed_at === null && order.cash_after === null)
  }
  if (typeof expected === 'string') check(order.preview_id === expected)
  else if ('preview_id' in expected) {
    check(orderKeys.split(' ').every(key => value[key] === expected[key as keyof Order]))
  } else {
    check(order.status === 'pending' && order.symbol === expected.symbol
      && order.side === expected.side && order.quantity === expected.quantity)
  }
  return order
}

function tradePosition(cursor: string): [bigint, string] {
  const parts = cursor.split('|')
  check(parts.length === 2 && uuid(parts[1]) && /:\d\d(?:\.\d{6})?[+-]\d\d:\d\d$/.test(parts[0]))
  return [instant(parts[0]), parts[1]]
}
export function validateCursor(kind: Ledger, cursor: string) {
  if (kind === 'holdings') check(savedSymbol(cursor))
  else tradePosition(cursor)
}

export function parsePage(value: unknown, kind: Ledger, cursor?: string): Page {
  record(value, 'items next_cursor')
  const { items, next_cursor: next } = value
  check(Array.isArray(items) && items.length <= 25)
  const seen = new Set<string>()
  let previous = cursor
  if (previous !== undefined) validateCursor(kind, previous)
  for (const item of items as unknown[]) {
    if (kind === 'holdings') {
      record(item, 'symbol quantity updated_at')
      check(savedSymbol(item.symbol) && (!previous || previous < item.symbol) && typeof item.quantity === 'string'
        && /^[1-9]\d{0,18}$/.test(item.quantity) && BigInt(item.quantity) <= 9223372036854775807n)
      instant(item.updated_at)
      previous = item.symbol
    } else {
      record(item, termsKeys + executionKeys)
      terms(item)
      const trade = item as Trade
      const at = instant(trade.executed_at)
      checkAge(trade, at)
      check(money(trade.cash_after) && !seen.has(trade.preview_id))
      seen.add(trade.preview_id)
      if (previous) {
        const [time, id] = tradePosition(previous)
        check(at < time || (at === time && trade.preview_id < id))
      }
      // Python datetime.isoformat uses six fractional digits or none, and +00:00 for UTC.
      const stamp = trade.executed_at.replace(/Z$/, '+00:00')
        .replace(/\.(\d+)/, (_, fraction: string) => /^0+$/.test(fraction) ? '' : '.' + fraction.padEnd(6, '0'))
      previous = stamp + '|' + trade.preview_id
    }
  }
  check(next === null || (items.length === 25 && next === previous))
  return { items, next_cursor: next as string | null }
}
