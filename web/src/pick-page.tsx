import { useEffect, useRef, useState } from 'react'
import { count, download, formatName, saveResult, smallEnough } from './format'
import { Optional } from './models'
import { CASES, FIRST_PICK, BLANK_CSV, madeUp, MOST_TESTED, pickLink, PICKS, readPick, SAMPLE_CSV, savedPick, savePick, untested, type PickInputs, type PickResult, type ReadResults, type Tested } from './pick'
import { planChart } from './picture'
import { SaveImage } from './save-image'
import type { Engine } from './useEngine'
import { Button, buttonClass, CheckBoxItem, Fold, Input, Notice, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow, Topic } from './ui'

const color = (j: number) => `var(--series-${j + 1})`
const whole = (x: number) => `${Math.round(x * 100)}%`
interface Shown { of: PickInputs; result: PickResult | null; problem: string }
/** Results already worked out, by their inputs. */
const answers = new Map<string, Omit<Shown, 'of'>>([...PICKS, ...CASES].map((x) => [JSON.stringify(x.inputs), { result: x.result, problem: '' }]))
const idOf = (x: PickInputs) => [...PICKS, ...CASES].find((y) => JSON.stringify(y.inputs) === JSON.stringify(x))?.id

/** The test in the address, else the saved one, else the first example. visiting: it is not the saved one, so saving waits for a yes. */
function read() {
  const text = location.hash.slice(1).split('/')[1], mine = savedPick()
  if (!text) return { inputs: mine ?? FIRST_PICK, damaged: false, visiting: false }
  try {
    const inputs = [...PICKS, ...CASES].find((x) => x.id === text)?.inputs ?? readPick(text)
    return { inputs, damaged: false, visiting: !!mine && JSON.stringify(mine) !== JSON.stringify(inputs) }
  } catch { return { inputs: mine ?? FIRST_PICK, damaged: true, visiting: false } }
}

function Answer({ r }: { r: PickResult }) {
  return <>
    <p className="pick">{r.action}</p>
    {r.expect && <p className="fact">{r.expect}</p>}
    <p className="sum">{r.verdict}</p>
    {r.risk && <p className="fact">{r.risk}</p>}
    {r.costs && r.costs.rows.some((x) => x.per_1000 !== null) && <p className="fact">
      {r.costs.rows.filter((x) => x.per_1000 !== null).map((x) => `${x.name}: ${x.words}`).join('. ')}. {r.costs.extra}
    </p>}
    <p className="next">Next: {r.next}</p>
    {r.gap && <p className="note">{r.gap.words}</p>}
    {r.warnings.length > 0 && <ul className="warn">{r.warnings.map((x) => <li key={x}>{x}</li>)}</ul>}
    <p className="note">This holds only if your test prompts look like your real tasks.</p>
  </>
}

function Chart({ r }: { r: PickResult }) {
  const parts = [...r.models.map((m, j) => ({ name: m.name, n: r.counts[j], color: color(j) })), { name: 'Left undone', n: r.undone, color: 'var(--bay)' }].filter((x) => x.n)
  return <>
    <div className="plan-bar" aria-hidden="true">{parts.map((x) => <i key={x.name} style={{ flex: `${x.n} 1 0`, background: x.color }} />)}</div>
    <ul className="legend">{parts.map((x) => <li key={x.name}><span className="swatch" style={{ background: x.color }} />{x.name}: {count(x.n)}</li>)}</ul>
    <h3>Likely range of each score</h3>
    <div className="spans">
      {r.models.map((m, j) => (
        <div key={m.name}>
          <p><span>{m.name}</span><span>{m.right} of {m.tested} right, {whole(m.rate)}. Likely {whole(m.low)} to {whole(m.high)}</span></p>
          <div className="track" aria-hidden="true">
            <i style={{ left: `${m.low * 100}%`, width: `${(m.high - m.low) * 100}%`, background: color(j) }} /><b style={{ left: `${m.rate * 100}%` }} />
          </div>
        </div>
      ))}
    </div>
  </>
}

