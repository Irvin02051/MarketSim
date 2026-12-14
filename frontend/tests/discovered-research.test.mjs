import assert from 'node:assert/strict'
import { test } from 'node:test'
import { selectedInput, parseSelectedResult, requestSelectedResearch, createSelectedResearch } from '../src/lib/discoveredResearch.ts'
// Self-authored synthetic prices, not provider captures.
const range = { start: '2026-10-01', end: '2026-10-30' }
function metrics(symbol = 'AAPL', empty = false) {
  const unavailable = (n, unit) => ({ status: 'unavailable', value: null, unit, window: null,
    observation_count: empty ? 0 : 2, required_observations: n, reason: `Requires ${n} observations.` })
  return { symbol, source: 'alpha_vantage', data_kind: 'end_of_day', adjustment_basis: 'unadjusted',
    currency: 'USD', interval: 'daily', requested_range: { ...range }, returned_range: empty ? null : { ...range },
    available_range: { ...range }, status: empty ? 'empty' : 'ok', coverage: 'within_snapshot_bounds',
    fetched_at: '2026-11-01T12:00:00+00:00', cache_hit: false, provider_timezone: 'US/Eastern',
    origin: 'backend', calculation_basis: 'raw_closing_prices', calendar_completeness: 'not_verified',
    corporate_actions_checked: false, observation_count: empty ? 0 : 2,
    raw_price_change: empty ? unavailable(2, 'percent') : { status: 'available', value: '1.123456', unit: 'percent',
      window: { ...range }, observation_count: 2, required_observations: 2, reason: null },
    raw_sma_20: unavailable(20, 'USD'), raw_sma_50: unavailable(50, 'USD'),
    raw_return_sample_stddev_20: unavailable(21, 'percent'), return_count: 0,
    source_limitations: ['Synthetic source limitation.'], calculation_limitations: ['Corporate actions unchecked.'] }
}

