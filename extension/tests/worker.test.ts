import { describe, expect, it, beforeAll } from 'vitest'

const out: any[] = []
beforeAll(async () => {
  const g = globalThis as any
  g.self = g
  g.postMessage = (m: unknown) => out.push(m)
  await import('../src/worker/engine.worker')
})
const send = (m: unknown) => (globalThis as any).onmessage({ data: m })
const wait = async (pred: () => boolean, ms = 3000) => { const t = Date.now(); while (!pred() && Date.now() - t < ms) await new Promise((r) => setTimeout(r, 5)); }
const input = { hand: [10, 6], up: 10, counts10: [32, 32, 32, 32, 32, 32, 32, 32, 32, 128], shoeId: 'x', roundId: 1, stateVersion: 7, tc: 0, first: true, canDouble: true, canSplit: false, canSurrender: false, shoeReliability: 'VALIDATED' }

describe('compute worker', () => {
  it('answers a job whose version is current', async () => {
    out.length = 0
    send({ kind: 'version', version: 7 })
    send({ kind: 'decide', id: 1, version: 7, profile: '8D-S17-DAS-3:2', input, budgetMs: 100 })
    send({ kind: 'sidebets', id: 2, version: 7, counts: new Int16Array(52).fill(8) })
    await wait(() => out.filter((m) => m.id === 1 || m.id === 2).length === 2)
    const d = out.find((m) => m.id === 1), s = out.find((m) => m.id === 2)
    expect(d.kind).toBe('decision'); expect(d.result.evs.length).toBeGreaterThan(1)
    expect(s.kind).toBe('sidebets'); expect(s.t3.houseEdge).toBeCloseTo(0.037, 3)
  })
  it('abandons a job whose version became obsolete (new card arrived)', async () => {
    out.length = 0
    send({ kind: 'version', version: 8 })
    send({ kind: 'decide', id: 3, version: 8, profile: '8D-S17-DAS-3:2', input, budgetMs: 100 })
    send({ kind: 'version', version: 9 })           // newer state arrives before the job starts
    await wait(() => out.some((m) => m.id === 3))
    expect(out.find((m) => m.id === 3).kind).toBe('cancelled')
  })
})
