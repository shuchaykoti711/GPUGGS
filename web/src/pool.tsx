import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { flushSync } from 'react-dom'
import { assignColors, complete, cutoffOf, demandTitle, ENOUGH, exact, download, formatName, formats, gridIndex, hours, leadOf, money, rate, readScenario, short, smallEnough, when } from './format'
import { WorkloadSource } from './importer'
import { HOUR_HELP, Inputs, Locked, NumberField } from './inputs'
import { baseOf, fixFirst, headline, mainAnswer, type Pool, type Pools, type Run } from './pools'
import type { Story } from './examples'
import { BacktestView, BreakEven, DecisionMap, MarginalView, Outcomes } from './results'
import type { Scenario, View } from './types'
import { ENGINE, EXAMPLE, type Engine } from './useEngine'
import { optionMap } from './picture'
import { SaveImage } from './save-image'
import { FixFirst, gain, Verdict } from './verdict'
import { caveats, FixTab, hasStarts, WhyTab, type Costs, type WaitingState } from './waiting'
import { Watch } from './watch'
import { Button, buttonClass, Choice, Input, Notice, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow, Tabs, TabsContent, TabsList, TabsTrigger } from './ui'

/** Until the engine has accepted this pool it still holds the example, and a report would be of that. */
export const canReport = (e: Pick<Engine, 'status' | 'running' | 'invalid' | 'valid'>) => e.status === 'ready' && !e.running && !e.invalid && e.valid > 0

export const TABS = [['why', 'Why we wait'], ['fix', 'Which fix'], ['overview', 'Overview'], ['watch', 'Watch'], ['compare', 'Compare'], ['history', 'History'], ['accuracy', 'Accuracy'], ['report', 'Report']] as const
export type Tab = (typeof TABS)[number][0]
interface Session { waiting: WaitingState; costs: Costs; open: boolean; chooseLog(file: File): void; reuseLog(): void }

