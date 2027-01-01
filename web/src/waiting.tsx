import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { flushSync } from 'react-dom'
import { count, dayOf, download, ENOUGH, exact, formatName, formats, money, saveResult } from './format'
import { NumberField } from './inputs'
import { current, slowerHelp, typedSlower, WAITING, waitingAsk, waitingKey, withSlower, type Diagnosis, type Pool, type Pools, type Waiting } from './pools'
import type { Could, Format, Diagnosed, Fix, FixCosts, Staff } from './types'
import type { Engine } from './useEngine'
import { Button, Fold, Input, Notice, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow, Topic } from './ui'

/** What is known about why the open pool waits. old: it belongs to earlier inputs. */
export interface WaitingState { view: Diagnosed | null; problem: string; fraction: number; done: boolean; old: boolean; /** What was saved came from an earlier version, so it is not shown. */ updating: boolean }
/** What belongs directly under the main answer. */
export const caveats = (view: Diagnosed | null) => [view?.mixed, view?.match?.warning].filter((x): x is string => !!x)

/** False once a log has been read and none of its jobs say when they started. */
export const hasStarts = ({ log }: Engine) => !log || log.error !== null || log.partitions.some((p) => p.peak_gpus !== null)

/** Shows the stored diagnosis of a pool, and asks for a new one when the log or a setting changed. */
export function useWaiting(store: Pools, engine: Engine, id: string | null, opened: boolean): WaitingState {
  const [kept, setKept] = useState<{ pool: string; found: Diagnosis | undefined; updating?: boolean } | null>(null)
  const pool = id ? store.find(id) : undefined
  const ask = pool ? waitingAsk(pool) : null
  const { log, readingLog, status, diagnosis, diagnose } = engine
  const key = ask && log?.error === null && !readingLog ? waitingKey(log.hash, ask) : null
  const known = kept?.pool === id ? kept : null

  useEffect(() => {
    if (!id || !opened) return
    let live = true
    void store.waiting(id).then((found) => { if (live) setKept({ pool: id, found: found && current(found) ? found : undefined, updating: !!found && !current(found) }) })
    return () => { live = false }
  }, [id, opened])
  useEffect(() => {
    if (!opened || !known || !ask || !key || status !== 'ready' || known.found?.key === key || diagnosis?.key === key) return
    const timer = setTimeout(() => diagnose(ask, key), 200)
    return () => clearTimeout(timer)
  }, [opened, known, ask, key, status, diagnose])
  useEffect(() => {
    if (!id || !diagnosis?.done || diagnosis.key !== key || diagnosis.view.error !== null) return
    store.keepWaiting(id, diagnosis.key, diagnosis.view)
    setKept({ pool: id, found: { id, key: diagnosis.key, view: diagnosis.view } })
  }, [diagnosis])

  const now = diagnosis && diagnosis.key === key ? diagnosis : null
  if (now?.view.error) return { view: null, problem: now.view.error, fraction: 1, done: true, old: false, updating: false }
  if (now) return { view: now.view as Diagnosed, problem: '', fraction: now.fraction, done: now.done, old: false, updating: false }
  return { view: known?.found?.view ?? null, problem: '', fraction: 0, done: !!known?.found && (!key || known.found.key === key), old: !!key && !!known?.found && known.found.key !== key, updating: known?.updating === true }
}

const span = (h: number) => (h < 1 ? `${Math.round(h * 60)} min` : `${h.toLocaleString('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 })} h`)
const Empty = ({ state, engine }: { state: WaitingState; engine?: Engine }) => (state.problem ? null
  : <p className="progress" role="status">{engine?.status === 'failed' ? '' : state.updating ? 'Updating this report. G-PUGGs has changed since it was made.' : 'Reading the log.'}</p>)

const Caveats = ({ view }: { view: Diagnosed }) => caveats(view).map((x) => <p className="line" key={x}><b>{x}</b></p>)

