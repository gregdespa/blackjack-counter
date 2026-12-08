import { useMemo, useState } from 'react'
import type { Lab, LabState, SeatView } from './store'
import { PROFILES } from './store'
import { ACTION_STYLE, Chip, Details, HandView, PlayingCard, RelChip, Section, fmt, money, pct } from './components'
import { RANKS, SUITS, SUIT_SYMBOLS } from '../core/cards'
import { TAGS } from '../core/counting'
import { REL_STYLE } from './components'
import type { Decision } from '../core/engine'

// ---------------------------------------------------------------- big action
function BigAction({ d, active, label }: { d: Decision | null; active: boolean; label: string }) {
  const a = d?.action ?? 'INDETERMINATE'
  const st = ACTION_STYLE[a] ?? ACTION_STYLE.INDETERMINATE!
  return (
    <div className={`rounded-md px-2 py-2 text-center ${st.bg} ${active ? `ring-2 ${st.ring}` : 'ring-1 ring-zinc-700'}`} data-testid="big-action" data-action={a} aria-live="polite">
      <div className="text-[10px] uppercase text-zinc-400">{label}</div>
      <div className={`bigact text-[34px] font-black ${st.text}`}>{d ? st.label : '—'}</div>
      {d ? <div className="mt-1 flex items-center justify-center gap-1"><RelChip level={d.reliability} /><Chip cls="bg-zinc-700/50 text-zinc-300 ring-zinc-600" title="calculation level / state version">L{d.level} · v{d.stateVersion}</Chip>{d.reference !== d.action ? <Chip cls="bg-zinc-800 text-zinc-300 ring-zinc-600" title="basic strategy reference">ref {d.reference}</Chip> : null}</div> : null}
    </div>
  )
}

function DecisionDetails({ d }: { d: Decision }) {
  const rows = Object.entries(d.evs).sort((a, b) => b[1] - a[1])
  return (
    <Details summary="Mathematical details">
      <p className="mb-1 text-zinc-300">{d.explanation}</p>
      {rows.length ? (
        <table className="num w-full text-[12px]"><tbody>
          {rows.map(([a, v]) => (<tr key={a} className={a === d.action ? 'font-bold text-zinc-100' : 'text-zinc-400'}><td>{a}</td><td className="text-right">{v >= 0 ? '+' : ''}{v.toFixed(4)}</td><td className="w-20 text-right text-zinc-500">{(v - rows[0]![1]).toFixed(4)}</td></tr>))}
        </tbody></table>
      ) : <p className="text-zinc-500">Level {d.level}: composition solve pending…</p>}
      <div className="num mt-1 grid grid-cols-4 gap-1 text-center text-[11px]">
        <div>win<br /><b>{pct(d.pWin)}</b></div><div>lose<br /><b>{pct(d.pLose)}</b></div><div>push<br /><b>{pct(d.pPush)}</b></div><div>bust<br /><b>{pct(d.pBust)}</b></div>
      </div>
      <div className="mt-1 text-[11px] text-zinc-500">gap to 2nd best: {Number.isFinite(d.gap) ? d.gap.toFixed(4) : '—'} · {d.ms.toFixed(1)} ms · shoe {d.shoeId} · round {d.roundId} · state v{d.stateVersion}</div>
      <ul className="mt-1 list-disc pl-4 text-[11px] text-zinc-500">{d.assumptions.map((x, i) => <li key={i}>{x}</li>)}</ul>
    </Details>
  )
}

// -------------------------------------------------------------------- seats
export function SeatsPanel({ s, lab }: { s: LabState; lab: Lab }) {
  const compact = s.settings.compact
  const up = s.dealerUp
  return (
    <Section title="Seats">
      <div className="mb-2 flex items-center gap-2" data-testid="dealer">
        <span className="text-[11px] uppercase text-zinc-400">Dealer</span>
        {s.dealerCards.length ? s.dealerCards.map((c, i) => <PlayingCard key={i} id={c} small />) : <span className="text-zinc-500">—</span>}
        {s.insurance?.offered ? <button className="ml-auto rounded bg-zinc-800 px-2 py-0.5 text-[11px] ring-1 ring-zinc-600 hover:bg-zinc-700" onClick={() => lab.insure()} title={`insurance EV ${fmt(s.insurance.ev)} (${s.insurance.take ? 'positive' : 'negative'})`}>Insurance {s.insurance.take ? '✓ +EV' : '(−EV)'}</button> : null}
      </div>
      <div className="grid gap-2">
        {s.seats.map((seat) => <SeatCard key={seat.seat} seat={seat} s={s} compact={compact} up={up} lab={lab} />)}
      </div>
    </Section>
  )
}

