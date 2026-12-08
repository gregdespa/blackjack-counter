import { useEffect, useState } from 'react'
import { getLab, useLab } from './store'
import { ActionBar, BetsPanel, Controls, CorrectDialog, PerfPanel, RulesDialog, SeatsDialog, ShoePanel, ShortcutsDialog, SideBetsPanel, SeatsPanel, SimDialog } from './panels'
import { Chip, Details, REL_STYLE } from './components'
import { fmt } from './components'

type Dlg = null | 'rules' | 'seats' | 'correct' | 'shortcuts' | 'sim'

export function App() {
  const s = useLab()
  const lab = getLab()
  const [dlg, setDlg] = useState<Dlg>(null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if ((e.target as HTMLElement)?.tagName === 'INPUT' || (e.target as HTMLElement)?.tagName === 'SELECT' || dlg) return
      const key = (e.shiftKey ? 'shift+' : '') + e.key.toLowerCase()
      const sc = lab.getState().settings.shortcuts
      const hit = Object.entries(sc).find(([, v]) => v === key)?.[0]
      if (!hit) return
      e.preventDefault()
      const m: Record<string, () => void> = {
        newShoe: () => lab.newShoe(), deal: () => lab.deal(), hit: () => lab.act('HIT'), stand: () => lab.act('STAND'), double: () => lab.act('DOUBLE'),
        split: () => lab.act('SPLIT'), surrender: () => lab.act('SURRENDER'), undo: () => lab.undo(), confirmShuffle: () => lab.confirmShuffle(), pause: () => lab.pause(),
      }
      m[hit]?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [dlg, lab])

  const rel = s.snap.reliability.level
  return (
    <div className="flex h-full flex-col">
      <header className="sticky top-0 z-10 border-b border-zinc-800 bg-zinc-950/95 px-3 py-2 backdrop-blur">
        <div className="flex items-center gap-2">
          <button onClick={() => lab.newShoe()} data-testid="new-shoe" className="rounded-md bg-amber-500 px-4 py-2 text-[15px] font-black uppercase tracking-wide text-zinc-950 shadow hover:bg-amber-400 focus:outline-none focus:ring-2 focus:ring-white" title={`New shoe (${s.settings.shortcuts.newShoe})`}>NEW SHOE</button>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-[11px] text-zinc-400">shoe <b className="text-zinc-200" data-testid="shoe-id">{s.snap.shoeId}</b> · {s.snap.state} · round {s.round}</div>
            <div className="flex items-center gap-1"><span data-testid="reliability" className={`rounded px-1.5 py-0.5 text-[11px] font-bold ring-1 ring-inset ${REL_STYLE[rel]}`}>{rel}</span>
              <Chip cls={s.backend.online ? 'bg-emerald-600/20 text-emerald-300 ring-emerald-700' : 'bg-zinc-800 text-zinc-400 ring-zinc-700'} title={s.backend.lastError ?? ''}>backend {s.backend.online ? 'on' : 'off'}</Chip>
              <span className="num text-[11px] text-zinc-400">TC {s.snap.counts.hi_lo?.true === null || s.snap.counts.hi_lo?.true === undefined ? 'n/a' : s.snap.counts.hi_lo.true.toFixed(1)} · RC {fmt(s.snap.counts.hi_lo?.running, 0)}</span></div>
          </div>
          <button className="rounded px-2 py-1 text-[11px] ring-1 ring-zinc-600 hover:bg-zinc-800" data-testid="mode" onClick={() => lab.applySettings({ compact: !s.settings.compact })}>{s.settings.compact ? 'Advanced' : 'Compact'}</button>
        </div>
        {s.resumable ? <div className="mt-1 flex items-center gap-2 rounded bg-sky-900/30 px-2 py-1 text-[11px]">Previous session found ({s.resumable.events} events). <button className="rounded px-1.5 ring-1 ring-sky-500" onClick={() => void lab.resumeSession()} data-testid="resume">Resume</button><span className="text-zinc-400">(a new shoe is declared: the simulated table cannot be restored)</span></div> : null}
        <ActionBar s={s} lab={lab} />
        {s.snap.state === 'SHUFFLE_SUSPECTED' || s.snap.state === 'SHUFFLE_IN_PROGRESS' || s.snap.state === 'SHOE_CHANGE_PENDING' ? <div className="mt-1 rounded bg-amber-700/30 px-2 py-1 text-[11px] text-amber-200" data-testid="shuffle-banner">{s.snap.state}: composition may be about to change. Use “Confirm shuffle” or “Cancel shuffle”.</div> : null}
      </header>
      <main className="flex-1 overflow-y-auto">
        <SeatsPanel s={s} lab={lab} />
        <ShoePanel s={s} lab={lab} />
        <BetsPanel s={s} lab={lab} />
        <SideBetsPanel s={s} />
        {s.l4 ? <section className="border-b border-zinc-800 px-3 py-2" data-testid="l4"><div className="text-[11px] font-bold uppercase text-zinc-400">Deep analysis (level 4)</div><div className="text-[12px]">robust best: <b>{s.l4.action}</b> in {(s.l4.p_best * 100).toFixed(0)}% of {s.l4.samples} plausible compositions</div><div className="num text-[11px] text-zinc-500">{Object.entries(s.l4.actions).map(([a, v]) => `${a} ${v.mean.toFixed(3)}±${v.std.toFixed(3)}`).join(' · ')}</div></section> : null}
        <Controls s={s} lab={lab} openDialog={setDlg} />
        <PerfPanel s={s} />
        {!s.settings.compact && s.audit ? <section className="border-b border-zinc-800 px-3 py-2" data-testid="audit"><div className="text-[11px] font-bold uppercase text-zinc-400">Truth audit (validator only)</div><div className="text-[12px]">composition error vs hidden truth: <b className={s.audit.mismatchCards === 0 ? 'text-emerald-400' : 'text-amber-300'}>{s.audit.mismatchCards} card(s)</b> · truth remaining {s.audit.truthRemaining}</div></section> : null}
        <Details summary={`Event log (${s.log.length})`}><ul className="max-h-40 overflow-auto text-[11px] text-zinc-400">{s.log.map((l, i) => <li key={i}>{l}</li>)}</ul></Details>
        <footer className="px-3 py-3 text-[10px] leading-snug text-zinc-600">Local-only analysis laboratory. Fictional money, simulators and authorised video only. No automation of bets or clicks, no connection to real casinos. Probabilities are not predictions of the next card.</footer>
      </main>
      {dlg === 'rules' ? <RulesDialog s={s} lab={lab} onClose={() => setDlg(null)} /> : null}
      {dlg === 'seats' ? <SeatsDialog s={s} lab={lab} onClose={() => setDlg(null)} /> : null}
      {dlg === 'sim' ? <SimDialog s={s} lab={lab} onClose={() => setDlg(null)} /> : null}
      {dlg === 'correct' ? <CorrectDialog lab={lab} onClose={() => setDlg(null)} /> : null}
      {dlg === 'shortcuts' ? <ShortcutsDialog s={s} lab={lab} onClose={() => setDlg(null)} /> : null}
    </div>
  )
}
