import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import { MemoryRouter } from 'react-router-dom'
import { AuthContext } from '../src/auth/authContext'
import PaperOrders from '../src/components/PaperOrders'
import PaperTradingPage from '../src/pages/PaperTradingPage'
import '../src/index.css'
import '../src/styles/StockSearchPage.css'

const root = createRoot(document.querySelector('main'))
const id = '11111111-1111-4111-8111-111111111111'
const ticket = '22222222-2222-4222-8222-222222222222'
const selection = { symbol: 'Ab/C', selection_ref: 'a'.repeat(32) }
const now = Date.parse('2026-12-18T18:00:00Z')
Date.now = () => now
const terms = {
  preview_id: ticket, symbol: selection.symbol, side: 'buy', quantity: 1,
  unit_price: '2.00500000', total: '2.01', fees: '0.00', currency: 'USD', source: 'alpha_vantage',
  data_kind: 'end_of_day', instrument_type: 'Equity', region: 'United States',
  trading_date: '2026-12-17', fetched_at: '2026-12-18T17:00:00Z', created_at: '2026-12-18T18:00:00Z',
  expires_at: '2026-12-18T18:02:00Z', executed_at: null, cash_after: null, status: 'pending',
}
let owner = id
let emptyAccount = false
const calls = []
window.mockAuth = {
  getSession: async () => ({ data: { session: { user: { id: owner }, access_token: 'synthetic' } } }),
  onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }),
}
window.fetch = async (url, options) => {
  const path = new URL(url).pathname
  calls.push([path, options.method])
  if (path === '/api/paper-account' && emptyAccount) return Response.json({ account: null })
  if (path === '/api/paper-orders/preview') return Response.json(terms)
  if (path.endsWith('/confirm')) throw new Error('synthetic response loss')
  if (path === '/api/paper-orders/' + ticket) return Response.json({ ...terms,
    status: 'executed', executed_at: '2026-12-18T18:00:05Z', cash_after: '99997.99' })
  return new Response(null, { status: 503 })
}

const button = label => [...document.querySelectorAll('button')].find(b => b.textContent === label)
const pause = () => new Promise(resolve => setTimeout(resolve, 40))
function check(condition, message) {
  if (!condition) throw new Error(message)
}
function render(stock, page = false) {
  flushSync(() => root.render(<MemoryRouter><AuthContext.Provider value={{ status: 'signed_in', user: { id: owner } }}>
    {page ? <PaperTradingPage /> : <div className="stock-search"><PaperOrders selection={stock} /></div>}
  </AuthContext.Provider></MemoryRouter>))
}
async function run() {
  window.paperTradingFlag = 'true'
  render(selection)
  await pause()
  check(calls.length === 0, 'selection sent a request')
  const preview = button('Preview simulated order')
  preview.click()
  preview.click()
  await pause()
  check(calls.length === 1 && button('Confirm simulated buy'), 'preview gate')
  const side = document.querySelector('select')
  side.value = 'sell'
  side.dispatchEvent(new Event('change', { bubbles: true }))
  await pause()
  check(!button('Confirm simulated buy') && calls.length === 1, 'edited preview still active')
  side.value = 'buy'
  side.dispatchEvent(new Event('change', { bubbles: true }))
  await pause()
  button('Preview simulated order').click()
  await pause()
  const confirm = button('Confirm simulated buy')
  confirm.click()
  confirm.click()
  await pause()
  check(button('Check order status') && calls.length === 3, 'missing reconciliation')
  render({ ...selection, symbol: 'Other' })
  check(button('Check order status') && !button('Preview simulated order'), 'selection change')
  owner = ticket
  render(selection)
  check(!button('Check order status'), 'foreign user saw pending order')
  owner = id
  render(null, true)
  await pause()
  check(!calls.some(([path]) => path.endsWith(ticket)), 'automatic status request')
  button('Check order status').click()
  await pause()
  const text = document.body.innerText
  check(text.includes('Simulated order executed') && text.includes('99997.99 USD')
    && text.includes('2.00500000 USD') && text.includes('need refreshing'), 'receipt after failed refresh')
  for (const path of ['/api/paper-account','/api/paper-holdings','/api/paper-trades']) {
    check(calls.filter(([p,m]) => p === path && m === 'GET').length === 2, path)
  }
  check(calls.length === 10, 'unexpected requests')
  emptyAccount = true
  button('Refresh account').click()
  await pause()
  const refreshed = document.body.innerText
  check(!button('Create paper-trading account') && refreshed.includes('Refresh to verify your cash balance')
    && refreshed.includes('Simulated order executed') && refreshed.includes(ticket) && refreshed.includes('99997.99 USD'),
  'missing account replaced receipt or offered creation')
  check(document.documentElement.scrollWidth <= innerWidth, 'narrow layout overflow')

  // An empty account for a different user must still allow explicit creation with trading off.
  owner = ticket
  delete window.paperTradingFlag
  render(null, true)
  await pause()
  check(button('Create paper-trading account') && !document.body.innerText.includes('99997.99 USD')
    && !button('Refresh holdings'), 'cash-only account page')
  check(calls.length === 12 && calls.slice(-2).every(([path, method]) =>
    path === '/api/paper-account' && method === 'GET'), 'unexpected activity on account reads')
  document.body.dataset.result = 'pass'
}
run().catch(error => { document.body.dataset.result = 'failed ' + error.message })
