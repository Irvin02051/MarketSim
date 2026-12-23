import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseOrder, parsePage } from '../src/lib/paperOrderData.ts'
import { paperClient, shares, orderController, ledgerController } from '../src/lib/paperOrders.ts'

const owner = '11111111-1111-4111-8111-111111111111'
const id = '22222222-2222-4222-8222-222222222222'
const base = 'http://localhost:8000'
const draft = { symbol: 'Ab/C', selection_ref: 'a'.repeat(32), side: 'buy', quantity: 3 }
const clock = Date.parse('2026-12-18T16:00:00Z')
const preview = {
  symbol: draft.symbol, side: 'buy', quantity: 3, preview_id: id, currency: 'USD',
  fees: '0.00', unit_price: '1.00500000', total: '3.02', status: 'pending',
  trading_date: '2026-12-17', fetched_at: '2026-12-18T15:59:00.999999Z',
  source: 'alpha_vantage', data_kind: 'end_of_day', instrument_type: 'Equity', region: 'United States',
  created_at: '2026-12-18T16:00:00Z', expires_at: '2026-12-18T16:02:00Z',
  cash_after: null, executed_at: null,
}
const receipt = { ...preview, status: 'executed', cash_after: '99996.98', executed_at: '2026-12-18T16:00:10.123456Z' }
function store() {
  const map = new Map()
  return { map, getItem: k => map.get(k) ?? null, setItem: (k, v) => map.set(k, v), removeItem: k => map.delete(k) }
}
function session(user = owner) {
  return { data: { session: { user: { id: user }, access_token: 'synthetic' } }, error: null }
}
function setup(t, responses) {
  t.mock.method(Date, 'now', () => clock)
  const auth = { getSession: t.mock.fn(async () => session()) }
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    requests.push({ url, ...options })
    const next = responses.shift()
    if (typeof next === 'function') return next(options)
    if (typeof next === 'number') return Response.json({ detail: 'SENTINEL' }, { status: next })
    return Response.json(next)
  })
  const storage = store()
  const attach = (user = owner) => {
    let last
    const control = orderController(paperClient(base, auth, user), user, state => { last = state }, () => storage)
    return { control, state: () => last }
  }
  return { ...attach(), auth, requests, storage, attach }
}

test('whole shares only, exact decimal arithmetic and strict bound terms', () => {
  assert.equal(shares('10000'), 10000)
  for (const text of ['10001', '1.5', '0', '-1', '1e2', ' 1', '', '01', '+3']) assert.equal(shares(text), null)
  assert.equal(parseOrder(preview, draft).unit_price, '1.00500000')
  assert.deepEqual(parseOrder(receipt, preview), receipt)
  const huge = { ...preview, unit_price: '987654321012.12345678', total: '2962962963036.37' }
  assert.equal(parseOrder(huge, draft).total, huge.total)
  for (const change of [
    { symbol: 'AB/C' }, { side: 'sell' }, { quantity: 1, total: '1.01' }, { quantity: true },
    { total: '3.01' }, { fees: '0.01' }, { total: 3.02 }, { unit_price: '1.005' }, { unit_price: 1.005 },
    { source: 'demo' }, { currency: 'CAD' }, { data_kind: 'live' }, { region: 'US' }, { instrument_type: 'ETF' },
    { preview_id: 'foo' }, { owner }, { trading_date: '2026-02-30' }, { trading_date: '2026-12-13' },
    { created_at: 'invalid' }, { fetched_at: '2026-12-18T10:00:00Z' }, { expires_at: '2026-12-18T16:04:00Z' },
    { status: 'executed' }, { status: 'cancelled' }, { cash_after: '0.00' },
  ]) assert.throws(() => parseOrder({ ...preview, ...change }, draft))
  assert.throws(() => parseOrder(receipt, draft))
  for (const change of [{ preview_id: owner }, { cash_after: 1 }, { cash_after: '-1.00' }, { executed_at: preview.expires_at },
  { unit_price: '2.00000000', total: '6.00' }]) assert.throws(() => parseOrder({ ...receipt, ...change }, preview))
})

test('expiry also respects the quote age and New York midnight cutoff', () => {
  const short = { ...preview, fetched_at: '2026-12-18T10:00:30Z', expires_at: '2026-12-18T16:00:30Z' }
  assert.deepEqual(parseOrder(short, draft), short)
  const midnight = {
    ...preview, trading_date: '2026-12-14', created_at: '2026-12-19T04:59:30Z',
    fetched_at: '2026-12-19T04:50:00Z', expires_at: '2026-12-19T05:00:00Z'
  }
  assert.deepEqual(parseOrder(midnight, draft), midnight)
  assert.throws(() => parseOrder({ ...midnight, expires_at: '2026-12-19T05:01:30Z' }, draft))
})