/** Real against replayed waits. It decides whether savings are shown at all. */
const Match = ({ view, pool }: { view: Diagnosed; pool: Pool }) => (
  <section aria-labelledby="match-title">
    <h2 id="match-title">How well this matches your cluster</h2>
    <p>{view.match?.words ?? (view.finished ? 'No period was long enough to replay.' : 'Replaying your log.')}</p>
    {view.match && <Fold title="Show as table"><ScrollableTable className="data stack">
      <TableHeader><TableRow><TableHead scope="col">Jobs</TableHead><TableHead align="right" scope="col">Count</TableHead><TableHead align="right" scope="col">Real average wait</TableHead><TableHead align="right" scope="col">Replayed</TableHead><TableHead align="right" scope="col">Off by</TableHead></TableRow></TableHeader>
      <TableBody>{view.match.rows.map((r) => (
        <TableRow key={r.who}><RowHead>{r.who}</RowHead><TableCell data-label="Count">{count(r.jobs)}</TableCell><TableCell data-label="Real average wait">{span(r.real_h)}</TableCell>
          <TableCell data-label="Replayed">{span(r.replayed_h)}</TableCell><TableCell data-label="Off by">{r.factor.toFixed(2)}x</TableCell></TableRow>
      ))}</TableBody>
    </ScrollableTable></Fold>}
    {(pool.base ?? pool.id).startsWith('example') && <p className="note">This made-up log came from the same simulator, so it matches exactly. A real log will not.</p>}
    <p className="note">{view.limits[0]}</p>
  </section>
)

/** The jobs that made others wait longest. Nobody is named. */
function OneJob({ view, done }: { view: Diagnosed; done: boolean }) {
  const x = view.one_job
  if (!x || (!x.line && done)) return null
  return (
    <section aria-labelledby="one-title">
      <h2 id="one-title">What one job cost everyone else</h2>
      {!x.line ? <p className="progress" role="status">Replaying the log without each of the largest jobs.</p> : <>
        <p>{x.line} {x.rows.length > 0 && x.later}</p>
        <Fold title="The jobs that cost others most">
        {x.rows.length > 0 && <ScrollableTable className="data stack">
          <TableHeader><TableRow><TableHead scope="col">Day</TableHead><TableHead align="right" scope="col">GPUs</TableHead><TableHead align="right" scope="col">Ran for</TableHead><TableHead align="right" scope="col">Waiting added for others</TableHead></TableRow></TableHeader>
          <TableBody>{x.rows.map((r, i) => (
            <TableRow key={i}><RowHead>{r.day}</RowHead><TableCell data-label="GPUs">{r.gpus}</TableCell><TableCell data-label="Ran for">{span(r.hours)}</TableCell><TableCell data-label="Waiting added for others">{span(r.added_h)}</TableCell></TableRow>
          ))}</TableBody>
        </ScrollableTable>}
        <ul className="plain-list">{x.notes.map((y) => <li key={y}>{y}</li>)}</ul>
        </Fold>
      </>}
    </section>
  )
}