export function PoolPage({ pool, story, tab: asked, store, engine, session, demand, setDemand }: {
  pool: Pool; story: Story | null; tab: Tab | null; store: Pools; engine: Engine; session: Session; demand: string; setDemand: (d: string) => void
}) {
  const logged = pool.scenario.workload.kind === 'import' && hasStarts(engine)
  const tab = asked && (logged || (asked !== 'why' && asked !== 'fix')) ? asked : logged ? 'why' : 'overview'
  const [inputs, setInputs] = useState(() => innerWidth >= 1200 && tab !== 'watch' && tab !== 'why' && tab !== 'fix')
  const [explore, setExplore] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [fileProblem, setFileProblem] = useState('')
  const { scenario } = pool
  const change = (s: Scenario) => store.change(pool.id, s)
  const runs = store.runs.filter((r) => r.pool === pool.id)
  const synthetic = useRef(EXAMPLE.workload)
  if (scenario.workload.kind === 'synthetic') synthetic.current = scenario.workload
  const { view, checked, status } = engine
  const lost = session.open && scenario.workload.kind === 'import' && !engine.log && !engine.readingLog && tab !== 'history'
  const waiting = status !== 'ready' || !session.open
  const main = engine.stale || engine.invalid ? null : mainAnswer(pool, view, scenario.v)

  useEffect(() => {
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape' && !e.defaultPrevented && innerWidth < 1200) setInputs(false) }
    addEventListener('keydown', close)
    return () => removeEventListener('keydown', close)
  }, [])

  const loadFile = async (file?: File) => {
    if (!file) return
    try { smallEnough(file); change({ ...complete(readScenario(await file.text()), EXAMPLE), name: scenario.name }); setFileProblem('') } catch (e) { setFileProblem((e as Error).message) }
  }
  /** Open the inputs at what the answer assumes: the speedup, or the value of an hour. */
  const wanted = useRef<Element | null>(null)      // what had the focus when a locked field was asked for
  const editOptions = () => {
    setInputs(true)
    setTimeout(toField)
  }
  const toField = () => {
    const hour = document.querySelector<HTMLInputElement>('#hour input')
    if (hour && view && !view.speedup?.[gridIndex(view, scenario.v)]) return land(hour)
    const group = document.querySelector('#options'), top = group?.querySelector('button')
    if (!group || !top) return
    if (top.ariaExpanded === 'false') flushSync(() => top.click())
    group.scrollIntoView({ block: 'start' })
    land(group.querySelector<HTMLElement>('[data-kind="optimize"] input') ?? top)
  }
  const land = (field: HTMLElement) => {
    if (field.matches(':disabled')) { wanted.current = document.activeElement; field.scrollIntoView({ block: 'center' }) } else field.focus()
  }
  // The fields unlock when the engine is ready. Go there then, unless the person has moved on.
  useEffect(() => {
    if (waiting || !wanted.current) return
    const still = wanted.current === document.activeElement
    wanted.current = null
    if (still) toField()
  }, [waiting])
  const copy = async () => { location.hash = `#pool/${await store.duplicate(pool.id)}` }

  return (
    <div className={inputs ? 'workspace with-inputs' : 'workspace'}>
      <main>
        <div className="bar top">
          <Name key={scenario.name} name={scenario.name} rename={(name) => change({ ...scenario, name })} />
          <span className="state" role="status">{store.trouble ? 'Not saved' : store.saving ? 'Saving' : 'Saved'}</span>
          <div className="row">
            {leaving ? <>
              <Button look="danger" onClick={() => { store.remove(pool.id); location.hash = '#' }}>Delete pool and history</Button>
              <Button onClick={() => setLeaving(false)}>Keep it</Button>
            </> : <>
              <Button onClick={() => void copy()}>Duplicate</Button>
              <Button onClick={() => setLeaving(true)}>Delete</Button>
              <Button aria-expanded={inputs} onClick={() => setInputs(!inputs)}>{inputs ? 'Hide inputs' : 'Edit inputs'}</Button>
            </>}
          </div>
        </div>
        <Tabs value={tab} onValueChange={(to) => { location.hash = `#pool/${pool.id}/${to}` }} activationMode="manual">
        <TabsList aria-label="Pool">
          {TABS.filter(([id]) => logged || (id !== 'why' && id !== 'fix')).map(([id, name]) => <TabsTrigger key={id} value={id} text={<>{name}{id === 'history' && runs.length > 0 && <small>{runs.length}</small>}</>} />)}
        </TabsList>
        <TabsContent value={tab}>
        {story && (tab === 'watch' || tab === 'overview' || tab === 'why' || tab === 'fix') && <p className="story">{story.question && <><b>{story.question}</b>{' '}</>}{story.story} {tab === 'watch' && story.watch} <small>Made-up data.</small></p>}
        {lost && <div className="empty">
          <p>This pool uses a job log that is not in this browser. Backups leave logs out, so choose the file again to run it.</p>
          <label className={buttonClass()}>Choose job log<input type="file" accept=".csv,.txt,.tsv,text/*" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) session.chooseLog(f) }} /></label>
        </div>}
        {engine.invalid && session.open && !lost && !engine.log?.error && <Notice bad>These inputs cannot be used: {engine.invalid.replace(/\.$/, '')}.{view ? ' The results below are from the last inputs that worked.' : ''}</Notice>}
        {engine.log?.error && <Notice bad>The job log cannot be used. {engine.log.error}</Notice>}
        {status === 'failed' && <Notice bad>The engine did not load, so nothing new can be simulated. Saved results still open. Reload the page to try again. ({engine.failure})</Notice>}
        {tab === 'history' ? <History runs={runs} current={scenario} store={store} restore={(s) => change({ ...s, name: scenario.name })} />
          : !session.open ? null
            : tab === 'why' ? <WhyTab main={main} pool={pool} store={store} state={session.waiting} edit={() => setInputs(true)} />
              : tab === 'fix' ? <FixTab main={main} pool={pool} store={store} engine={engine} state={session.waiting} costs={session.costs} />
            : view ? <Results warn={caveats(session.waiting.view)} tab={tab} pool={pool} view={{ ...view, ...checked }} engine={engine} explore={explore} setExplore={setExplore} demand={demand} setDemand={setDemand} change={change} editOptions={editOptions} />
              : !lost && !engine.invalid && status !== 'failed' && <FirstRun engine={engine} old={pool.old === true} />}
        </TabsContent>
        </Tabs>
      </main>

      {inputs && (
        <aside aria-label="Inputs">
          <div className="bar"><h2>Inputs</h2><Button className="done" onClick={() => setInputs(false)}>Done</Button></div>
          {status === 'loading' && <p className="note" role="status">The engine is loading. Inputs unlock in a few seconds.</p>}
          <Locked value={waiting}>
            <Inputs scenario={scenario} base={baseOf(pool)} measured={view && !engine.stale ? view.options.map((o) => o.measured) : []} change={change} workload={
              <WorkloadSource key={scenario.workload.kind} scenario={scenario} change={change} engine={engine} synthetic={synthetic.current}
                chooseLog={(f) => { setExplore(false); session.chooseLog(f) }} stored={pool.logName} reuseLog={session.reuseLog} />} />
            <fieldset className="plain row files" disabled={waiting}>
              <Button onClick={() => download('scenario.json', 'application/json', JSON.stringify(scenario, null, 2))}>Export inputs</Button>
              <label className={buttonClass()}>Import inputs<input type="file" accept=".json,application/json" onChange={(e) => { void loadFile(e.target.files?.[0]); e.target.value = '' }} /></label>
            </fieldset>
            {fileProblem && <p className="problem" role="alert">{fileProblem}</p>}
          </Locked>
        </aside>
      )}
    </div>
  )
}

