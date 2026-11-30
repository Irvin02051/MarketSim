import { WatchlistError } from './watchlist.ts'
import type { Code } from './watchlist.ts'

export type SaveState = { phase: 'idle' | 'saving' | 'saved' | 'duplicate' | 'error' | 'uncertain'; code?: Code }
export function createDiscoveredSave(write: (signal: AbortSignal) => Promise<unknown>, publish: (state: SaveState) => void) {
  let pending: AbortController | null = null
  let disposed = false, blocked = false
  return {
    async save() {
      if (disposed || pending || blocked) return
      const current = new AbortController(); pending = current
      publish({ phase: 'saving' })
      try {
        await write(current.signal)
        if (!disposed && !current.signal.aborted) { blocked = true; publish({ phase: 'saved' }) }
      } catch (error) {
        if (disposed || current.signal.aborted) return
        const safe = error instanceof WatchlistError ? error : new WatchlistError('network', true)
        blocked = safe.uncertain || safe.code === 'duplicate' || safe.code === 'expired'
        publish({ phase: safe.uncertain ? 'uncertain' : safe.code === 'duplicate' ? 'duplicate' : 'error', code: safe.code })
      } finally { if (pending === current) pending = null }
    },
    dispose() { disposed = true; pending?.abort(); pending = null },
  }
}
