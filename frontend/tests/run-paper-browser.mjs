// Optional mounted smoke test using an installed Chrome and a self-contained local file.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { build } from 'vite'
import react from '@vitejs/plugin-react'

const chrome = process.argv[2] ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const [{ output }] = await build({
  configFile: false, envDir: false, publicDir: false,
  define: {
    'import.meta.env.VITE_API_BASE_URL': JSON.stringify('https://mock.invalid'),
    'import.meta.env.VITE_PAPER_TRADING_ENABLED': 'window.paperTradingFlag',
    'process.env.NODE_ENV': JSON.stringify('production'),
  },
  plugins: [react(), {
    name: 'synthetic-auth', enforce: 'pre',
    resolveId(id) { if (id === '../lib/auth') return '\0mock-auth' },
    load(id) { if (id === '\0mock-auth') return 'export function getBrowserAuthClient(){return {auth: window.mockAuth}}' },
  }],
  build: { write: false, lib: { entry: resolve('tests/paper-orders.browser.jsx'), formats: ['iife'], name: 'PaperTest' } },
})
const temp = mkdtempSync(join(tmpdir(), 'paper-test-'))
try {
  const file = join(temp, 'test.html')
  const bundle = output.find(entry => entry.type === 'chunk')
  if (!bundle.moduleIds.includes('\0mock-auth')) throw new Error('Missing auth stub')
  const js = bundle.code.replaceAll('</script', '<\\/script')
  const css = output.find(entry => entry.fileName.endsWith('.css')).source
  writeFileSync(file, '<!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'"><style>' + css + '</style><main></main><script>' + js + '</script>')
  const result = execFileSync(chrome, ['--headless', '--disable-gpu', '--log-level=3', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-sync', '--disable-extensions', '--host-resolver-rules=MAP * ~NOTFOUND',
    '--user-data-dir=' + join(temp,'profile'), '--window-size=390,844', '--virtual-time-budget=3000',
    '--dump-dom', pathToFileURL(file).href], { encoding: 'utf8', timeout: 30000, maxBuffer: 3000000 })
  const status = result.match(/<body data-result="([^"]+)"/)?.[1]
  if (status !== 'pass') throw new Error(status ?? 'Mounted test did not complete')
  console.log('Mounted paper order smoke test passed')
} finally {
  rmSync(temp, { recursive: true, force: true, maxRetries: 3 })
}