export function WhyTab({ main, pool, store, state, edit }: { main: string | null; pool: Pool; store: Pools; state: WaitingState; edit: () => void }) {
  const { view, problem, old, done } = state
  const settings = pool.waiting ?? WAITING
  const most = view ? Math.max(...view.why.by_size.map((r) => r.waited_h), 1e-9) : 1
  return (
    <div className={old ? 'results why stale' : 'results why'} aria-busy={old}>
      {problem && <Notice bad><p>{problem}</p><p><Button onClick={edit}>Edit inputs</Button></p></Notice>}
      {!view ? <Empty state={state} /> : <>
        <div className="answer">
          <h1 className={view.why.answer.length > 90 ? 'long' : undefined}>{view.why.answer}</h1>
          <p className="line">{view.why.next}</p>
          {main && done && !old && <p className="line"><b>What to do: {main}</b></p>}
          <Caveats view={view} />
          <p className="line"><a href={`#pool/${pool.id}/fix`}>See which fix would help most</a> or <a href={`#pool/${pool.id}/compare`}>compare the cost of buying, renting and scheduling</a>.</p>
        </div>
        <Match view={view} pool={pool} />
        <section aria-labelledby="split-title">
          <h2 id="split-title">Why jobs waited</h2>
          <p>{count(view.why.delayed)} of {count(view.why.jobs)} jobs waited over a minute, {count(view.why.waited_h)} job-hours in all, from {view.why.first} to {view.why.last}. These times come straight from the log.</p>
          {view.why.waited_h > 0 && <>
            <div className="legend"><span><i className="swatch short" />Not enough GPUs free</span><span><i className="swatch free" />Enough were free, but the job waited</span></div>
            <ul className="split">{view.why.by_size.map((r) => (
              <li key={r.who}>
                <span>{r.who}<small>{span(r.mean_h)} average wait</small></span>
                <span className="split-bar" aria-hidden="true" title={`${count(r.waited_h - r.free_h)} h short of GPUs, ${count(r.free_h)} h with enough free`}>
                  <i className="short" style={{ width: `${100 * (r.waited_h - r.free_h) / most}%` }} /><i className="free" style={{ width: `${100 * r.free_h / most}%` }} />
                </span>
                <small>{count(r.waited_h - r.free_h)} h short, {count(r.free_h)} h with enough free</small>
              </li>
            ))}</ul>
          </>}
          <p>{view.why.held.words}</p>
        </section>
        {(view.why.gave_up || view.why.left_out.length > 0) && <section aria-labelledby="left-title">
          <h2 id="left-title">Jobs not counted here</h2>
          {view.why.gave_up && <p>{view.why.gave_up.words}</p>}
          {view.why.left_out.length > 0 && <><p>Rows left out of the log:</p>
            <ul className="plain-list">{view.why.left_out.map((x) => <li key={x.what}>{count(x.jobs)} {x.what}</li>)}</ul></>}
        </section>}
        <OneJob view={view} done={done} />
        {view.why.cannot.length > 0 && <section aria-labelledby="cannot-title">
          <h2 id="cannot-title">What this log cannot show</h2>
          <ul className="plain-list">{view.why.cannot.map((x) => <li key={x}>{x}</li>)}</ul>
        </section>}
      </>}
      <Sizes settings={settings} set={(before) => store.setWaiting(pool.id, { ...settings, before })} />
    </div>
  )
}

/** Earlier sizes of the pool. A date counts only once both boxes are filled. */
function Sizes({ settings, set }: { settings: Waiting; set: (before: Waiting['before']) => void }) {
  const [date, setDate] = useState('')
  const [size, setSize] = useState('')
  const ok = /^\d{4}-\d\d-\d\d$/.test(date) && /^\d{1,6}$/.test(size) && +size > 0 && +size <= 100_000 && !settings.before.some(([d]) => d === date)
  return (
    <Fold className="settings" open={settings.before.length > 0} title="The number of GPUs changed during the log">
      {settings.before.length > 0 && <ul className="plain-list">{settings.before.map(([d, n]) => (
        <li key={d}>{n} GPUs before {d} <button className="link" aria-label={`Remove the size before ${d}`} onClick={() => set(settings.before.filter(([x]) => x !== d))}>Remove</button></li>
      ))}</ul>}
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (ok) { set([...settings.before, [date, +size] as [string, number]].sort()); setDate(''); setSize('') } }}>
        <label>Before <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        <label>there were <Input type="number" min={1} max={100000} value={size} onChange={(e) => setSize(e.target.value)} /> GPUs</label>
        <Button disabled={!ok}>Add</Button>
      </form>
    </Fold>
  )
}