/** Which model to run on a batch of tasks, and whether to test more first. Everything is worked out in src/gpuggs/modelpick.py. */
export function PickPage({ engine }: { engine: Engine }) {
  const [start] = useState(read)
  const [inputs, setInputs] = useState(start.inputs)
  const touched = useRef(false)      // only what someone changed is saved, never an example or a link they looked at
  const [damaged, setDamaged] = useState(start.damaged)
  const [visiting, setVisiting] = useState(start.visiting)
  const [shown, setShown] = useState<Shown>({ of: start.inputs, result: null, problem: '' })
  const [note, setNote] = useState<{ lines: string[]; bad?: boolean; undo?: PickInputs } | null>(null)
  const [copied, setCopied] = useState('')
  const own = useRef<HTMLDivElement>(null)
  const { ask, status, failure } = engine
  const known = answers.get(JSON.stringify(inputs))
  const { of, result, problem } = known ? { of: inputs, ...known } : shown
  const working = of !== inputs && status !== 'failed'

  useEffect(() => {
    const go = () => {
      if (!/^#pick(\/|$)/.test(location.hash)) return
      const got = read()
      touched.current = false
      setInputs(got.inputs); setDamaged(got.damaged); setVisiting(got.visiting); setNote(null)
      scrollTo(0, 0)
    }
    addEventListener('hashchange', go)
    return () => removeEventListener('hashchange', go)
  }, [])

  // The address always holds every input, so reloading or sharing it gives the same page.
  useEffect(() => {
    setCopied('')
    if (touched.current && !visiting && !savePick(inputs)) setNote({ lines: ['Not saved. This browser blocks storage. Use Copy link to keep these numbers.'], bad: true })
    const timer = setTimeout(() => {
      if (/^#pick(\/|$)/.test(location.hash)) history.replaceState(null, '', `#pick/${idOf(inputs) ?? pickLink(inputs)}`)
    }, 150)
    return () => clearTimeout(timer)
  }, [inputs, visiting])

  useEffect(() => {
    const text = JSON.stringify(inputs), before = answers.get(text)
    if (before) return setShown({ of: inputs, ...before })
    if (status !== 'ready') return
    let live = true
    const timer = setTimeout(() => void ask('pick', text).then((reply) => {
      if (reply === null) return
      const got = JSON.parse(reply) as { error: string } | { error: null; result: PickResult }
      const answer = got.error === null ? { result: got.result, problem: '' } : { result: null, problem: got.error }
      answers.set(text, answer)
      if (answers.size > 30) answers.delete(answers.keys().next().value!)
      if (live) setShown({ of: inputs, ...answer })
    }), 60)
    return () => { live = false; clearTimeout(timer) }
  }, [inputs, status, ask])

  const keep = async (form: 'csv' | 'json') => {
    const text = await ask('export', JSON.stringify({ tool: 'pick', inputs, form }))
    if (text) saveResult('gpuggs-which-model', form, text)
  }
  const edit = (part: Partial<PickInputs>) => { touched.current = true; setInputs((x) => ({ ...x, ...part })) }
  // Counts from matched prompts belong to the scores they came with.
  const setModel = (i: number, part: Partial<Tested>) => edit({
    models: inputs.models.map((m, j) => (j === i ? { ...m, ...part } : m)), ...(('right' in part || 'tested' in part) && { matched: null }),
  })
  const load = async (files: File[]) => {
    if (!files.length) return
    try {
      files.forEach((f) => smallEnough(f))
      const text = await ask('results', JSON.stringify(await Promise.all(files.map(async (f) => ({ name: f.name, text: await f.text() })))))
      if (text === null) return
      const got = JSON.parse(text) as { error: string } | { error: null; read: ReadResults }
      if (got.error !== null) return setNote({ lines: [got.error], bad: true })
      const { models, different, matched, notes } = got.read
      setNote({ lines: [`Loaded ${models.length} models.`, ...notes], undo: inputs })
      edit({ models, different, matched })
    } catch (e) { setNote({ lines: [(e as Error).message], bad: true }) }
  }
  const copy = async () => {
    try { await navigator.clipboard.writeText(`${location.href.split('#')[0]}#pick/${pickLink(inputs)}`); setCopied('Link copied. Anyone with it can see these names and numbers.') } catch { setCopied('Copy the address of this page instead.') }
  }

  const made = madeUp(inputs), story = CASES.find((x) => x.id === idOf(inputs))
  return (
    <main className="models">
      <h1>Which model should you run?</h1>
      <p className="lead">For running the same kind of task many times, like labeling 3,000 documents overnight. It is not for casual chat.</p>
      {damaged && <Notice bad>This link is damaged, so {savedPick() ? 'your own test' : 'the example'} is shown.</Notice>}
      {visiting && <Notice>
        These are not your saved numbers. Yours are untouched. <button className="link" onClick={() => { location.hash = '#pick' }}>Open mine</button> or{' '}
        <button className="link" onClick={() => { touched.current = true; setVisiting(false) }}>save these instead</button>.
      </Notice>}
      <div className="both calc">
      <div className="result-side">
      <div className={`choice reply${working ? ' working' : ''}`} aria-live="polite">
        {working && result && <p className="calculating">Calculating. Below is your earlier result.</p>}
        {story && <p className="story"><b>{story.question}</b> {story.story} <small>Made-up numbers.</small></p>}
        {made && !story && <p className="note">Example with made-up scores.</p>}
        {result && <Answer r={result} />}
        {result && <SaveImage name="which-model" disabled={working || !!problem} picture={() => ({
          tool: 'Which model should you run?', action: result.action, assumes: result.verdict, fact: `${result.risk} Next: ${result.next}`.trim(), chart: planChart(result),
          tag: madeUp(of) ? 'Example, made-up scores' : 'Entered test scores',
        })} />}
        {problem && <Notice bad>{problem}</Notice>}
        {status === 'failed' && <Notice bad>The engine did not load, so only the examples work.{of !== inputs && ' The result shown is not for your numbers.'} {failure}</Notice>}
        {!result && !problem && status !== 'failed' && <p className="note">{status === 'ready' ? 'Calculating.' : 'Loading the engine. This takes a few seconds the first time.'}</p>}
        <p className="line to-form"><button className="link" onClick={() => own.current?.scrollIntoView()}>Enter your own test results</button></p>
      </div>

      {result && result.counts.some(Boolean) && <section aria-labelledby="plan-title"><h2 id="plan-title">The plan</h2><Chart r={result} /></section>}

      {result?.costs && <section aria-labelledby="cost-title">
        <h2 id="cost-title">What right answers cost</h2>
        {result.costs.rows.some((x) => x.task !== null) && <ScrollableTable className="data stack worded">
          <TableHeader><TableRow><TableHead scope="col">Model</TableHead><TableHead align="right" scope="col">Per 1,000 right answers</TableHead><TableHead align="right" scope="col">What it pays for</TableHead></TableRow></TableHeader>
          <TableBody>{result.costs.rows.map((x, j) => (
            <TableRow key={x.name}><RowHead><span className="swatch" style={{ background: color(j) }} />{x.name}</RowHead><TableCell data-label="Per 1,000 right answers">{x.words.replace(' per 1,000 right', '')}</TableCell>
              <TableCell data-label="What it pays for">{x.task === null ? 'Enter a price or watts' : x.local ? 'Electricity' : 'The price per prompt'}</TableCell></TableRow>
          ))}</TableBody>
        </ScrollableTable>}
        <p>{result.costs.extra} {result.costs.plan_words}</p>
        {result.costs.notes.map((x) => <p className="note" key={x}>{x}</p>)}
      </section>}

      </div>
      <div ref={own}><section aria-labelledby="test-title">
        <h2 id="test-title">Your test results</h2>
        <p className="note">Have a price or watts? Open Prices, power and more to see what each right answer costs.</p>
        <p className="note">Nothing tested yet: pick 30 real tasks with answers you can check. Run them on each model. Enter the results.</p>
        {inputs.models.map((m, i) => (
          <fieldset className="model test" key={i}>
            <legend><span className="swatch" style={{ background: color(i) }} />Model {i + 1}</legend>
            <label className="field"><span>Name</span><Input type="text" value={m.name} maxLength={60} placeholder={`Model ${i + 1}`} autoComplete="off" onChange={(e) => setModel(i, { name: e.target.value })} /></label>
            <Optional label="Number right" value={m.right} max={1e6} onChange={(right) => setModel(i, { right })} />
            <Optional label="Number tested" value={m.tested} max={1e6} onChange={(tested) => setModel(i, { tested })} />
            <Optional label="Average seconds per prompt" unit="seconds" value={m.seconds} max={1e7} onChange={(seconds) => setModel(i, { seconds })} />
            {inputs.models.length > 2 && <Button type="button" look="quiet" onClick={() => edit({ models: inputs.models.filter((_, j) => j !== i), matched: null })}>Remove</Button>}
          </fieldset>
        ))}
        <h3>The job</h3>
        <div className="knobs">
          <Optional label="Number of tasks" unit="tasks" value={inputs.tasks} onChange={(tasks) => edit({ tasks })} />
          <Optional label="Hours available" unit="hours" value={inputs.hours} max={1e6} help={inputs.hours === null ? 'Blank means no time limit.' : 'On one machine, one prompt at a time.'} onChange={(hours) => edit({ hours })} />
        </div>
        <Fold className="advanced" open={[inputs.kwh, inputs.budget, inputs.energy, ...inputs.models.flatMap((m) => [m.price, m.watts])].some((x) => x !== null)} title="Prices, power and more">
          <div className="knobs">
            <Optional label="Price of electricity" unit="$ / kWh" value={inputs.kwh} max={1000} help="For models on your own computer. Your power bill has it." onChange={(kwh) => edit({ kwh })} />
            <Optional label="Money limit" unit="$" value={inputs.budget} help="Needs a price per prompt, or watts, for each model." onChange={(budget) => edit({ budget })} />
            <Optional label="Energy limit" unit="kWh" value={inputs.energy} help="Needs watts and seconds for each model." onChange={(energy) => edit({ energy })} />
          </div>
          <div className="knobs">
            {inputs.models.map((m, i) => <div className="fields" key={i}>
              <Optional label={`${m.name || `Model ${i + 1}`}: price per prompt`} unit="$" value={m.price} max={1e6} onChange={(price) => setModel(i, { price })} />
              <Optional label={`${m.name || `Model ${i + 1}`}: watts while running`} unit="W" value={m.watts} max={1e7} onChange={(watts) => setModel(i, { watts })} />
            </div>)}
          </div>
          <div className="fields">
            <CheckBoxItem checked={inputs.different} onChange={(on) => edit({ different: on, matched: null })} label="The models got different prompts" />
            <CheckBoxItem checked={inputs.judged} onChange={(on) => edit({ judged: on })} label="An AI judge gave the scores" />
          </div>
        </Fold>
        <div className="row tools">
          <Button disabled={inputs.models.length >= MOST_TESTED} onClick={() => edit({ models: [...inputs.models, untested()], matched: null })}>Add a model</Button>
          <Button onClick={() => { setNote({ lines: ['Started empty.'], undo: inputs }); edit({ ...FIRST_PICK, models: [untested(), untested()], tasks: null, hours: null }) }}>Start empty</Button>
          {!idOf(inputs) && <Button onClick={() => { location.hash = `#pick/${PICKS[0].id}` }}>See the example</Button>}
        </div>
        <Fold title="Load, save or share">
        <div className="row tools">
          {status === 'ready'
            ? <label className={buttonClass()}>Load results<input type="file" multiple accept=".csv,.json,text/csv,application/json" onChange={(e) => { void load([...e.target.files ?? []]); e.target.value = '' }} /></label>
            : <Button disabled>Load results</Button>}
          <Button onClick={() => void copy()}>Copy link</Button>
          {(['csv', 'json'] as const).map((f) => <Button key={f} disabled={!result || !!problem || status !== 'ready'} onClick={() => void keep(f)}>Results as {formatName(f)}</Button>)}
        </div>
        <p className="note">
          Load one CSV with the columns prompt, model, right and seconds, or one summary.json from Intelligence Per Watt for each model. Get a{' '}
          <button className="link" onClick={() => download('test-results.csv', 'text/csv', BLANK_CSV)}>blank CSV</button> or a{' '}
          <button className="link" onClick={() => download('example-test-results.csv', 'text/csv', SAMPLE_CSV)}>filled sample</button>. Files stay on this computer. Links hold
          names and numbers, never prompts or answers.
        </p>
        </Fold>
        <p role="status" className="note">{copied}</p>
        {note && <div role={note.bad ? 'alert' : 'status'} className={note.bad ? 'problem' : ''}>
          {note.lines.map((x) => <p key={x}>{x}</p>)}
          {note.undo && <button className="link" onClick={() => { edit(note.undo!); setNote(null) }}>Undo</button>}
        </div>}
      </section></div>
      </div>

      <div className="topics">
      <Topic id="cases" title="You can often pick a plan before you know which model is more accurate">
        <p className="note">Made-up scores. Big got 21 of 24 right at 40 seconds each. Small got 18 of 24 at 12 seconds. There are 8 hours on one machine.</p>
        <ScrollableTable className="data cases">
            <TableHeader><TableRow><TableHead scope="col">Tasks to do</TableHead><TableHead align="right" scope="col">Best plan</TableHead><TableHead align="right" scope="col">Need more testing</TableHead></TableRow></TableHeader>
            <TableBody>
              {PICKS.map(({ id, inputs: x, result: r }) => (
                <TableRow key={id}>
                  <RowHead><a href={`#pick/${id}`}>{count(x.tasks!)}</a></RowHead><TableCell>{r.action}</TableCell>
                  <TableCell>{r.state === 'enough' ? <><b>No.</b> {r.verdict}</> : <><b>Yes.</b> The best plan could change to {r.other}. Being wrong costs at most about {Math.round(r.at_risk)} correct answers.</>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </ScrollableTable>
      </Topic>

      <Topic id="method" title="How this works">
        <ul className="plain-list">
          <li>The plan is the split of whole tasks that should get the most right answers within your limits, going by your test scores.</li>
          <li>The likely range of each score is a 90% Wilson range. The fewer prompts you test, the wider it is.</li>
          <li>The plan is checked with every model at the low end, the measured score and the high end, in every combination. If it stays best, you know enough to pick a plan. Moving a few tasks to fill leftover time does not count as a new plan.</li>
          <li>The risk is the most right answers the plan could miss in any of those combinations.</li>
          <li>The number of extra prompts is an estimate. It keeps your scores the same and adds 8 prompts at a time until the plan stops changing.</li>
          <li>
            {result?.gap?.p != null
              ? <>For two models tested on the same prompts, only the prompts where they differ count. An exact two-sided sign test gives p = {result.gap.p.toFixed(3)}. Below 0.10 is called clear.</>
              : <>For two models, the gap between scores gets a Newcombe range built from the two Wilson ranges. If it includes zero, you cannot yet say which model is more accurate. A CSV with the same prompts for both models uses an exact sign test instead.</>}
          </li>
          <li>Cost per right answer is the cost of one task divided by the score. A price per prompt counts first. Without one, it is watts x seconds x the price per kWh.</li>
          <li>This is a cautious range check, not a probability.</li>
          <li>Time assumes one prompt at a time on one machine.</li>
        </ul>
      </Topic>

      <Topic id="tools" title="To run the test">
        <ul className="plain-list">
          <li><a href="https://github.com/SupermodularAI/local_bench" target="_blank" rel="noreferrer">local_bench</a> tests the models already on your computer for speed, memory and quality. It can use your own tasks.</li>
          <li><a href="https://pypi.org/project/evalsize/" target="_blank" rel="noreferrer">evalsize</a> works out how many prompts you need to tell two models apart.</li>
        </ul>
        <p className="note">Both are separate projects.</p>
      </Topic>
      </div>
    </main>
  )
}