/** The pool's name, edited in place. Enter or leaving the field keeps it. */
function Name({ name, rename }: { name: string; rename: (name: string) => void }) {
  const [text, setText] = useState(name)
  const keep = () => { const t = text.trim(); if (t && t !== name) rename(t); else setText(name) }
  return (
    <Input className="name" aria-label="Pool name" value={text} maxLength={60} styles={{ '--letters': Math.max(6, text.length) } as CSSProperties} onChange={(e) => setText(e.target.value)} onBlur={keep}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setText(name) }} />
  )
}

function FirstRun({ engine: e, old }: { engine: Engine; old: boolean }) {
  const step = old ? 'Updating this report' : e.status === 'loading' ? 'Loading the engine' : e.readingLog ? 'Reading the job log' : 'Simulating the first years of this queue'
  return (
    <div className="first-run" role="status">
      <h1>{step}</h1>
      <progress value={e.status === 'ready' && !e.readingLog ? Math.min(1, e.fraction * 30) : undefined} max={1} aria-label="Progress" />
      <p className="note">Results appear here and get finer up to 60 simulated years. You can open other pages while it runs.</p>
    </div>
  )
}

function Results({ warn, tab, pool, view, engine, explore, setExplore, demand, setDemand, change, editOptions }: {
  warn: string[]; tab: Tab; pool: Pool; view: View; engine: Engine; explore: boolean; setExplore: (x: boolean) => void
  demand: string; setDemand: (d: string) => void; change: (s: Scenario) => void; editOptions: () => void
}) {
  const { scenario } = pool
  const k = gridIndex(view, scenario.v)
  const s = view.scenarios.find((x) => x.name === demand) ?? view.scenarios.find((x) => x.multiplier === 1) ?? view.scenarios[0]
  const today = view.scenarios.find((x) => x.multiplier === 1)
  const colorsBefore = useRef<Record<string, number>>({})
  const colors = useMemo(() => (colorsBefore.current = assignColors(colorsBefore.current, view.options)), [view.options])
  const dollars = view.advice !== 'none' || explore
  const name = (id: string | null) => (id ? short(id, view.options.find((o) => o.id === id)!.kind) : 'None')
  const old = engine.stale && !engine.invalid
  const best = s.options.find((o) => o.id === s.cells[k].best), lead = s.options.find((o) => o.id === leadOf(s.cells[k]))
  const first = fixFirst(pool)
  return (
    <div className={old ? 'results stale' : 'results'} aria-busy={old}>
      {tab === 'overview' && <>
        <div className="answer">
          {rough(engine, view) && <p className="rough">Rough first result from {view.replicates} simulated years. It gets finer in a few seconds.</p>}
          {first ? <FixFirst lead={first} pool={pool.id} second={view.advice === 'full' ? view.action?.[k]?.do ?? null : null} />
            : view.advice === 'full' ? <Verdict view={view} k={k} edit={editOptions} />
            : <h1>{view.advice === 'results' ? 'Rough match only' : 'No dollar advice for this log'}</h1>}
          {first && warn.map((x) => <p className="line" key={x}><b>{x}</b></p>)}
          {view.advice === 'full' && view.faster?.[k] && <p className="without">{view.faster[k]}</p>}
          <p className="line">
            {view.advice === 'full' ? view.answer[k]
              : view.advice === 'results' ? 'The engine reproduces this pool only roughly, so there is no headline recommendation. Read the results below with care.' : view.reliability.reason}
          </p>
          {view.advice === 'full' && view.scope && <p className="line">{view.scope}</p>}
          {view.advice === 'results' && <p className="line">{view.reliability.reason}</p>}
          {view.quality && view.quality.full_weeks < 4 && <p className="line">The log has {view.quality.full_weeks} full weeks and needs 4.</p>}
          {view.advice === 'none' && !explore && <Button onClick={() => setExplore(true)}>Explore anyway</Button>}
          {view.advice === 'none' && explore && <p className="line">Exploration only. Do not base a purchase on these numbers.</p>}
          <Progress engine={engine} view={view} />
          {view.advice === 'full' && view.action?.[k] && <SaveImage name={scenario.name} disabled={old || !!engine.invalid || rough(engine, view)} picture={() => ({
            tool: `GPU queue: ${scenario.name}`, tag: madeFrom(pool), chart: optionMap(view, k, colors),
            ...(first ? { action: first.do, assumes: first.gain, fact: `Of buying, renting and scheduling: ${view.action![k]!.do}` }
              : { action: view.action![k]!.do, assumes: view.action![k]!.if, fact: gain(view, k) }),
          })} />}
        </div>
        {dollars && <Ways view={view} k={k} described={scenario.workload.kind === 'synthetic'} />}
        {dollars && <>
          <div className="mapped">
          <DecisionMap view={view} k={k} demand={s.name} colors={colors} onSelect={(d, v) => { setDemand(d); if (v !== scenario.v) change({ ...scenario, v }) }} />
          <p className="picked">
            <b>Selected: {demandTitle(s.name)} at {rate(view.v_grid[k])} an hour.</b>{' '}
            {!best ? `No listed option stays below ${exact(cutoffOf(view))} busy.`
              : s.overloaded ? `${best.id} costs least. ${s.level === 'over' ? 'Demand exceeds what the current pool can do.' : 'The current pool has little headroom.'}`
                : best.kind === 'keep' ? 'Nothing beats keeping the current pool.'
                  : lead && lead !== best ? `${lead.id} comes first, worth about ${money(lead.by_v[k].net!)} a month more than changing nothing with no new hardware. ${best.id} gains the most, ${money(best.by_v[k].net!)}.`
                    : `${best.id} is best, worth about ${money(best.by_v[k].net!)} a month more than changing nothing.`}{' '}
            <a href={`#pool/${pool.id}/compare`}>Compare all options</a>
          </p>
          </div>
          <section aria-labelledby="change-title">
            <h2 id="change-title">What would change the answer</h2>
            <p className="note">This and the two tables below go by gain alone. A fix with no new hardware leads when it gets {exact(view.enough ?? ENOUGH)} of the best gain. You can change that under Edit inputs, Advanced settings.</p>
            <ul className="plain-list">{view.changes[k].map((x) => <li key={x}>{x}</li>)}</ul>
          </section>
          {view.prices && <section aria-labelledby="prices-title">
            <h2 id="prices-title">If prices change</h2>
            <p className="note">The best option at each demand if one price were different. Bold is a change from now.</p>
            <ScrollableTable className="data">
                <TableHeader><TableRow><TableHead scope="col">Price</TableHead>{view.scenarios.map((x) => <TableHead align="right" scope="col" key={x.name}>{x.multiplier === 1 ? 'Today' : x.name}</TableHead>)}</TableRow></TableHeader>
                <TableBody>{view.prices[k].map((x) => (
                  <TableRow key={x.what + (x.case ?? '') + x.price}>
                    <RowHead>{x.what} {x.price}{(x.now || x.case) && <small className="never">{x.now ? 'Now' : x.case}</small>}</RowHead>
                    {x.best.map((b, i) => <TableCell key={i}>{b === view.scenarios[i].cells[k].best ? name(b) : <b>{name(b)}</b>}</TableCell>)}
                  </TableRow>
                ))}</TableBody>
              </ScrollableTable>
          </section>}
          <BreakEven view={view} k={k} name={name} />
        </>}
      </>}
      {tab === 'watch' && !old && mainAnswer(pool, view, scenario.v) && <p className="line"><b>What to do: {mainAnswer(pool, view, scenario.v)}</b> <a href={`#pool/${pool.id}/overview`}>See why</a></p>}
      {tab === 'watch' && <Watch engine={engine} view={view} best={today ? leadOf(today.cells[k]) : null} />}
      {tab === 'compare' && (dollars ? <>
        <div className="field at">
          <label htmlFor="at">Future demand</label>
          <Choice id="at" value={s.name} onChange={setDemand} options={view.scenarios.map((x) => [x.name, x.name === 'same' ? 'Same as today' : `${x.name} jobs`])} />
        </div>
        {scenario.workload.kind === 'import' && <NumberField label="Value of getting one job's result an hour sooner" unit="$" value={scenario.v} min={0} max={1e6} onChange={(v) => change({ ...scenario, v })} help={HOUR_HELP} />}
        <Outcomes view={view} s={s} k={k} colors={colors} />
        <MarginalView view={view} s={s} k={k} />
      </> : <Notice>Dollar results are hidden. This log does not support them. Open Accuracy for the reason.</Notice>)}
      {tab === 'accuracy' && <>
        <BacktestView view={view} />
        <section aria-labelledby="limits-title">
          <h2 id="limits-title">Limits</h2>
          <ul className="plain-list">{view.limits.map((x) => <li key={x}>{x}</li>)}</ul>
        </section>
      </>}
      {tab === 'report' && <section aria-labelledby="report-title">
        <h2 id="report-title">Report</h2>
        <p className="note">All results at {rate(view.v_grid[k])} per hour, for every demand level, with inputs, limits and the seed to repeat it. CSV and JSON hold every number for every value of an hour.</p>
        <div className="row">
          {formats.map((f) => (
            <Button key={f} disabled={old || !canReport(engine)} onClick={() => engine.report(f, first)}>Download {formatName(f)}</Button>
          ))}
        </div>
      </section>}
    </div>
  )
}

