/** IndexedDB persistence (best effort): the app works without it. */
import type { BJEvent } from '../core/tracker'
import type { Settings } from './store'

export interface Saved { settings: Settings; journal: BJEvent[]; bankroll: number; savedAt: number }
const DB = 'bjlab', STORE = 'session', ARCHIVE = 'archive', KEY = 'current'

function open(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 2)
    r.onupgradeneeded = () => {
      if (!r.result.objectStoreNames.contains(STORE)) r.result.createObjectStore(STORE)
      if (!r.result.objectStoreNames.contains(ARCHIVE)) r.result.createObjectStore(ARCHIVE, { autoIncrement: true })
    }
    r.onsuccess = () => res(r.result)
    r.onerror = () => rej(r.error)
  })
}
export async function saveSession(s: Saved): Promise<void> {
  const db = await open()
  await new Promise<void>((res, rej) => { const tx = db.transaction(STORE, 'readwrite'); tx.objectStore(STORE).put(JSON.parse(JSON.stringify(s)), KEY); tx.oncomplete = () => res(); tx.onerror = () => rej(tx.error) })
  db.close()
}
export async function loadSession(): Promise<Saved | null> {
  const db = await open()
  const v = await new Promise<Saved | null>((res, rej) => { const q = db.transaction(STORE).objectStore(STORE).get(KEY); q.onsuccess = () => res((q.result as Saved) ?? null); q.onerror = () => rej(q.error) })
  db.close(); return v
}
export async function clearSession(): Promise<void> {
  try { const db = await open(); await new Promise<void>((res) => { const tx = db.transaction([STORE, ARCHIVE], 'readwrite'); tx.objectStore(STORE).delete(KEY); tx.objectStore(ARCHIVE).clear(); tx.oncomplete = () => res() }); db.close() } catch { /* ignore */ }
}

/** Older journal events dropped from memory by tracker.compact() are kept here, so the full session stays exportable. */
export async function appendArchive(events: BJEvent[]): Promise<void> {
  const db = await open()
  await new Promise<void>((res, rej) => { const tx = db.transaction(ARCHIVE, 'readwrite'); tx.objectStore(ARCHIVE).add(JSON.parse(JSON.stringify(events))); tx.oncomplete = () => res(); tx.onerror = () => rej(tx.error) })
  db.close()
}
export async function loadArchive(): Promise<BJEvent[]> {
  const db = await open()
  const chunks = await new Promise<BJEvent[][]>((res, rej) => { const q = db.transaction(ARCHIVE).objectStore(ARCHIVE).getAll(); q.onsuccess = () => res(q.result as BJEvent[][]); q.onerror = () => rej(q.error) })
  db.close(); return chunks.flat()
}
