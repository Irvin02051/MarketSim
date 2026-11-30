import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createDiscoveredSave } from '../src/lib/discoveredSave.ts'
import { requestWatchlist, createWatchlist, WatchlistError } from '../src/lib/watchlist.ts'
const user = '11111111-1111-4111-8111-111111111111'
const sdk = () => ({ getSession: async () => ({ data: { session: { user: { id: user }, access_token: 'SYNTHETIC' } }, error: null }),
  onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }) })
const row = symbol => ({ symbol, created_at: '2026-01-01T00:00:00Z' })
test('discovered save sends exact reference, reacquires session, safely removes punctuation', async t => {
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    requests.push({ url, options })
    return options.method === 'POST' ? Response.json(row('NEW/A'), { status: 201 }) : new Response(null, { status: 204 })
  })
  const auth = sdk(); let sessions = 0; const original = auth.getSession
  auth.getSession = () => { sessions++; return original() }
  const request = op => requestWatchlist('http://localhost:8000', auth, user, op, new AbortController().signal)
  await request({ method: 'POST', symbol: 'NEW/A', selection_ref: 'a'.repeat(32) })
  await request({ method: 'DELETE', symbol: 'NEW/A' })
  assert.equal(sessions, 2)
  assert.equal(new URL(requests[0].url).pathname, '/api/watchlist/discovered')
  assert.deepEqual(JSON.parse(requests[0].options.body), { symbol: 'NEW/A', selection_ref: 'a'.repeat(32) })
  assert.equal(new URL(requests[1].url).searchParams.get('symbol'), 'NEW/A')
})
test('pagination validates continuation, merges pages and refresh replaces results', async t => {
  const first = Array.from({ length: 100 }, (_, i) => row('S' + String(i).padStart(3, '0')))
  t.mock.method(globalThis, 'fetch', async url => Response.json(new URL(url).search
    ? { items: [row('Z/A')], next_cursor: null } : { items: first, next_cursor: 'S099' }))
  let state
  const controller = createWatchlist((op, signal) => requestWatchlist('http://localhost:8000', sdk(), user, op, signal), next => { state = next })
  await controller.execute({ method: 'GET' })
  assert.equal(state.items.length, 100); assert.equal(state.nextCursor, 'S099')
  await controller.execute({ method: 'GET', cursor: state.nextCursor })
  assert.equal(state.items.length, 101); assert.equal(state.nextCursor, null)
  await controller.execute({ method: 'GET' }); assert.equal(state.items.length, 100)
  await assert.rejects(requestWatchlist('http://localhost:8000', sdk(), user, { method: 'GET', cursor: 'bad,filter' }, new AbortController().signal), { code: 'invalid' })
})
test('save is explicit, duplicate gated, disposal ignores late results; uncertain writes block retry', async () => {
  let calls = 0, finish, signal; const states = []
  const control = createDiscoveredSave(s => { calls++; signal = s; return new Promise(resolve => { finish = resolve }) }, s => states.push(s))
  assert.equal(calls, 0)
  const pending = control.save(); await control.save(); assert.equal(calls, 1)
  control.dispose(); assert.equal(signal.aborted, true); finish(); await pending
  assert.deepEqual(states, [{ phase: 'saving' }])
  const uncertain = createDiscoveredSave(async () => { calls++; throw new WatchlistError('timeout', true) }, s => states.push(s))
  await uncertain.save(); await uncertain.save()
  assert.equal(calls, 2); assert.equal(states.at(-1).phase, 'uncertain')
})
test('malformed continuation and unsafe ticker cursors are rejected', async t => {
  for (const next_cursor of [undefined, '', 'bad,filter', 'A' + String.fromCharCode(10), 1, 'OTHER']) {
    t.mock.method(globalThis, 'fetch', async () => Response.json({ items: [row('A')], next_cursor }))
    await assert.rejects(requestWatchlist('http://localhost:8000', sdk(), user, { method: 'GET' }, new AbortController().signal), { code: 'malformed' })
    t.mock.restoreAll()
  }
  t.mock.method(globalThis, 'fetch', () => assert.fail('Invalid cursor must never fetch'))
  await assert.rejects(requestWatchlist('http://localhost:8000', sdk(), user, { method: 'GET', cursor: 'A' + String.fromCharCode(10) }, new AbortController().signal), { code: 'invalid' })
})
test('account changes cancel a discovered write before session lookup can send it', async t => {
  let resolve, callback
  const auth = { getSession: () => new Promise(r => { resolve = r }),
    onAuthStateChange: cb => { callback = cb; return { data: { subscription: { unsubscribe() {} } } } } }
  t.mock.method(globalThis, 'fetch', () => assert.fail('No old-account write'))
  const work = requestWatchlist('http://localhost:8000', auth, user,
    { method: 'POST', symbol: 'NEW/A', selection_ref: 'a'.repeat(32) }, new AbortController().signal)
  callback('SIGNED_IN', { user: { id: 'other' } })
  await assert.rejects(work, { name: 'AbortError' })
  resolve(await sdk().getSession())
  await new Promise(r => setImmediate(r))
})
test('uncertain mutation cannot be cleared by loading another page', async () => {
  let calls = 0, state
  const controller = createWatchlist(async op => {
    calls++
    if (op.method !== 'GET') throw new WatchlistError('network', true)
    return { items: [row('A')], next_cursor: 'A' }
  }, s => { state = s })
  await controller.execute({ method: 'GET' })
  await controller.execute({ method: 'DELETE', symbol: 'A' })
  await controller.execute({ method: 'GET', cursor: 'A' })
  assert.equal(calls, 2); assert.equal(state.needsRefresh, true)
  await controller.execute({ method: 'GET' }); assert.equal(state.needsRefresh, false)
})
test('static discovery save states are accessible and never write during rendering', async () => {
  const { readFileSync } = await import('node:fs')
  const { createRequire } = await import('node:module')
  const { runInNewContext } = await import('node:vm')
  const { createElement } = await import('react')
  const { renderToStaticMarkup } = await import('react-dom/server')
  const { default: ts } = await import('typescript')
  const require = createRequire(import.meta.url)
  const code = ts.transpileModule(readFileSync(new URL('../src/components/DiscoveredWatchlistSave.tsx', import.meta.url), 'utf8'),
    { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText.replaceAll('import.meta.env', '__env')
  for (const status of ['loading', 'unavailable', 'signed_out', 'signed_in']) {
    const exports = {}
    runInNewContext(code, { exports, __env: {}, require: name => {
      if (name === '../auth/authContext') return { useAuth: () => ({ status, user: { id: user } }) }
      if (name === '../lib/auth') return { getBrowserAuthClient: () => assert.fail('No session lookup on static render') }
      if (name === '../lib/watchlist') return { messages: {}, requestWatchlist: () => assert.fail('No write on render') }
      if (name === '../lib/discoveredSave') return { createDiscoveredSave }
      if (name === 'react-router-dom') return { Link: ({ children, to }) => createElement('a', { href: to }, children) }
      return require(name)
    } })
    const html = renderToStaticMarkup(createElement(exports.default, { reference: 'a'.repeat(32), symbol: 'NEW/A' }))
    if (status === 'signed_in') { assert.match(html, /Add to my watchlist/); assert.match(html, /No save request sent/); assert.match(html, /role="status"/) }
    else if (status === 'signed_out') { assert.match(html, /href="\/login"/); assert.match(html, /No save will resume automatically/) }
    else assert.match(html, /role="status"/)
  }
})
