import assert from 'node:assert/strict'
import { test } from 'node:test'
import { paperController, requestPaperAccount } from '../src/lib/paperAccount.ts'

const created_at = '2026-12-17T12:00:00Z'
const account = { cash: '100000.00', currency: 'USD', created_at,
  opening_funding: { amount: '100000.00', created_at } }

test('only explicit creation after an empty read, duplicate clicks locked, refresh only reads', async () => {
  const methods = [], states = []
  const control = paperController(async method => {
    methods.push(method)
    return methods.length === 1 ? null : account
  }, state => states.push(state))
  await control.create()
  assert.deepEqual(methods, [])
  await control.refresh()
  assert.equal(states.at(-1).status, 'absent')
  await Promise.all([control.create(), control.create()])
  await control.refresh()
  await control.create()
  assert.deepEqual(methods, ['GET', 'POST', 'GET'])
  assert.equal(states.at(-1).account.cash, '100000.00')
})

test('uncertain write blocks creation until reconciliation', async () => {
  const methods = [], states = []
  const control = paperController(async method => {
    methods.push(method)
    if (method === 'POST') return new Promise(() => {})
    return methods.length === 1 ? null : account
  }, s => states.push(s), 10)
  await control.refresh()
  await control.create()
  assert.match(states.at(-1).message, /Refresh/)
  await control.create()
  await control.refresh()
  assert.deepEqual(methods, ['GET', 'POST', 'GET'])
  assert.equal(states.at(-1).status, 'ready')
})

test('account disposal clears data and ignores late results', async () => {
  let finish, signal
  const states = []
  const control = paperController(async (_, s) => {
    signal = s
    return new Promise(resolve => { finish = resolve })
  }, s => states.push(s))
  const pending = control.refresh()
  control.dispose()
  finish(account)
  await pending
  assert.ok(signal.aborted)
  assert.deepEqual(states, [{ status: 'loading' }, { status: 'cleared' }])
})

test('session rechecked before sending, exact cash strings and private request options', async t => {
  const auth = { getSession: async () => ({ data: { session: { user: { id: 'A' }, access_token: 'synthetic' } } }) }
  let cash = account.cash
  const fetchMock = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'http://localhost:8000/api/paper-account')
    assert.equal(options.credentials, 'omit')
    assert.equal(options.cache, 'no-store')
    assert.equal(options.redirect, 'error')
    assert.equal(options.headers.Authorization, 'Bearer synthetic')
    return Response.json({ account: { ...account, cash } })
  })
  const call = id => requestPaperAccount('http://localhost:8000', auth, id, 'POST', new AbortController().signal)
  await assert.rejects(call('B'))
  assert.equal(fetchMock.mock.callCount(), 0)
  assert.deepEqual(await call('A'), account)
  cash = 100000
  await assert.rejects(call('A'))
})