/** The cost of each fix. The ones that came with the result hold until someone changes a price. */
export interface Costs { costs: FixCosts | null; problem: string }
export function useCosts(pool: Pool | undefined, view: Diagnosed | null, engine: Engine, wait: boolean): Costs {
  const { ask, status } = engine
  const fixes = view?.fixes, came = fixes?.costs
  const rows = useMemo(() => fixes && [...fixes.rows, ...fixes.could], [fixes])       // a guess gets a price too
  const scenario = pool?.scenario, staff = scenario?.staff
  const prices = JSON.stringify({ ownership: scenario?.ownership, wage: staff?.wage ?? null, hours: staff?.hours ?? {}, enough: scenario?.enough ?? null })
  // A result from before the 90% rule has no lead, so it is priced again.
  const same = came?.lead !== undefined && !staff && (scenario?.enough ?? ENOUGH) === came.enough && JSON.stringify(came.ownership) === JSON.stringify(scenario?.ownership)
  // As text, so a view with the same fixes does not ask again.
  const question = useMemo(() => JSON.stringify({ rows, prices: JSON.parse(prices), tried: fixes?.tried === true }), [rows, prices])
  const [priced, setPriced] = useState<{ question: string; costs: FixCosts | null; problem: string } | null>(null)
  useEffect(() => {
    if (same || !rows?.length || wait || status !== 'ready') return
    let live = true
    void ask('why_costs', question).then((text) => {
      if (!live || text === null) return
      const got = JSON.parse(text) as { error: string } | { error: null; costs: FixCosts }
      setPriced({ question, costs: got.error === null ? got.costs : null, problem: got.error ?? '' })
    })
    return () => { live = false }
  }, [same, question, wait, status, ask])
  if (same) return { costs: came!, problem: '' }
  return priced?.question === question ? priced : { costs: null, problem: '' }
}

