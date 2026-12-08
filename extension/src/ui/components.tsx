import { useState, type ReactNode } from 'react'
import { cardStr, SUIT_COLOR } from '../core/cards'
import { handTotal } from '../sim/table'

export const ACTION_STYLE: Record<string, { bg: string; text: string; ring: string; label: string }> = {
  HIT: { bg: 'bg-orange-500/15', text: 'text-orange-400', ring: 'ring-orange-500', label: 'HIT' },
  STAND: { bg: 'bg-green-500/15', text: 'text-green-400', ring: 'ring-green-500', label: 'STAND' },
  DOUBLE: { bg: 'bg-blue-500/15', text: 'text-blue-400', ring: 'ring-blue-500', label: 'DOUBLE' },
  SPLIT: { bg: 'bg-purple-500/15', text: 'text-purple-400', ring: 'ring-purple-500', label: 'SPLIT' },
  SURRENDER: { bg: 'bg-red-500/15', text: 'text-red-400', ring: 'ring-red-500', label: 'SURRENDER' },
  INDETERMINATE: { bg: 'bg-zinc-500/15', text: 'text-zinc-400', ring: 'ring-zinc-500', label: 'INDETERMINATE' },
}
export const REL_STYLE: Record<string, string> = {
  VALIDATED: 'bg-emerald-600/25 text-emerald-300 ring-emerald-600', ESTIMATED: 'bg-sky-600/25 text-sky-300 ring-sky-600',
  DEGRADED: 'bg-amber-600/25 text-amber-300 ring-amber-600', INDETERMINATE: 'bg-zinc-600/30 text-zinc-300 ring-zinc-500', INVALID: 'bg-red-700/30 text-red-300 ring-red-600',
}

export const Chip = ({ children, cls = '', title }: { children: ReactNode; cls?: string; title?: string }) => (
  <span title={title} className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${cls}`}>{children}</span>
)
export const RelChip = ({ level, reasons }: { level: string; reasons?: string[] }) => <Chip cls={REL_STYLE[level] ?? ''} title={reasons?.join(' • ')}>{level}</Chip>

export function Section({ title, children, defaultOpen = true, right }: { title: string; children: ReactNode; defaultOpen?: boolean; right?: ReactNode }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <section className="border-b border-zinc-800">
      <button className="flex w-full items-center justify-between px-3 py-1.5 text-left text-[11px] font-bold uppercase tracking-wider text-zinc-400 hover:bg-zinc-900" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span>{open ? '▾' : '▸'} {title}</span><span onClick={(e) => e.stopPropagation()}>{right}</span>
      </button>
      {open && <div className="px-3 pb-2">{children}</div>}
    </section>
  )
}

export function Details({ summary, children }: { summary: string; children: ReactNode }) {
  return (<details className="mt-1 rounded bg-zinc-900/70 px-2 py-1 text-[12px]"><summary className="cursor-pointer select-none text-zinc-400">{summary}</summary><div className="pt-1">{children}</div></details>)
}

export function PlayingCard({ id, small }: { id: number; small?: boolean }) {
  const red = SUIT_COLOR[id & 3] === 1
  return <span className={`inline-flex items-center justify-center rounded border border-zinc-300 bg-white font-bold ${red ? 'text-red-600' : 'text-zinc-900'} ${small ? 'h-6 w-8 text-[12px]' : 'h-8 w-10 text-[14px]'}`}>{cardStr(id)}</span>
}
export function HandView({ cards, done }: { cards: number[]; done?: boolean }) {
  const { total, soft } = handTotal(cards)
  return (
    <div className="flex items-center gap-1">
      {cards.map((c, i) => <PlayingCard key={i} id={c} small />)}
      <span className="num ml-1 text-[13px] font-bold">{total}{soft ? <span className="text-[10px] font-normal text-zinc-400"> soft</span> : null}{total > 21 ? <span className="text-red-400"> bust</span> : null}</span>
      {done ? <span className="text-[10px] text-zinc-500">✓</span> : null}
    </div>
  )
}
export const fmt = (v: number | null | undefined, d = 3): string => (v === null || v === undefined || !Number.isFinite(v) ? '—' : v.toFixed(d))
export const pct = (v: number | null | undefined, d = 1): string => (v === null || v === undefined || !Number.isFinite(v) ? '—' : (v * 100).toFixed(d) + '%')
export const money = (v: number): string => (v >= 0 ? '+' : '−') + Math.abs(v).toFixed(2)