/** Fixing the queue, renting and buying side by side, in dollars a month. */
function Ways({ view, k, described }: { view: View; k: number; described: boolean }) {
  const rows = view.ways?.[k]
  if (!rows?.length) return null
  const steady = rows.some((r) => r.gain !== null)
  return (
    <section aria-labelledby="ways-title">
      <h2 id="ways-title">Fix, rent or buy, in dollars a month</h2>
      <ScrollableTable className="data stack">
        <TableHeader><TableRow><TableHead scope="col">Way</TableHead>{steady && <TableHead align="right" scope="col">Better off</TableHead>}<TableHead align="right" scope="col">Added cost</TableHead><TableHead align="right" scope="col">Average wait</TableHead></TableRow></TableHeader>
        <TableBody>{rows.map((r) => (
          <TableRow key={r.name}>
            <RowHead>{r.name}<small className="never">{r.option ?? r.why}</small></RowHead>
            {steady && <TableCell data-label="Better off">{r.gain === null ? 'None' : money(r.gain)}</TableCell>}
            <TableCell data-label="Added cost">{r.cost === null ? 'None' : money(r.cost)}</TableCell>
            <TableCell data-label="Average wait">{r.wait_h === null ? 'None' : hours(r.wait_h)}</TableCell>
          </TableRow>
        ))}</TableBody>
      </ScrollableTable>
      {view.options.filter((o) => o.commit).map((o) => <p key={o.id}><b>{o.id}.</b> {o.commit!.words}</p>)}
      <p className="note">
        The best listed option of each kind at today's demand. {steady && `Better off is hours saved at ${rate(view.v_grid[k])} an hour, minus the added cost. `}
        {described && 'This is less certain than using a job log, because the jobs are described and not recorded.'}
      </p>
    </section>
  )
}