function SeatCard({ seat, s, compact }: { seat: SeatView; s: LabState; compact: boolean; up: number | null; lab: Lab }) {
  const isActiveSeat = s.activeSeat === seat.seat
  const hands = seat.cards.length ? seat.cards : []
  return (
    <div className={`rounded-lg p-2 ${isActiveSeat ? 'bg-zinc-800 ring-2 ring-white/70' : 'bg-zinc-900 ring-1 ring-zinc-800'}`} data-testid={`seat-${seat.seat}`} data-active={isActiveSeat}>
      <div className="mb-1 flex items-center justify-between text-[11px]">
        <b className="uppercase tracking-wide text-zinc-300">Seat {seat.seat + 1} {seat.user ? '' : <span className="font-normal text-zinc-500">(auto · basic)</span>}</b>
        <span className="num text-zinc-400">{seat.bet > 0 ? `bet ${seat.bet}` : 'sits out'}{seat.side.pp || seat.side.t3 ? ` · side ${money(seat.side.pp + seat.side.t3)}` : ''}</span>
      </div>
      {hands.length === 0 ? <div className="py-3 text-center text-zinc-500">{seat.bet > 0 ? 'waiting for deal' : 'no participation this round'}</div> : hands.map((cards, hi) => {
        const d = seat.decisions[hi] ?? null
        const active = seat.activeHand === hi
        return (
          <div key={hi} className={`mb-1 rounded p-1 ${active ? 'bg-zinc-700/40 ring-1 ring-white/50' : ''}`} data-testid={`hand-${seat.seat}-${hi}`} data-active={active}>
            <div className="mb-1 flex items-center justify-between"><HandView cards={cards} done={seat.done[hi]} />{hands.length > 1 ? <span className="text-[10px] text-zinc-500">hand {hi + 1}</span> : null}</div>
            {seat.user && !seat.done[hi] ? (<><BigAction d={d} active={active} label={active ? 'play now' : 'provisional'} />{!compact && d ? <DecisionDetails d={d} /> : null}</>)
              : seat.results[hi] !== undefined ? <div className={`num text-center text-[14px] font-bold ${seat.results[hi]! > 0 ? 'text-emerald-400' : seat.results[hi]! < 0 ? 'text-red-400' : 'text-zinc-300'}`}>{seat.outcomes[hi]} {money(seat.results[hi]!)}</div> : null}
            {seat.user && compact && d && !seat.done[hi] ? <Details summary="Mathematical details"><DecisionDetails d={d} /></Details> : null}
          </div>
        )
      })}
    </div>
  )
}