export function FixTab({ main, pool, store, engine, state, costs: { costs, problem: unpriced } }: { main: string | null; pool: Pool; store: Pools; engine: Engine; state: WaitingState; costs: Costs }) {
  const { view, problem, old, done, fraction } = state
  const settings = { ...WAITING, ...pool.waiting }
  const set = (patch: Partial<Waiting>) => store.setWaiting(pool.id, { ...settings, ...patch })
  const fixes = view?.fixes
  const rows = fixes?.rows ?? []
  const could = fixes?.could ?? []
  const most = Math.max(...rows.map((r) => Math.abs(r.total_h)), 1e-9)
  const answer = (!!costs && costs.answer) || fixes?.answer
  const working = !!view && !problem && engine.status === 'ready' && (old || !(done || view.ranked))
  const { idle_range: idle, share_range: share } = { ...view?.settings, ...pool.waiting } as Diagnosed['settings']
  /** A low and a high guess. Moving one past the other moves both. */
  const range = (name: 'idle_range' | 'share_range', [low, high]: [number, number], i: number, x: number) =>
    set({ [name]: i ? [Math.min(low, x), x] : [x, Math.max(high, x)] })
  const month = (id: string) => costs?.rows.find((r) => r.id === id)?.month
  const staffed = costs?.rows.filter((r) => r.id in costs.hours) ?? []
  const setStaff = (patch: Partial<Staff>) => store.change(pool.id, { ...pool.scenario, staff: { ...pool.scenario.staff, ...patch } })
  const [unsaved, setUnsaved] = useState('')
  /** The hours sit in a folded part, which has to open first. */
  const toHours = () => {
    const top = document.querySelector<HTMLButtonElement>('#fix-cost button')
    if (top?.ariaExpanded === 'false') flushSync(() => top.click())
    document.getElementById('staff-title')?.scrollIntoView()
  }
  const saveForecast = async () => {
    const date = dayOf(new Date())
    const text = await engine.ask('why_forecast', JSON.stringify({ view: { ...view, fixes: { ...fixes, costs } }, date }))
    if (!text) return
    const got = JSON.parse(text) as { error: string } | { error: null; text: string }
    setUnsaved(got.error ?? '')
    if (got.error === null) download(`gpuggs-forecast-${date}.json`, 'application/json', got.text)
  }
  const save = async (form: Format) => {
    const now = view && fixes ? { ...view, fixes: { ...fixes, costs: costs ?? undefined } } : view
    const text = await engine.ask('why_report', JSON.stringify({ view: now, name: `${pool.scenario.name}${(pool.base ?? pool.id).startsWith('example') ? ' (made-up data)' : ''}`, form }))
    if (text) saveResult('why-jobs-wait', form, text)
  }
  return (
    <div className={old ? 'results fix stale' : 'results fix'} aria-busy={working}>
      {problem && <Notice bad>{problem}</Notice>}
      {!view ? <Empty state={state} engine={engine} /> : <>
        <div className="answer">
          <h1>{fixes ? (!working && rows.length > 0 && main) || (!working && answer) || fixes.answer : view.finished ? 'No savings are shown for this log' : 'Replaying your log'}</h1>
          {!fixes && view.finished && <p className="line">The replay does not match what happened, so any saving would be a guess. <a href={`#pool/${pool.id}/why`}>Why jobs waited</a> still holds, because it uses recorded times only.</p>}
          {!working && rows.length > 0 && main && <p className="line">What the replay found: {answer}</p>}
          {!working && rows.length > 0 && costs?.holds && <p className="line">{costs.holds.line}{costs.holds.note && <> <small>{costs.holds.note}</small></>}</p>}
          {!working && rows.length > 0 && costs?.holds?.measure && <p className="line">{costs.holds.measure}</p>}
          <Caveats view={view} />
          {costs && !working && <>
            {costs.scope && <p className="line">{costs.scope}</p>}
            <p className="next">Next: {costs.next}</p>
            {rows.length > 0 && <div className="row"><Button disabled={engine.status !== 'ready' || !fixes?.tried} onClick={() => void saveForecast()}>Save the forecast</Button>
              <span className="note">Save this before you change anything, so you can compare it later.</span></div>}
            {unsaved && <p className="problem" role="alert">{unsaved}</p>}
            <Fold title="Cheapest fix and biggest drop">
              <p>{costs.line}</p>
              {costs.note && <p className="note">{costs.note} <button className="link" onClick={toHours}>Edit the hours</button></p>}
            </Fold>
          </>}
          {unpriced && <Notice bad>{unpriced}</Notice>}
          {working && <p className="progress" role="status"><progress value={old ? undefined : fraction} max={1} aria-label="Replays" />Replaying your log with each fix.</p>}
        </div>
        <Match view={view} pool={pool} />
        {(rows.length > 0 || could.length > 0) && fixes && <>
          <section aria-labelledby="rank-title">
            <h2 id="rank-title">Change in total time, from submit to finish</h2>
            <p className="note">Your own jobs, replayed with one thing changed at a time. Hours are waiting plus running, added up over all jobs. Longer bars mean a bigger change. The cost is what each adds a month.</p>
            <div className="legend"><span><i className="swatch fix" />A fix</span><span><i className="swatch grow" />More GPUs</span>{rows.some((r) => r.total_h <= -.5) && <span><i className="swatch worse" />Later overall</span>}</div>
            <ul className="ranked">{rows.map((r) => (
              <li key={r.id}>
                <span>{r.name}</span>
                <i aria-hidden="true" className={r.total_h < 0 ? 'worse' : r.gpus ? 'grow' : 'fix'} style={{ '--part': Math.abs(r.total_h) / most } as CSSProperties} title={`${r.name}: ${sooner(r.total_h)}`} />
                <span className="cost"><b>{sooner(r.total_h)}</b><small>Waiting {r.words}{month(r.id) !== undefined && `, ${money(month(r.id)!)} a month`}</small></span>
                {r.range && <small className="range">{r.range}</small>}
              </li>
            ))}</ul>
            <Fold title="Show as table"><ScrollableTable className="data stack">
              <TableHeader><TableRow><TableHead scope="col">Fix</TableHead><TableHead align="right" scope="col">Waiting</TableHead><TableHead align="right" scope="col">Running</TableHead><TableHead align="right" scope="col">Submit to finish</TableHead></TableRow></TableHeader>
              <TableBody>{rows.map((r) => <Totals key={r.id} name={r.name} fix={r} now={fixes.now_h} />)}</TableBody>
            </ScrollableTable></Fold>
            {rows.some((r) => r.stopped > 0) && <p className="note">Stopped idle jobs run shorter. That is not counted here as finishing sooner.</p>}
            {rows.filter((r) => r.trade).map((r) => <p key={r.id}>{r.name}: {r.trade}</p>)}
            {fixes.memory && !could.length && <p><b>Sharing a GPU.</b> {fixes.memory.words}</p>}
            {rows.filter((r) => r.pays).map((r) => <p key={r.id}><b>{r.name}{r.hindsight && ', a ceiling'}.</b> {r.pays}</p>)}
            <p className="note">A fix with no new hardware leads when it gets {exact(costs?.enough ?? ENOUGH)} of the biggest drop. You can change that under Edit inputs, Advanced settings.</p>
          </section>
          {could.length > 0 && <Guesses could={could} month={month} measure={fixes.measure} now={fixes.now_h} memory={fixes.memory?.words} />}
          {fixes.caution && <section aria-labelledby="caution-title">
            <h2 id="caution-title">Before you share GPUs</h2>
            <p>{fixes.caution} <a href="#research">About the study</a></p>
          </section>}
          <div className="topics">
          {costs && <Topic id="fix-cost" title="What each fix costs">
            <ScrollableTable className="data stack worded">
              <TableHeader><TableRow><TableHead scope="col">Fix</TableHead><TableHead align="right" scope="col">Waiting</TableHead><TableHead align="right" scope="col">Cost a month</TableHead><TableHead align="right" scope="col">What that covers</TableHead></TableRow></TableHeader>
              <TableBody>{costs.rows.map((r) => (
                <TableRow key={r.id}><RowHead>{r.name}</RowHead><TableCell data-label="Waiting">{r.drop}</TableCell><TableCell data-label="Cost a month">{money(r.month)}</TableCell><TableCell data-label="What that covers">{r.covers}</TableCell></TableRow>
              ))}</TableBody>
            </ScrollableTable>
            {staffed.length > 0 && <>
              <h3 id="staff-title">Staff time</h3>
              <p className="note">These hours are guesses. Put in your own. The price of a GPU is under Edit inputs, Prices.</p>
              <fieldset className="plain assume" disabled={engine.status !== 'ready'}>
                <NumberField label="Staff time" unit="$ / hour" value={costs.wage} min={0} max={100000} onChange={(wage) => setStaff({ wage })} />
                {staffed.map((r) => [['to set up', 0], ['a month', 1]].map(([what, i]) => (
                  <NumberField key={`${r.id}${i}`} label={`${r.name}, ${what}`} unit="hours" value={costs.hours[r.id][i as number]} min={0} max={100000} onChange={(x) => {
                    const pair = [...costs.hours[r.id]] as [number, number]
                    pair[i as number] = x
                    setStaff({ hours: { ...pool.scenario.staff?.hours, [r.id]: pair } })
                  }} />
                )))}
              </fieldset>
            </>}
          </Topic>}
          <Losers fixes={fixes} />
          <Topic id="size" title="Small and large jobs">
            <ScrollableTable className="data stack">
              <TableHeader><TableRow><TableHead scope="col">Fix</TableHead><TableHead align="right" scope="col">One-GPU jobs</TableHead><TableHead align="right" scope="col">Multi-GPU jobs</TableHead><TableHead align="right" scope="col">Range over draws</TableHead><TableHead align="right" scope="col">Periods made worse</TableHead></TableRow></TableHeader>
              <TableBody>{rows.map((r) => (
                <TableRow key={r.id}><RowHead>{r.name}</RowHead><TableCell data-label="One-GPU jobs">{less(r.one_cut)}</TableCell><TableCell data-label="Multi-GPU jobs">{less(r.many_cut)}</TableCell>
                  <TableCell data-label="Range over draws">{r.draws > 1 ? `${less(r.low)} to ${less(r.high)}` : 'Not random'}</TableCell><TableCell data-label="Periods made worse">{r.worse} of {fixes.periods}</TableCell></TableRow>
              ))}</TableBody>
            </ScrollableTable>
            <ul className="plain-list">{[...(fixes.assumed ?? []), ...(fixes.left_out ?? []).map((x) => `${x.name}: ${x.words}`)].map((x) => <li key={x}>{x}</li>)}</ul>
          </Topic>
          <Topic id="effort" title="What each fix would take">
            <dl className="effort">{fixes.effort?.map((x) => <div key={x.name}><dt>{x.name}</dt><dd>{x.words}</dd></div>)}</dl>
            <p><a href={`#pool/${pool.id}/compare`}>Compare the cost of buying, renting and scheduling</a></p>
          </Topic>
          </div>
        </>}
        <div className="topics">
        <Topic id="assume" title="Change what this assumes">
          <fieldset className="plain assume" disabled={engine.status !== 'ready'}>
            {!view.why.held.known && ['low guess', 'high guess'].map((end, i) => <NumberField key={end} label={`GPU time held by idle jobs, ${end}`} unit="%" value={round(idle[i])} min={0} max={50} onChange={(x) => range('idle_range', idle, i, x / 100)} help={i ? 'A Princeton cluster measured 2.8%.' : 'Your log has no GPU use, so this is a guess.'} />)}
            {!view.why.held.known ? ['low guess', 'high guess'].map((end, i) => <NumberField key={end} label={`One-GPU jobs that would share, ${end}`} unit="%" value={round(share[i])} min={0} max={100} onChange={(x) => range('share_range', share, i, x / 100)} />)
              : <NumberField label="One-GPU jobs that would share" unit="%" value={settings.share * 100} min={0} max={100} onChange={(x) => set({ share: x / 100 })} />}
            <NumberField label="How much longer a shared job runs" unit="x" value={typedSlower(settings)} min={1} max={3} onChange={(x) => set(withSlower(settings, x))} onClear={() => set(withSlower(settings, null))} help={slowerHelp(settings)} />
            {fixes?.memory?.checked && <>
              <NumberField label="Memory of one GPU" unit="GB" value={Math.round(settings.gpu_gb ?? fixes.memory.gpu_gb)} min={1} max={100000} onChange={(x) => set({ gpu_gb: x })} help="Taken from your log when it says." />
              <NumberField label="Memory two jobs may use together" unit="%" value={(settings.fill ?? .9) * 100} min={10} max={100} onChange={(x) => set({ fill: x / 100 })} help="Of one GPU, at the peak of each job." />
            </>}
            <NumberField label="Longest a job may wait before it goes ahead of smaller ones" unit="hours" value={settings.patience ?? 24} min={1} max={10000} onChange={(x) => set({ patience: x })} help="Used by smallest jobs first." />
          </fieldset>
        </Topic>
        <Topic id="bounds" title="Limits">
          <ul className="plain-list">{[...view.limits, ...view.warnings].map((x) => <li key={x}>{x}</li>)}</ul>
          <p className="note">{view.credit}</p>
        </Topic>
        </div>
        <section aria-labelledby="keep-title">
          <h2 id="keep-title">Report</h2>
          <p className="note">Why jobs waited and the ranked fixes. CSV and JSON hold every number, with the version, seed and settings. No user names.</p>
          <div className="row">{formats.map((f) => <Button key={f} disabled={engine.status !== 'ready' || working} onClick={() => void save(f)}>Download {formatName(f)}</Button>)}</div>
        </section>
      </>}
    </div>
  )
}