/** Where a pool's numbers come from, for a picture that travels without the page. */
function madeFrom({ id, base, scenario }: Pool) {
  if ((base ?? id).startsWith('example')) return 'Example data'
  return `${scenario.workload.kind === 'import' ? 'From a job log' : 'Jobs described by hand'}${scenario.prices_are_example ? ', example prices' : ''}`
}

/** Before the first full batch the averages rest on very few simulated years. */
const rough = (e: Engine, view: View) => e.running && !e.stale && view.replicates > 0 && view.replicates < Math.min(view.first_batch, view.replicates_planned)

function Progress({ engine: e, view }: { engine: Engine; view: View }) {
  if (e.status !== 'ready' || (!e.running && !e.stale)) return <p className="progress">From {view.replicates} simulated years per option.</p>
  return (
    <p className="progress" role="status">
      <progress value={e.fraction} max={1} aria-label="Simulation progress" />
      {e.stale ? 'Simulating your change. The results shown are from before it.' : `${view.replicates} of ${view.replicates_planned} simulated years so far.`}
    </p>
  )
}

/** Every finished result, with what was changed to get it. */
function History({ runs, current, store, restore }: { runs: Run[]; current: Scenario; store: Pools; restore: (s: Scenario) => void }) {
  if (!runs.length) return <p className="empty">Results are kept here. The first one appears when the simulation finishes.</p>
  return (
    <ol className="history">
      {runs.map((r, i) => {
        const x = r.summary, now = JSON.stringify({ ...r.scenario, name: '' }) === JSON.stringify({ ...current, name: '' })
        return (
          <li key={r.id}>
            <time dateTime={new Date(r.at).toISOString()}>{when(r.at)}</time>
            <div>
              <h2>{headline(x)}</h2>{r.engine !== ENGINE && <p className="note">From an earlier version of G-PUGGs. The answer now may differ.</p>}
              {x.advice === 'full' && x.assumes && <p className="note">{x.assumes}</p>}
              {x.advice === 'full' && x.move && <p>
                {x.overloaded ? `Adds ${money(x.cash!)} a month in cost, with a ${hours(x.wait!)} average wait.`
                  : x.net ? `${money(x.net)} a month better off. The wait goes from ${hours(x.waitNow!)} to ${hours(x.wait!)}.` : `The average wait stays at ${hours(x.waitNow!)}.`}
              </p>}
              {r.changes.length ? <ul className="changed">{r.changes.map((c) => <li key={c}>{c}</li>)}</ul> : <p className="note">{i === runs.length - 1 ? 'First result' : 'No input changed'}</p>}
              <Note key={r.note} text={r.note} keep={(t) => store.note(r.id, t)} />
            </div>
            {now ? <span className="note">Current</span> : <Button onClick={() => restore(r.scenario)}>Go back to this</Button>}
          </li>
        )
      })}
    </ol>
  )
}

function Note({ text, keep }: { text: string; keep: (t: string) => void }) {
  const [now, setNow] = useState(text)
  return <Input className="memo" type="text" aria-label="Note" placeholder="Add a note" maxLength={300} value={now} onChange={(e) => setNow(e.target.value)} onBlur={() => keep(now.trim())}
    onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} />
}