// --------------------------------------------------------------------- shoe
export function ShoePanel({ s, lab }: { s: LabState; lab: Lab }) {
  const [sys, setSys] = useState(s.settings.system)
  const c = s.snap.counts[sys]
  const rel = s.snap.reliability
  const comp = s.snap.composition
  const compact = s.settings.compact
  return (
    <Section title="Shoe" right={<RelChip level={rel.level} reasons={rel.reasons} />}>
      <div className="num grid grid-cols-4 gap-2 text-center">
        <div><div className="text-[10px] text-zinc-500">RC</div><div className="text-[20px] font-bold" data-testid="rc">{fmt(c?.running, Number.isInteger(c?.running) ? 0 : 1)}</div></div>
        <div><div className="text-[10px] text-zinc-500">TC</div><div className="text-[20px] font-bold" data-testid="tc">{c?.true === null || c?.true === undefined ? 'n/a' : c.true.toFixed(1)}</div></div>
        <div><div className="text-[10px] text-zinc-500">Cards left</div><div className="text-[20px] font-bold">{s.snap.remainingEstimate}</div></div>
        <div><div className="text-[10px] text-zinc-500">Pen.</div><div className="text-[20px] font-bold">{pct(s.snap.penetration, 0)}</div></div>
      </div>
      <div className="mt-1 h-1.5 w-full overflow-hidden rounded bg-zinc-800"><div className="h-full bg-sky-500" style={{ width: `${Math.min(100, s.snap.penetration * 100)}%` }} /><div className="relative -top-1.5 h-1.5 border-l border-amber-400" style={{ marginLeft: `${(s.snap.cutHintCards / (s.snap.dealtEstimate + s.snap.remainingEstimate)) * 100}%`, width: 0 }} title="configured shoe-change hint (assumption, not a certainty)" /></div>
      <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px] text-zinc-400">
        <Chip cls="bg-zinc-800 text-zinc-200 ring-zinc-600" title="state machine">{s.snap.state}</Chip>
        <span>shoe <b className="text-zinc-200">{s.snap.shoeId}</b></span><span>observed {s.snap.observed}</span><span>decks left {s.snap.decksRemaining.toFixed(2)}</span>
        {s.snap.unknownDealt ? <Chip cls={REL_STYLE.ESTIMATED!}>{s.snap.unknownDealt} unknown</Chip> : null}
        {s.snap.pendingCards ? <Chip cls={REL_STYLE.DEGRADED!}>{s.snap.pendingCards} buffered</Chip> : null}
      </div>
      {rel.reasons.length ? <div className="mt-1 text-[11px] text-amber-300/80">{rel.reasons.join(' • ')}</div> : null}
      {s.snap.warnings.length ? <div className="mt-1 text-[11px] text-red-300/80">{s.snap.warnings.join(' • ')}</div> : null}
      {!compact ? (
        <>
          <div className="mt-2 flex items-center gap-2 text-[11px]"><label>System</label>
            <select className="rounded bg-zinc-800 px-1 py-0.5" value={sys} onChange={(e) => { setSys(e.target.value); lab.applySettings({ system: e.target.value }) }}>{Object.keys(TAGS).map((k) => <option key={k}>{k}</option>)}</select>
            <span className="num text-zinc-500">±{fmt(c?.rc_std, 2)} RC (unknown cards)</span></div>
          <Composition comp={comp} />
          <div className="num mt-1 grid grid-cols-4 gap-1 text-[11px] text-zinc-400"><div>aces {s.snap.aces}</div><div>tens {s.snap.tens}</div><div>faces {s.snap.rankCounts.slice(10).reduce((a, b) => a + b, 0)}</div><div>suits {s.snap.suitCounts.join('/')}</div></div>
          <Details summary="All counting systems">
            <table className="num w-full text-[11px]"><thead><tr className="text-zinc-500"><th className="text-left">system</th><th>RC</th><th>TC</th></tr></thead><tbody>
              {Object.entries(s.snap.counts).map(([k, v]) => <tr key={k}><td>{k}</td><td className="text-center">{fmt(v.running, 1)}</td><td className="text-center">{v.true === null ? '—' : v.true.toFixed(2)}</td></tr>)}
            </tbody></table>
          </Details>
        </>
      ) : null}
    </Section>
  )
}

function Composition({ comp }: { comp: Int16Array }) {
  const max = Math.max(...Array.from(comp), 1)
  return (
    <div className="mt-2">
      <div className="grid grid-cols-[28px_repeat(4,1fr)] gap-px text-center text-[10px]">
        <div />{SUIT_SYMBOLS.map((x, i) => <div key={i} className={i % 2 ? 'text-red-400' : 'text-zinc-300'}>{x}</div>)}
        {RANKS.map((r, ri) => (<div key={r} className="contents"><div className="text-left text-zinc-400">{r}</div>{[0, 1, 2, 3].map((si) => { const v = comp[ri * 4 + si]!; return <div key={si} className="num rounded-sm py-px" style={{ background: `rgba(56,189,248,${0.12 + 0.6 * (v / max)})` }}>{v}</div> })}</div>))}
      </div>
    </div>
  )
}