test('explicit preview and empty confirmation only, single dispatch, rechecked session, no provider requests', async t => {
  const { control, state, requests, auth, storage } = setup(t, [preview, receipt])
  control.edit()
  assert.equal(requests.length, 0)
  await Promise.all([control.preview(draft), control.preview(draft)])
  assert.equal(state().phase, 'review')
  assert.equal(requests.length, 1)
  assert.deepEqual(JSON.parse(requests[0].body), draft)
  await Promise.all([control.confirm(), control.confirm()])
  assert.equal(state().phase, 'complete')
  assert.deepEqual(state().order, receipt)
  assert.equal(auth.getSession.mock.callCount(), 2)
  assert.deepEqual(requests.map(r => r.url), [base + '/api/paper-orders/preview', base + '/api/paper-orders/' + id + '/confirm'])
  assert.equal(requests[1].body, undefined)
  assert.equal(storage.map.size, 0)
  for (const r of requests) {
    assert.equal(r.method, 'POST')
    assert.equal(r.headers.Authorization, 'Bearer synthetic')
    assert.equal(r.credentials, 'omit')
    assert.equal(r.cache, 'no-store')
    assert.equal(r.redirect, 'error')
  }
})

test('a missing account or stale discovery reference never substitutes a quote or submits a confirmation', async t => {
  const { control, requests, state } = setup(t, [
    () => Response.json({ detail: 'Create a paper account first.' }, { status: 409 }), 409,
  ])
  await control.preview({ ...draft, selection_ref: '' })
  assert.equal(requests.length, 0)
  await control.preview(draft)
  assert.match(state().message, /Create a paper account/)
  await control.preview(draft)
  assert.match(state().message, /Search and select/)
  await control.confirm()
  assert.deepEqual(requests.map(r => r.url), Array(2).fill(base + '/api/paper-orders/preview'))
})

test('expiry during confirmation session lookup blocks dispatch before storing a reference', async t => {
  const { control, auth, storage, state, requests } = setup(t, [preview])
  await control.preview(draft)
  auth.getSession.mock.mockImplementationOnce(async () => {
    Date.now.mock.mockImplementation(() => Date.parse(preview.expires_at))
    return session()
  })
  await control.confirm()
  assert.match(state().message, /expired/)
  assert.equal(storage.map.size, 0)
  assert.equal(requests.length, 1)
})

test('editing cancels preview, stale completion and expired confirmation cannot write', async t => {
  let resolve
  const waiting = new Promise(r => { resolve = r })
  const { control, requests, state } = setup(t, [() => waiting, preview, preview])
  const work = control.preview(draft)
  await new Promise(r => setImmediate(r))
  control.edit()
  resolve(Response.json(preview))
  await work
  assert.equal(requests[0].signal.aborted, true)
  assert.equal(state().phase, 'idle')
  await control.preview(draft)
  control.edit()
  await control.confirm()
  await control.preview(draft)
  Date.now.mock.mockImplementation(() => clock + 120000)
  await control.confirm()
  assert.match(state().message, /expired/)
  assert.equal(requests.length, 3)
})

test('account mismatch or disposal during session lookup prevents dispatch', async t => {
  const { control, auth, requests, state } = setup(t, [preview, preview])
  await control.preview(draft)
  auth.getSession.mock.mockImplementationOnce(async () => session('different'))
  await control.confirm()
  assert.equal(requests.length, 1)
  assert.equal(state().phase, 'idle')
  await control.preview(draft)
  let resolve
  auth.getSession.mock.mockImplementationOnce(() => new Promise(r => { resolve = r }))
  const work = control.confirm()
  control.dispose()
  resolve(session())
  await work
  assert.equal(requests.length, 2)
})

test('uncertain confirmation survives selection change, unmount and reload, status is explicit and owner-bound', async t => {
  let resolve
  const waiting = new Promise(r => { resolve = r })
  const { control, requests, storage, attach } = setup(t, [preview, () => waiting, 404, 503, preview, { ...receipt, preview_id: owner }, receipt])
  await control.preview(draft)
  const work = control.confirm()
  await new Promise(r => setImmediate(r))
  assert.deepEqual([...storage.map.values()], [id])
  control.dispose()
  resolve(Response.json(receipt))
  await work
  assert.ok(requests[1].signal.aborted)
  // Even after local expiry, a missing, timed-out or pending status cannot settle the order.
  Date.now.mock.mockImplementation(() => Date.parse(preview.expires_at) + 1)
  assert.equal(attach('other').state().phase, 'idle')
  const next = attach()
  await next.control.preview(draft)
  await next.control.confirm()
  assert.equal(requests.length, 2)
  for (let i = 0; i < 4; i++) {
    await next.control.check()
    assert.equal(next.state().phase, 'uncertain')
    assert.doesNotMatch(next.state().message, /SENTINEL/)
    assert.equal(storage.map.size, 1)
  }
  await Promise.all([next.control.check(), next.control.check()])
  assert.deepEqual(next.state().order, receipt)
  assert.equal(storage.map.size, 0)
  assert.equal(requests.length, 7)
  assert.ok(requests.slice(2).every(r => r.method === 'GET' && r.url === base + '/api/paper-orders/' + id))
})