const reference = 'a'.repeat(32), symbol = 'New/A'
const question = 'Report raw change from 2026-10-01 to 2026-10-30.'
const request = selectedInput(reference, symbol, question)
function result() {
 return { symbol, plan: { status:'planned', reason:'ready', symbol, start_date:range.start, end_date:range.end,
 intents:[{kind:'report',metric:'raw_price_change'}]}, status:'answered',code:'answered',message:'Safe',
 evidence:[{id:'drh1',metrics:metrics(symbol)}], errors:[], findings:[{evidence_ids:['drh1'],metric:'raw_price_change',relation:'reported',statement:'Synthetic backend statement',statement_origin:'backend'}],
 model_calls:1,history_retrievals:1,omitted:[],limitations:['Synthetic limitation'] }
}
test('exact selected symbol, values and evidence binding; rejects altered contracts', () => {
 assert.equal(parseSelectedResult(result(),request).evidence[0].metrics.raw_price_change.value,'1.123456')
 for(const mutate of [r=>r.symbol='IBM',r=>r.plan.symbol='NEW/A',r=>r.plan.start_date='2026-10-02',r=>r.plan.intents[0].kind='compare',r=>r.findings[0].evidence_ids=['rh1'],r=>r.evidence[0].metrics.source='demo',r=>r.model_calls=2,r=>r.extra='SECRET',r=>r.code='model_refusal',r=>r.plan.intents.push({kind:'report',metric:'raw_sma_20'})]) {
 const r=result();mutate(r);assert.throws(()=>parseSelectedResult(r,request))
 }
 for(const q of ['no dates','2026-10-30 to 2026-10-01','2026-01-01 to 2026-12-01','{"price":99}']) assert.throws(()=>selectedInput(reference,symbol,q))
})
test('unavailable metrics and clarification preserve safe outcomes', () => {
 const r=result();r.evidence[0].metrics=metrics(symbol,true);r.findings=[];r.status=r.code='unavailable';r.omitted=['Insufficient observations']
 assert.equal(parseSelectedResult(r,request).evidence[0].metrics.raw_price_change.value,null)
 const c=result();c.plan={status:'clarification',reason:'selection_mismatch',symbol:null,start_date:null,end_date:null,intents:[]};c.status='clarification';c.code='selection_mismatch';c.history_retrievals=0;c.evidence=[];c.findings=[]
 assert.equal(parseSelectedResult(c,request).status,'clarification')
})
test('explicit request, safe failures, cancellation and timeout including body read', async t => {
 const calls=[]
 t.mock.method(globalThis,'fetch',async (url,options)=>{calls.push({url,options});return Response.json(result())})
 await requestSelectedResearch('http://localhost:8000',request,new AbortController().signal)
 assert.deepEqual(JSON.parse(calls[0].options.body),request)
 assert.equal(calls[0].options.credentials,'omit');assert.equal(calls[0].options.redirect,'error');assert.equal(calls[0].options.cache,'no-store')
 for(const status of [409,422,429,503,500]) {
 globalThis.fetch=async()=>new Response('SECRET',{status})
 await assert.rejects(requestSelectedResearch('http://localhost:8000',request,new AbortController().signal),e=>!e.message.includes('SECRET'))
 }
 globalThis.fetch=async()=>({status:200,json:()=>new Promise(()=>{})})
 await assert.rejects(requestSelectedResearch('http://localhost:8000',request,new AbortController().signal,5),/timed out/)
 const cancel=new AbortController();cancel.abort()
 await assert.rejects(requestSelectedResearch('http://localhost:8000',request,cancel.signal))
})
test('controller never auto-submits, gates duplicates and ignores disposed results', async () => {
 let calls=0,resolve,signal;const states=[]
 const controller=createSelectedResearch(reference,symbol,s=>states.push(s),async (_b,_r,s)=>{calls++;signal=s;return new Promise(r=>resolve=r)})
 assert.equal(calls,0)
 const work=controller.submit('http://localhost:8000',question)
 await controller.submit('http://localhost:8000',question);assert.equal(calls,1)
 controller.dispose();assert.equal(signal.aborted,true);resolve(result());await work
 assert.deepEqual(states,[{kind:'loading'}])
 await controller.submit('http://localhost:8000',question);assert.equal(calls,1)
})
test('static panel has selected identity, accessible form, evidence links and no render-time requests', async () => {
 const {readFileSync}=await import('node:fs'), {createRequire}=await import('node:module'), {runInNewContext}=await import('node:vm')
 const {createElement}=await import('react'),{renderToStaticMarkup}=await import('react-dom/server'),{default:ts}=await import('typescript')
 const require=createRequire(import.meta.url)
 const code=ts.transpileModule(readFileSync(new URL('../src/components/DiscoveredResearch.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText.replaceAll('import.meta.env','__env')
 const exports={}
 runInNewContext(code,{exports,__env:{},require:name=>{
 if(name==='react')return {...require('react'),useEffect:()=>{},useState:initial=>[initial===''?'':{kind:'result',result:result()},()=>{}]}
 if(name==='../lib/discoveredResearch')return {createSelectedResearch:()=>assert.fail('No render-time request')}
 if(name==='../lib/realResearch')return {metricLabels:{raw_price_change:'Raw price change'}}
 return require(name)
 }})
 const html=renderToStaticMarkup(createElement(exports.default,{reference,symbol,name:'<Synthetic>'}))
 assert.match(html,/&lt;Synthetic&gt;/);assert.match(html,/role="status"/);assert.match(html,/Research instruction for New\/A/)
 assert.match(html,/href="#/);assert.match(html,/1.123456/);assert.match(html,/Unadjusted|unadjusted/)
})

test('disposed failure cannot overwrite a new selection controller', async () => {
 let rejectOld; const oldStates=[], newStates=[]
 const old=createSelectedResearch(reference,symbol,s=>oldStates.push(s),()=>new Promise((_,reject)=>rejectOld=reject))
 const pending=old.submit('http://localhost:8000',question)
 old.dispose()
 const fresh=createSelectedResearch(reference,symbol,s=>newStates.push(s),async()=>result())
 await fresh.submit('http://localhost:8000',question)
 rejectOld(new Error('SECRET')); await pending
 assert.deepEqual(oldStates,[{kind:'loading'}])
 assert.equal(newStates.at(-1).kind,'result')
 fresh.dispose()
})