const round = (x: number) => Math.round(x * 1000) / 10
const sooner = (h: number) => (Math.abs(h) < .5 ? 'no change' : `${count(Math.abs(h))} h ${h > 0 ? 'sooner' : 'later'}`)
const change = (h: number) => (Math.abs(h) < .5 ? 'no change' : `${count(Math.abs(h))} h ${h > 0 ? 'more' : 'less'}`)

/** Waiting and running apart, and both together. */
const Totals = ({ name, fix: r, now }: { name: string; fix: Fix; now: number }) => (
  <TableRow><RowHead>{name}{r.later && <small className="never">Jobs finish later overall</small>}</RowHead><TableCell data-label="Waiting">{change(r.waited_h - now)}</TableCell>
    <TableCell data-label="Running">{change(r.run_h)}</TableCell><TableCell data-label="Submit to finish">{sooner(r.total_h)}{r.range && <small>{r.range}</small>}</TableCell></TableRow>
)

/** Fixes that rest on a guess, from the low guess to the high one. */
const Guesses = ({ could, month, measure, now, memory }: { could: Could[]; month: (id: string) => number | undefined; measure: string; now: number; memory?: string }) => (
  <section aria-labelledby="could-title">
    <h2 id="could-title">Could help, but your log cannot show how much</h2>
    <p>These are not ranked, because the answer depends on a guess. The low and high guesses are ours. Change them under Change what this assumes.</p>
    <ScrollableTable className="data stack">
      <TableHeader><TableRow><TableHead scope="col">Fix, and the guess</TableHead><TableHead align="right" scope="col">Waiting</TableHead><TableHead align="right" scope="col">Running</TableHead><TableHead align="right" scope="col">Submit to finish</TableHead></TableRow></TableHeader>
      <TableBody>{could.flatMap((x) => x.ends.map((r) => <Totals key={x.id + r.at} name={`${x.name}, if ${r.guess}`} fix={r} now={now} />))}</TableBody>
    </ScrollableTable>
    {could.map((x) => month(x.id) !== undefined && <p key={x.id}>{x.name}: about {money(month(x.id)!)} a month.</p>)}
    {memory && could.some((x) => x.id === 'share') && <p>Sharing: {memory}</p>}
    <p><b>What to measure.</b> {measure}</p>
  </section>
)