test('storage problems block dispatch, failed or contradictory confirmation keeps recovery reference', async t => {
  const { control, requests, storage, attach, state } = setup(t, [preview, preview, { ...receipt, side: 'sell' }, 503, { ...preview, status: 'insufficient_cash' }])
  await control.preview(draft)
  const setter = storage.setItem
  storage.setItem = () => { throw new Error() }
  await control.confirm()
  assert.equal(requests.length, 1)
  storage.setItem = setter
  await control.preview(draft)
  await control.confirm()
  assert.equal(state().phase, 'uncertain')
  await control.check()
  assert.equal(state().phase, 'uncertain')
  await control.check()
  assert.equal(state().order.status, 'insufficient_cash')
  assert.equal(storage.map.size, 0)
  storage.setItem('marketsim:paper-confirmation:' + owner, '../bad?token')
  const invalid = attach()
  assert.equal(invalid.state().phase, 'blocked')
  await invalid.control.check()
  assert.equal(requests.length, 5)
})

test('trade pagination binds cursor to exact microseconds, rejects duplicate and malformed rows', () => {
  const trade = { ...receipt }
  for (const key of ['created_at', 'expires_at', 'region', 'instrument_type', 'status']) delete trade[key]
  const items = Array.from({ length: 25 }, (_, i) => ({
    ...trade, preview_id: '11111111-1111-4111-8111-' + String(i).padStart(12, '0'),
    executed_at: '2026-12-18T16:00:10.' + String(123456 - i) + 'Z'
  }))
  const cursor = items.at(-1).executed_at.replace('Z', '+00:00') + '|' + items.at(-1).preview_id
  const page = { items, next_cursor: cursor }
  assert.equal(parsePage(page, 'trades').next_cursor, cursor)
  const shorter = [...items.slice(0, -1), { ...items.at(-1), executed_at: '2026-12-18T16:00:10.12Z' }]
  const canonical = '2026-12-18T16:00:10.120000+00:00|' + shorter.at(-1).preview_id
  assert.equal(parsePage({ items: shorter, next_cursor: canonical }, 'trades').next_cursor, canonical)
  assert.throws(() => parsePage(page, 'trades', cursor))
  assert.throws(() => parsePage({ ...page, next_cursor: 'forged' }, 'trades'))
  assert.throws(() => parsePage({ items: [trade, trade], next_cursor: null }, 'trades'))
  assert.throws(() => parsePage({ items: [receipt], next_cursor: null }, 'trades'))
})

test('a disposed ledger discards an outstanding read even if the transport completes', async t => {
  let resolve
  const waiting = new Promise(r => { resolve = r })
  const { auth, requests } = setup(t, [() => waiting])
  const states = []
  const ledger = ledgerController(paperClient(base, auth, owner), 'holdings', value => states.push(value))
  const read = ledger.refresh()
  await new Promise(r => setImmediate(r))
  ledger.dispose()
  resolve(Response.json({
    items: [{ symbol: draft.symbol, quantity: '3', updated_at: receipt.executed_at }], next_cursor: null,
  }))
  await read
  assert.equal(requests[0].signal.aborted, true)
  assert.equal(states.length, 1)
  assert.deepEqual(states[0].items, [])
})

test('ledger has explicit pagination, exact large holdings and safe refresh failure', async t => {
  const items = Array.from({ length: 25 }, (_, i) => ({ symbol: 'A/' + String(i).padStart(2, '0'), quantity: '9223372036854775807', updated_at: preview.created_at }))
  const first = { items, next_cursor: 'A/24' }
  const { auth, requests } = setup(t, [first, { items: [{ ...items[0], symbol: 'B' }], next_cursor: null }, 503])
  let list
  const ctl = ledgerController(paperClient(base, auth, owner), 'holdings', s => { list = s })
  await ctl.refresh()
  assert.equal(list.items.length, 25)
  assert.equal(list.items[0].quantity, items[0].quantity)
  await Promise.all([ctl.more(), ctl.more()])
  assert.equal(requests[1].url, base + '/api/paper-holdings?cursor=A%2F24')
  assert.equal(list.items.length, 26)
  await ctl.more()
  await ctl.refresh()
  assert.equal(list.failed, true)
  assert.equal(list.items.length, 26)
  assert.equal(requests.length, 3)
  for (const quantity of [1, '0', '1.5', '9223372036854775808']) {
    assert.throws(() => parsePage({ items: [{ ...items[0], quantity }], next_cursor: null }, 'holdings'))
  }
  assert.throws(() => parsePage({ ...first, items: items.slice(1) }, 'holdings'))
  assert.throws(() => parsePage({ items: items.reverse(), next_cursor: null }, 'holdings'))
})