// --------------------------------------------------------------------- bets
export function BetsPanel({ s, lab }: { s: LabState; lab: Lab }) {
  const a = s.alloc
  const userSeats = s.seats.filter((x) => x.user)
  return (
    <Section title="Virtual stakes (fictional money)">
      <div className="num grid grid-cols-3 gap-2 text-center">
        <div><div className="text-[10px] text-zinc-500">Bankroll</div><div className="text-[16px] font-bold" data-testid="bankroll">{s.bankroll.toFixed(0)}</div></div>
        <div><div className="text-[10px] text-zinc-500">Session</div><div className={`text-[16px] font-bold ${s.sessionNet >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>{money(s.sessionNet)}</div></div>
        <div><div className="text-[10px] text-zinc-500">Last round</div><div className="text-[16px] font-bold">{s.lastNet === null ? '—' : money(s.lastNet)}</div></div>
      </div>
      <div className="mt-2 text-[11px] text-zinc-400">Allocation per seat <Chip cls="bg-zinc-800 text-zinc-300 ring-zinc-600">{a?.source ?? 'none'}</Chip></div>
      <div className="mt-1 grid gap-1">
        {userSeats.map((st, i) => (
          <div key={st.seat} className="flex items-center gap-2 text-[12px]"><span className="w-14 text-zinc-400">Seat {st.seat + 1}</span>
            <input aria-label={`stake seat ${st.seat + 1}`} type="number" min={0} className="num w-20 rounded bg-zinc-800 px-1 py-0.5" value={Math.round(a?.stakes[i] ?? 0)} onChange={(e) => lab.setSeatBet(st.seat, Number(e.target.value))} />
            <span className="text-zinc-500">{(a?.stakes[i] ?? 0) === 0 ? 'sit out (allowed)' : ''}</span></div>))}
      </div>
      <div className="num mt-1 grid grid-cols-3 gap-1 text-[11px] text-zinc-400"><div>exposure {a ? a.exposure.toFixed(0) : '—'}</div><div>reserve dbl/split {a ? a.reserve.toFixed(0) : '—'}</div><div>edge {a?.edge !== null && a?.edge !== undefined ? pct(a.edge, 2) : '—'}</div></div>
      {a?.note ? <div className="mt-1 text-[11px] text-zinc-500">{a.note}</div> : null}
      <div className="mt-1 text-[10px] text-zinc-600">No martingale / loss-recovery logic exists: stakes depend only on the composition edge and risk limits.</div>
    </Section>
  )
}

// ----------------------------------------------------------------- sidebets
export function SideBetsPanel({ s }: { s: LabState }) {
  const sb = s.sidebets
  const fresh = { pp: -0.040964, t3: -0.037039 }
  const Row = ({ name, r, base }: { name: string; r: NonNullable<LabState['sidebets']>['pp']; base: number }) => (
    <div className="mb-2 rounded bg-zinc-900 p-2" data-testid={`sb-${name}`}>
      <div className="flex items-center justify-between"><b>{name}</b><span className={`num text-[14px] font-bold ${r.ev >= 0 ? 'text-emerald-400' : 'text-zinc-200'}`}>EV {r.ev >= 0 ? '+' : ''}{(r.ev * 100).toFixed(2)}%</span></div>
      <div className="num mt-1 grid grid-cols-3 gap-1 text-[11px]">{Object.entries(r.probabilities).map(([k, v]) => <div key={k} className="text-zinc-400">{k.replace(/_/g, ' ')}<br /><b className="text-zinc-200">{pct(v, 3)}</b><span className="text-zinc-600"> ({r.pays[k]}:1)</span></div>)}</div>
      <div className="num mt-1 text-[11px] text-zinc-500">P(win) {pct(r.pWin, 2)} · var {r.variance.toFixed(2)} · σ {Math.sqrt(r.variance).toFixed(2)} · Δ vs fresh shoe {((r.ev - base) * 100).toFixed(3)} pts</div>
    </div>
  )
  const unc = s.snap.unknownDealt + (s.snap.assumedDealtBefore ?? 0)
  return (
    <Section title="Side bets">
      {sb ? (<><Row name="Perfect Pairs" r={sb.pp} base={fresh.pp} /><Row name="21+3" r={sb.t3} base={fresh.t3} /></>) : <div className="text-zinc-500">computing…</div>}
      <div className="text-[11px] text-zinc-500">Exact combinatorics on the tracked unseen composition (no future cards). {unc > 0 ? `Uncertainty: ${unc} unobserved dealt cards → treat EV as approximate.` : 'No unobserved cards.'} Other bets (Top 3, Hot 3, Lucky Ladies…) are listed in the backend registry but not enabled: rules/paytables unverified.</div>
    </Section>
  )
}

// -------------------------------------------------------------------- perf
export function PerfPanel({ s }: { s: LabState }) {
  const rows: [string, keyof LabState['perf']][] = [['tracking update', 'tracking'], ['reference (L1/L2)', 'fast'], ['L3 solver', 'l3'], ['side bets', 'sidebets'], ['first answer after card', 'firstAnswer'], ['total after card', 'total'], ['render', 'render']]
  const f = (v: number | null) => (v === null ? '—' : v < 10 ? v.toFixed(2) : v.toFixed(1))
  return (
    <Section title="Performance" defaultOpen={false} right={<span className="num text-zinc-500">{s.fps.toFixed(0)} fps</span>}>
      <table className="num w-full text-[11px]"><thead><tr className="text-zinc-500"><th className="text-left">stage (ms)</th><th>p50</th><th>p95</th><th>p99</th><th>n</th></tr></thead><tbody>
        {rows.map(([l, k]) => <tr key={k}><td>{l}</td><td className="text-center">{f(s.perf[k].p50)}</td><td className="text-center">{f(s.perf[k].p95)}</td><td className="text-center">{f(s.perf[k].p99)}</td><td className="text-center text-zinc-500">{s.perf[k].n}</td></tr>)}
      </tbody></table>
      {s.video ? <div className="num mt-1 text-[11px] text-zinc-400" data-testid="video-stats">video “{s.video.name}” via {s.video.classifier}: {s.video.frames} frames, {((s.video.skipped / Math.max(s.video.frames, 1)) * 100).toFixed(0)}% skipped (identical), decode+detect+track p50 {s.video.p50.toFixed(1)} / p95 {s.video.p95.toFixed(1)} ms per frame, {s.video.cards} cards</div> : <div className="mt-1 text-[11px] text-zinc-600">acquisition / inference latency appear here after a video import (measured by the local service). CPU/GPU load is not exposed to extension pages.</div>}
      <div className="num mt-1 text-[11px] text-zinc-500">heap {s.memMB === null ? 'n/a' : s.memMB.toFixed(0) + ' MB'} · WebGPU {s.webgpu ? 'available (not used: no in-browser vision model shipped)' : 'unavailable'} · backend <b className={s.backend.online ? 'text-emerald-400' : 'text-zinc-400'}>{s.backend.online ? 'online' : 'offline'}</b>{s.backend.online ? '' : ' (fast path unaffected)'}</div>
    </Section>
  )
}

// ----------------------------------------------------------------- controls
export function Controls({ s, lab, openDialog }: { s: LabState; lab: Lab; openDialog: (d: 'rules' | 'seats' | 'correct' | 'shortcuts' | 'sim') => void }) {
  const playing = s.phase === 'PLAYER'
  const btn = 'rounded px-2 py-1 text-[12px] font-semibold ring-1 ring-inset disabled:opacity-40'
  return (
    <Section title="Controls">
      <div className="flex flex-wrap gap-1">
        {!s.running ? <button className={`${btn} bg-emerald-600/30 text-emerald-200 ring-emerald-500`} onClick={() => lab.start()} data-testid="start">Start</button> : <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.pause()} data-testid="pause">{s.paused ? 'Resume' : 'Pause'}</button>}
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} disabled={!s.running} onClick={() => lab.stop()} data-testid="stop">Stop</button>
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.confirmShuffle()} title="confirm a pending shuffle (ends shuffle + declares a new shoe)">Confirm shuffle</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.shuffleStart()}>Shuffle started</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.cancelShuffle()}>Cancel shuffle</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.undo()} data-testid="undo">Undo reset</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.resume()}>Resume tracking</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => openDialog('correct')} data-testid="open-correct">Manual correction</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.markUnknown(1)}>+1 unknown</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => lab.deepAnalysis()} disabled={!playing || !s.backend.online} title="Level 4 uncertainty Monte-Carlo (local backend)">Deep (L4)</button>
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => (s.replay ? lab.stopReplay() : lab.replay())} data-testid="replay">{s.replay ? `Stop replay ${s.replay.index}/${s.replay.total}` : 'Replay'}</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => void lab.exportAll().then((t) => download('bjlab-session.json', t))} data-testid="export">Export</button>
        <label className={`${btn} cursor-pointer bg-zinc-800 ring-zinc-600`}>Import<input type="file" accept="application/json" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (f) lab.importJournal(await f.text()) }} /></label>
        <label className={`${btn} cursor-pointer bg-zinc-800 ring-zinc-600`} title="Analyse a local MP4 you are authorised to analyse. The file goes only to the local service on 127.0.0.1.">Video…<input type="file" accept="video/mp4" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) void lab.analyseVideo(f) }} /></label>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => openDialog('seats')}>Seats</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => openDialog('rules')}>Rules</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => openDialog('sim')}>Sim noise</button>
        <button className={`${btn} bg-zinc-800 ring-zinc-600`} onClick={() => openDialog('shortcuts')}>Shortcuts</button>
        <button className={`${btn} bg-red-900/30 text-red-200 ring-red-700`} onClick={() => { if (confirm('Reset the whole session?')) lab.reset() }} data-testid="reset">Reset</button>
      </div>
    </Section>
  )
}
function download(name: string, text: string) { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000) }

// ------------------------------------------------------------------- dialogs
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (<div className="fixed inset-0 z-20 flex items-start justify-center bg-black/60 p-3" role="dialog" aria-label={title}><div className="max-h-[90%] w-full max-w-md overflow-auto rounded-lg bg-zinc-900 p-3 ring-1 ring-zinc-700"><div className="mb-2 flex items-center justify-between"><b>{title}</b><button className="rounded px-2 ring-1 ring-zinc-600" onClick={onClose}>✕</button></div>{children}</div></div>)
}

export function RulesDialog({ s, lab, onClose }: { s: LabState; lab: Lab; onClose: () => void }) {
  const [p, setP] = useState(s.settings.profile)
  const [pen, setPen] = useState(s.settings.budgetMs)
  return (<Dialog title="Rule profile" onClose={onClose}>
    <label className="block text-[12px]">Profile<select className="mt-1 w-full rounded bg-zinc-800 p-1" value={p} onChange={(e) => setP(e.target.value)}>{PROFILES.map((x) => <option key={x}>{x}</option>)}</select></label>
    <label className="mt-2 block text-[12px]">Level-3 time budget: {pen} ms<input type="range" min={5} max={400} value={pen} onChange={(e) => setPen(Number(e.target.value))} className="w-full" /></label>
    <p className="mt-2 text-[11px] text-zinc-500">Profiles are generated from the exact solver (python) and shipped as tables; custom rule sets are created through the backend API (<code>/sessions</code> with <code>rules</code>). Changing profile starts a new session.</p>
    <button className="mt-2 rounded bg-sky-600/30 px-3 py-1 ring-1 ring-sky-500" onClick={() => { lab.applySettings({ profile: p, budgetMs: pen }); onClose() }}>Apply</button></Dialog>)
}

export function SeatsDialog({ s, lab, onClose }: { s: LabState; lab: Lab; onClose: () => void }) {
  const [n, setN] = useState(s.settings.seats); const [u, setU] = useState(s.settings.userSeats.slice())
  const [bk, setBk] = useState(s.settings.bankroll); const [mn, setMn] = useState(s.settings.minBet); const [mx, setMx] = useState(s.settings.maxBet); const [k, setK] = useState(s.settings.kappa)
  const [pp, setPp] = useState(s.settings.ppBet); const [t3, setT3] = useState(s.settings.t3Bet)
  const num = (v: number, f: (x: number) => void, label: string) => <label className="block text-[12px]">{label}<input type="number" className="num mt-1 w-full rounded bg-zinc-800 p-1" value={v} onChange={(e) => f(Number(e.target.value))} /></label>
  return (<Dialog title="Seats & virtual money" onClose={onClose}>
    <label className="block text-[12px]">Seats played: {n}<input aria-label="seats" type="range" min={1} max={7} value={n} onChange={(e) => setN(Number(e.target.value))} className="w-full" /></label>
    <div className="mt-1 flex flex-wrap gap-2 text-[12px]">{Array.from({ length: n }, (_, i) => <label key={i}><input type="checkbox" checked={u[i] ?? false} onChange={(e) => { const c = u.slice(); c[i] = e.target.checked; setU(c) }} /> seat {i + 1} yours</label>)}</div>
    <div className="mt-2 grid grid-cols-2 gap-2">{num(bk, setBk, 'Virtual bankroll')}{num(mn, setMn, 'Min stake')}{num(mx, setMx, 'Max stake')}{num(k, setK, 'Kelly fraction (0-1)')}{num(pp, setPp, 'Perfect Pairs stake')}{num(t3, setT3, '21+3 stake')}</div>
    <p className="mt-2 text-[11px] text-zinc-500">Seats you do not control play basic strategy; every visible card still feeds the shared count.</p>
    <button className="mt-2 rounded bg-sky-600/30 px-3 py-1 ring-1 ring-sky-500" onClick={() => { lab.applySettings({ seats: n, userSeats: u, bankroll: bk, minBet: mn, maxBet: mx, kappa: Math.min(Math.max(k, 0.01), 1), ppBet: pp, t3Bet: t3 }); onClose() }}>Apply (new session)</button></Dialog>)
}

export function SimDialog({ s, lab, onClose }: { s: LabState; lab: Lab; onClose: () => void }) {
  const n = s.settings.noise
  const set = (k: keyof typeof n, v: number) => lab.applySettings({ noise: { ...n, [k]: v } })
  const sl = (k: 'pRank' | 'pSuit' | 'pMiss' | 'pDouble', label: string) => <label className="block text-[12px]">{label}: {(n[k] * 100).toFixed(1)}%<input type="range" min={0} max={0.2} step={0.005} value={n[k]} onChange={(e) => set(k, Number(e.target.value))} className="w-full" /></label>
  return (<Dialog title="Simulator: recognition errors & faults" onClose={onClose}>
    {sl('pRank', 'Rank misread')}{sl('pSuit', 'Suit misread')}{sl('pMiss', 'Missed card')}{sl('pDouble', 'Duplicate reading (same card)')}
    <div className="mt-2 flex flex-wrap gap-1"><button className="rounded bg-zinc-800 px-2 py-1 ring-1 ring-zinc-600" onClick={() => lab.injectFalseShuffle()}>Inject false shuffle signal</button><button className="rounded bg-zinc-800 px-2 py-1 ring-1 ring-zinc-600" onClick={() => lab.interruptStream(6)}>Interrupt stream (6 cards)</button></div>
    <p className="mt-2 text-[11px] text-zinc-500">Faults only affect what the analysis layer is shown; the hidden ground truth is reachable only by the validator (Advanced mode → Truth audit).</p></Dialog>)
}

export function CorrectDialog({ lab, onClose }: { lab: Lab; onClose: () => void }) {
  const evs = useMemo(() => lab.cardEvents().slice(-40).reverse(), [lab])
  const [sel, setSel] = useState<number | null>(evs[0]?.id ?? null)
  const [rank, setRank] = useState(0); const [suit, setSuit] = useState(0)
  return (<Dialog title="Manual correction" onClose={onClose}>
    {evs.length === 0 ? <p className="text-zinc-500">No card events yet.</p> : (<>
      <label className="block text-[12px]">Event<select data-testid="corr-event" className="mt-1 w-full rounded bg-zinc-800 p-1" value={sel ?? ''} onChange={(e) => setSel(Number(e.target.value))}>{evs.map((e) => <option key={e.id} value={e.id}>#{e.id} · round {e.roundId} seat {e.seat + 1} · read {RANKS[e.rank]}{SUITS[e.suit]} · conf {e.confidence.toFixed(2)}</option>)}</select></label>
      <div className="mt-2 flex gap-2"><select className="rounded bg-zinc-800 p-1" value={rank} onChange={(e) => setRank(Number(e.target.value))} data-testid="corr-rank">{RANKS.map((r, i) => <option key={r} value={i}>{r}</option>)}</select><select className="rounded bg-zinc-800 p-1" value={suit} onChange={(e) => setSuit(Number(e.target.value))} data-testid="corr-suit">{SUIT_SYMBOLS.map((x, i) => <option key={i} value={i}>{x}</option>)}</select></div>
      <div className="mt-2 flex gap-2"><button className="rounded bg-sky-600/30 px-3 py-1 ring-1 ring-sky-500" data-testid="corr-apply" onClick={() => { if (sel !== null) lab.correct(sel, rank, suit); onClose() }}>Correct &amp; recompute</button>
        <button className="rounded bg-red-900/30 px-3 py-1 ring-1 ring-red-700" onClick={() => { if (sel !== null) lab.voidEvent(sel); onClose() }}>Void event</button></div></>)}
  </Dialog>)
}

export function ShortcutsDialog({ s, lab, onClose }: { s: LabState; lab: Lab; onClose: () => void }) {
  const [m, setM] = useState({ ...s.settings.shortcuts })
  return (<Dialog title="Keyboard shortcuts" onClose={onClose}>
    <div className="grid grid-cols-2 gap-1 text-[12px]">{Object.entries(m).map(([k, v]) => <label key={k} className="flex items-center justify-between gap-2"><span className="text-zinc-400">{k}</span><input className="w-20 rounded bg-zinc-800 p-1 text-center" value={v === ' ' ? 'space' : v} onKeyDown={(e) => { e.preventDefault(); const key = (e.shiftKey ? 'shift+' : '') + e.key.toLowerCase(); if (!['shift', 'control', 'alt', 'meta'].includes(e.key.toLowerCase())) setM({ ...m, [k]: key }) }} readOnly aria-label={`shortcut ${k}`} /></label>)}</div>
    <p className="mt-2 text-[11px] text-zinc-500">Click a field and press the new key (optionally with Shift). Shortcuts act on the simulator and the analysis controls only.</p>
    <button className="mt-2 rounded bg-sky-600/30 px-3 py-1 ring-1 ring-sky-500" onClick={() => { lab.applySettings({ shortcuts: m }); onClose() }}>Save</button></Dialog>)
}


// ------------------------------------------------------------ sticky action bar
const ACT_STYLE: Record<string, string> = {
  HIT: 'bg-orange-500/20 text-orange-200 ring-orange-500', STAND: 'bg-green-500/20 text-green-200 ring-green-500',
  DOUBLE: 'bg-blue-500/20 text-blue-200 ring-blue-500', SPLIT: 'bg-purple-500/20 text-purple-200 ring-purple-500', SURRENDER: 'bg-red-500/20 text-red-200 ring-red-500',
}
export function ActionBar({ s, lab }: { s: LabState; lab: Lab }) {
  const playing = s.phase === 'PLAYER'
  const seat = s.activeSeat !== null ? s.seats[s.activeSeat] : undefined
  const rec = seat && seat.activeHand !== null ? seat.decisions[seat.activeHand]?.action : undefined
  const base = 'rounded px-2 py-1.5 text-[12px] font-bold ring-1 ring-inset disabled:opacity-30'
  return (
    <div className="mt-2 flex items-center gap-1" data-testid="action-bar">
      <button className={`${base} min-w-[64px] bg-sky-600/30 text-sky-100 ring-sky-500`} disabled={s.paused || playing} onClick={() => lab.deal()} data-testid="deal">{s.phase === 'SETTLED' ? 'Next' : 'Deal'}</button>
      {(['HIT', 'STAND', 'DOUBLE', 'SPLIT', 'SURRENDER'] as const).map((a) => (
        <button key={a} className={`${base} flex-1 ${ACT_STYLE[a]} ${rec === a ? 'outline outline-2 outline-white' : ''}`} disabled={!playing || s.paused} onClick={() => lab.act(a)} data-testid={`act-${a}`} title={rec === a ? 'recommended' : ''}>{a === 'SURRENDER' ? 'SURR' : a}</button>
      ))}
    </div>
  )
}
