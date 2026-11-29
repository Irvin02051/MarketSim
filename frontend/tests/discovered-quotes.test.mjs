import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { parseQuote, parseDiscoveredQuote, requestDiscoveredQuote, createQuoteRequest } from '../src/lib/quotes.ts'
// Self-authored synthetic quote, not provider observations.
const quote = { symbol: 'NEW.A', currency: 'USD', price: 10, high: 11, low: 9, change: 1, change_percent: 10,
  volume: 1, latest_trading_day: '2026-10-01', fetched_at: '2026-10-02T12:00:00Z',
  source: 'alpha_vantage', data_kind: 'end_of_day', cache_hit: false }
const original = global.fetch
afterEach(() => { global.fetch = original })
test('discovered identity/provenance validation preserves legacy allowlist', () => {
  assert.deepEqual(parseDiscoveredQuote(quote, 'NEW.A'), quote)
  assert.throws(() => parseQuote(quote, 'NEW.A'))
  for (const change of [{ symbol: 'OTHER' }, { source: 'demo', data_kind: 'fictional' },
    { currency: 'EUR' }, { volume: true }, { price: Infinity }])
    assert.throws(() => parseDiscoveredQuote({ ...quote, ...change }, 'NEW.A'))
})
test('request binds selection, never sends credentials and safely handles expiry', async () => {
  const ref = 'a'.repeat(32)
  global.fetch = async (href, options) => {
    const url = new URL(href)
    assert.equal(url.pathname, '/api/stocks/discovered/quote')
    assert.deepEqual(Object.fromEntries(url.searchParams), { selection_ref: ref, symbol: 'NEW.A' })
    assert.equal(options.credentials, 'omit'); assert.equal(options.cache, 'no-store'); assert.equal(options.redirect, 'error')
    return new Response(JSON.stringify(quote))
  }
  assert.deepEqual(await requestDiscoveredQuote('http://127.0.0.1:8000', ref, 'NEW.A', new AbortController().signal), quote)
  global.fetch = async () => new Response('sentinel private body', { status: 409 })
  await assert.rejects(requestDiscoveredQuote('http://127.0.0.1:8000', ref, 'NEW.A', new AbortController().signal),
    error => error.code === 'expired' && !error.message.includes('sentinel'))
})
test('controller is explicit-only, gates duplicates, clears on refresh and ignores disposed completion', async () => {
  let finish, calls = 0, signal
  const states = []
  const control = createQuoteRequest(s => { calls++; signal = s; return new Promise(resolve => { finish = resolve }) }, s => states.push(s))
  assert.equal(calls, 0)
  const work = control.refresh(); await control.refresh()
  assert.equal(calls, 1); assert.deepEqual(states, [{ status: 'loading' }])
  control.dispose(); assert.equal(signal.aborted, true)
  finish(quote); await work
  assert.deepEqual(states, [{ status: 'loading' }])
})