/** Every fix has someone who waits longer. */
function Losers({ fixes }: { fixes: NonNullable<Diagnosed['fixes']> }) {
  const now = fixes.hurt
  const left = (x: number | null, show: (x: number) => string) => (x === null ? 'left out' : show(x))
  const share = (x: number) => (x > 0 && x < .01 ? 'under 1%' : `${Math.round(x * 100)}%`)
  const list = [...fixes.rows.map((r) => ({ name: r.name, hurt: r.hurt })), ...fixes.could.flatMap((x) => x.ends.map((r) => ({ name: `${x.name}, if ${r.guess}`, hurt: r.hurt })))]
  return (
    <Topic id="losers" title="Who waits longer">
      <ScrollableTable className="data stack">
        <TableHeader><TableRow><TableHead scope="col">Fix</TableHead><TableHead align="right" scope="col">Jobs that wait longer</TableHead><TableHead align="right" scope="col">Average wait, largest jobs</TableHead><TableHead align="right" scope="col">95 in 100 jobs wait under</TableHead></TableRow></TableHeader>
        <TableBody>
          <TableRow><RowHead>Today</RowHead><TableCell data-label="Jobs that wait longer">None</TableCell><TableCell data-label="Average wait, largest jobs">{left(now.big_h, span)}</TableCell><TableCell data-label="95 in 100 jobs wait under">{left(now.most_h, span)}</TableCell></TableRow>
          {list.map((r) => (
            <TableRow key={r.name}><RowHead>{r.name}</RowHead><TableCell data-label="Jobs that wait longer">{left(r.hurt.longer, share)}</TableCell>
              <TableCell data-label="Average wait, largest jobs">{left(r.hurt.big_h, (x) => `${span(x)}${now.big_h && now.big_h * 3600 > 60 ? `, ${less(1 - x / now.big_h)}` : ''}`)}</TableCell><TableCell data-label="95 in 100 jobs wait under">{left(r.hurt.most_h, span)}</TableCell></TableRow>
          ))}
        </TableBody>
      </ScrollableTable>
      <p className="note">The largest jobs need a quarter of the pool or more. A job waits longer when it waits over a minute more than in the replay of today. Groups of fewer than 20 jobs, and jobs that the replay gets wrong, are left out.</p>
    </Topic>
  )
}

const less = (x: number | null) => (x === null ? 'not shown' : Math.round(x * 100) === 0 ? 'no change' : `${Math.round(Math.abs(x) * 100)}% ${x > 0 ? 'less' : 'more'}`)
