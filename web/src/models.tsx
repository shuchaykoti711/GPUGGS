import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { API, apiModel, blank, EXAMPLES, fromFile, fromLink, isPublished, MOST, PAPER, save, saved, sourceOf, START, toFile, toLink, type Change, type ChoiceInputs, type ChoiceResult, type Imported, type Limit, type ModelInput } from './choice'
import { count, download, formatName, percent, saveResult, smallEnough } from './format'
import { NumberField } from './inputs'
import { modelMap } from './picture'
import { SaveImage } from './save-image'
import type { Engine } from './useEngine'
import { Button, buttonClass, CheckBoxItem, Fold, Input, Notice, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow, Topic } from './ui'

const PAPER_URL = 'https://arxiv.org/abs/2610.30858v2'
const KWH = 3.6      // MJ
const LIMITS: { key: Limit; label: string; unit: string }[] = [
  { key: 'tasks', label: 'Tasks a day', unit: 'tasks' }, { key: 'energy', label: 'Energy a day', unit: 'kWh' },
  { key: 'budget', label: 'Budget a day', unit: '$' }, { key: 'hours', label: 'Machine-hours a day', unit: 'hours' },
]
const color = (j: number) => `var(--series-${j + 1})`
export const plain = (x: number) => x.toLocaleString('en-US', { maximumFractionDigits: x >= 100 ? 0 : x >= 1 ? 2 : 4 })
const exactly = (x: number) => x.toLocaleString('en-US', { maximumFractionDigits: 3 })
const dollars = (x: number) => `${x < 0 ? '-' : ''}$${Math.abs(x).toLocaleString('en-US', Math.abs(x) < 1000 ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 })}`
const energy = (mj: number) => `${plain(mj / KWH)} kWh (${plain(mj)} MJ)`
const amount = (x: number, unit: string) =>
  unit === 'MJ' ? energy(x) : unit === '$' ? dollars(x) : unit === '$/kWh' ? `${dollars(x)} / kWh` : unit === 'x' ? `${plain(x)}x` : unit === 'share' ? `${(x * 100).toFixed(1)}%` : `${plain(x)} ${unit}`

interface Shown { of: ChoiceInputs; result: ChoiceResult | null; problem: string }
/** Results already worked out, by their inputs. */
const answers = new Map<string, Omit<Shown, 'of'>>(EXAMPLES.map((x) => [JSON.stringify(x.inputs), { result: x.result, problem: '' }]))

/** The comparison in the address, else the saved one, else the first example. visiting: it is not the saved one, so saving waits for a yes. */
function read(): { inputs: ChoiceInputs; damaged: boolean; visiting: boolean } {
  const text = location.hash.slice(1).split('/')[1], mine = saved()
  if (!text) return { inputs: mine ?? START, damaged: false, visiting: false }
  try {
    const inputs = EXAMPLES.find((x) => x.id === text)?.inputs ?? fromLink(text)
    return { inputs, damaged: false, visiting: !!mine && JSON.stringify(mine) !== JSON.stringify(inputs) }
  } catch { return { inputs: mine ?? START, damaged: true, visiting: false } }
}

/** A number that may be left out. */
export function Optional({ label, unit, value, max = 1e9, scale = 1, round, help, onChange }: {
  label: string; unit?: string; value: number | null | undefined; max?: number; scale?: number; round?: boolean; help?: string; onChange: (x: number | null) => void
}) {
  const id = useId()
  // Energy is kept in MJ and typed in kWh, so what is shown is rounded and what is kept is not.
  const times = (x: number) => Number((scale === 1 ? x : x * scale).toPrecision(10)), back = (t: string) => Number((Number(t) / scale).toPrecision(12))
  const shown = value === null || value === undefined ? '' : String(round ? Number(times(value) < 1 ? times(value).toPrecision(4) : times(value).toFixed(2)) : times(value))
  const [text, setText] = useState(shown)
  useEffect(() => { setText((t) => (t.trim() && shown && (Number(t) === Number(shown) || back(t) === value) ? t : shown)) }, [shown])
  const bad = (t: string) => t.trim() !== '' && !(Number(t) >= 0 && Number(t) <= max)
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <span className="with-unit">
        <Input id={id} type="number" inputMode="decimal" step="any" min={0} max={max} value={text} aria-invalid={bad(text)}
          onChange={(e) => {
            const t = e.target.value
            setText(t)
            if (!e.target.validity.badInput && !bad(t)) onChange(t.trim() ? back(t) : null)
          }} />
        {unit && <span className="unit">{unit}</span>}
      </span>
      {bad(text) ? <small className="problem">Use 0 to {count(max)}</small> : help && <small>{help}</small>}
    </div>
  )
}

/** The models' colors mixed by their share of tasks. Undone tasks fade it to dark. */
export function blend(cell: [number, number][]) {
  let mixed = 'var(--bay)', sum = Math.max(0, 1 - cell.reduce((a, [, p]) => a + p, 0))
  for (const [j, p] of cell) {
    sum += p
    mixed = p >= sum - 1e-4 ? color(j) : `color-mix(in oklab, ${color(j)} ${(100 * p / sum).toFixed(1)}%, ${mixed})`
  }
  return mixed
}

function Slider({ label, shown, value, max, step, disabled, help, onChange }: {
  label: string; shown: string; value: number; max: number; step: number; disabled?: boolean; help: string; onChange: (x: number) => void
}) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}: <b>{shown}</b></label>
      <input id={id} type="range" min={0} max={Math.max(max, value)} step={step} value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} />
      <small>{help}</small>
    </div>
  )
}

/** Which model to use for each number of tasks and energy limit. */
function DecisionMap({ result, inputs }: { result: ChoiceResult; inputs: ChoiceInputs }) {
  const [at, setAt] = useState<number | null>(null)
  const { cells, wide, high, most_tasks, most_energy, why } = result.map
  if (!cells) return <p className="note">{why}</p>
  const W = 30, H = 22, width = wide * W, height = high * H
  const { tasks, energy: cap } = inputs.limits
  const words = (cell: [number, number][]) => {
    const undone = 1 - cell.reduce((a, [, p]) => a + p, 0)
    return [...cell.map(([j, p]) => `${percent(p)} ${result.models[j].label}`), ...(undone > 0.005 ? [`${percent(undone)} undone`] : [])].join(', ')
  }
  const spot = at === null ? null : { tasks: most_tasks * ((at % wide) + .5) / wide, energy: most_energy * (Math.floor(at / wide) + .5) / high }
  const used = new Set(cells.flatMap((c) => c.map(([j]) => j)))
  const undone = cells.some((c) => c.reduce((a, [, p]) => a + p, 0) < 0.995)
  const ticks = [0, .25, .5, .75, 1]
  return (
    <figure className="choice-map">
      <ul className="legend">
        {result.models.map((m, j) => used.has(j) && <li key={m.label}><span className="swatch" style={{ background: color(j) }} />{m.label}</li>)}
        {undone && <li><span className="swatch" style={{ background: 'var(--bay)' }} />Left undone</li>}
      </ul>
      <svg viewBox={`-120 -14 ${width + 158} ${height + 76}`} role="img" aria-label="Map of the best model for each number of tasks and energy limit. The table below gives the numbers.">
        <g onPointerLeave={() => setAt(null)}>
          {cells.map((cell, i) => {
            const x = (i % wide) * W, y = Math.floor(i / wide) * H
            return (
              <g key={i} onPointerEnter={() => setAt(i)} onPointerDown={() => setAt(i)}>
                <rect x={x} y={y} width={W + .3} height={H + .3} style={{ fill: blend(cell) }} />
                {at === i && <rect x={x + 1} y={y + 1} width={W - 2} height={H - 2} fill="none" stroke="var(--ink)" strokeWidth="2" />}
              </g>
            )
          })}
        </g>
        {ticks.map((t) => <text key={`x${t}`} x={t * width} y={height + 24} textAnchor="middle">{plain(t * most_tasks)}</text>)}
        {ticks.map((t) => <text key={`y${t}`} x={-8} y={t * height + 6} textAnchor="end">{(t * most_energy / KWH).toLocaleString('en-US', { maximumFractionDigits: most_energy / KWH < 10 ? 2 : most_energy / KWH < 1000 ? 1 : 0 })}</text>)}
        <text x={width / 2} y={height + 52} textAnchor="middle">Tasks a day</text>
        <text transform={`translate(-96 ${height / 2}) rotate(-90)`} textAnchor="middle">Energy limit, kWh a day</text>
        {tasks !== null && cap !== null && <circle cx={tasks / most_tasks * width} cy={cap / most_energy * height} r="7" fill="var(--ink)" stroke="var(--page)" strokeWidth="3" pointerEvents="none" />}
      </svg>
      <figcaption aria-live="polite">
        {spot ? <>{plain(spot.tasks)} tasks, {energy(spot.energy)}: {words(cells[at!])}.</>
          : <>Blended colors are mixes. Point at the map for the split.{tasks !== null && cap !== null && ' The dot is your limits.'}</>}
        {' '}The map is the theoretical best, for tasks that can be split. The recommendation above is in whole tasks.
      </figcaption>
    </figure>
  )
}

/** On a narrow screen the split tasks and the published range move under each row. */
function Measures({ result, inputs }: { result: ChoiceResult; inputs: ChoiceInputs | null }) {
  const { models, best } = result
  const hours = models.some((m) => m.per.hour !== null), ranges = models.some((m) => m.range)
  const cell = (key: 'task' | 'hour' | 'mj', j: number) => {
    const x = models[j].per[key]
    return <TableCell>{x === null ? <span className="tag">not known</span> : <>{best[key] === j && <span className="most">Most</span>}{best[key] === j ? <b>{dollars(x)}</b> : dollars(x)}</>}</TableCell>
  }
  const range = (r: number[]) => `$${r[0].toFixed(1)} to $${r[1].toFixed(1)}`
  return (
    <ScrollableTable className="data measures">
        <TableHeader><TableRow>
          <TableHead scope="col">Model and machine</TableHead><TableHead align="right" scope="col">Tasks a day</TableHead><TableHead align="right" scope="col">Per task</TableHead><TableHead align="right" scope="col">Per MJ</TableHead>{hours && <TableHead align="right" scope="col">Per machine-hour</TableHead>}
          <TableHead align="right" scope="col" className="extra">If tasks could be split</TableHead>{ranges && <TableHead align="right" scope="col" className="extra">Published range per MJ</TableHead>}
        </TableRow></TableHeader>
        {models.map((m, j) => (
          <TableBody key={m.label}>
            <TableRow>
              <RowHead><span className="swatch" style={{ background: color(j) }} />{m.label}{inputs && <small className="never">{sourceOf(inputs.models[j])}</small>}{m.never && <small className="never">Never the best pick</small>}</RowHead>
              <TableCell>{m.whole ? <b>{count(m.whole)}</b> : 0}</TableCell>
              {cell('task', j)}{cell('mj', j)}{hours && cell('hour', j)}
              <TableCell className="extra theory">{exactly(m.tasks)}</TableCell>{ranges && <TableCell className="extra">{m.range ? range(m.range) : ''}</TableCell>}
            </TableRow>
            <TableRow className="below"><TableCell colSpan={hours ? 5 : 4}>If tasks could be split: {exactly(m.tasks)}.{m.range && ` Published range per MJ: ${range(m.range)}.`}</TableCell></TableRow>
          </TableBody>
        ))}
      </ScrollableTable>
  )
}

/** Where the dollar values come from. Each fact is in arXiv 2610.30858v2: section 2 and appendix D.1. */
function Source({ published, typed }: { published: boolean; typed: boolean }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return <>
    <button className="link" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>Where does this come from?</button>
    <span id={id} className="source-of" hidden={!open}>
      {published && <>
        Expert time x the median hourly wage for that job, minus the cost of running the model. A task counts only when an AI judge says the work
        wins or ties with an expert's. The judge agreed with human reviewers on 23 of 32 comparisons, all of GLM 5.2's work.{' '}
      </>}
      {typed && <>For models you entered: success rate x the expert time and pay you entered, minus the cost of running the model. </>}
      This is not income.
    </span>
  </>
}

function Limits({ result, inputs, set }: { result: ChoiceResult; inputs: ChoiceInputs; set: (part: Partial<ChoiceInputs>) => void }) {
  const { limits, total, whole } = result
  const short = (x: number) => String(Number(x.toPrecision(4)))
  return (
    <>
      <ScrollableTable className="data stack">
          <TableHeader><TableRow><TableHead scope="col">Limit</TableHead><TableHead align="right" scope="col">Used</TableHead><TableHead align="right" scope="col">Value of a little more<small className="never">In theory, if tasks could be split</small></TableHead><TableHead align="right" scope="col">Raise it by</TableHead><TableHead align="right" scope="col">Actual gain<small className="never">In whole tasks</small></TableHead></TableRow></TableHeader>
          <TableBody>
            {limits.map((x) => {
              const { label, unit } = LIMITS.find((l) => l.key === x.limit)!
              const power = x.limit === 'energy', size = power ? KWH : 1      // MJ in one of the units shown
              const one = { tasks: 'task', energy: 'kWh', budget: '$1', hours: 'hour' }[x.limit]
              const step = power ? short(x.step / size) : String(x.step)
              return (
                <TableRow key={x.limit}>
                  <RowHead>{label}{x.full && <small className="never">Used up</small>}</RowHead>
                  <TableCell data-label="Used">{unit === '$' ? dollars(x.whole_used) : exactly(x.whole_used / size)} of {power ? `${exactly(x.cap / size)} kWh` : amount(x.cap, unit)}{power && <small className="never">{exactly(x.whole_used)} of {exactly(x.cap)} MJ</small>}</TableCell>
                  <TableCell data-label="Value of a little more">{dollars(x.worth * size)} per {one}{power && <small className="never">{dollars(x.worth)} per MJ</small>}{x.full && !x.worth && limits.length > 1 && <small className="never">More of this alone adds nothing</small>}</TableCell>
                  <TableCell data-label="Raise it by"><Input type="number" aria-label={`Raise ${label.toLowerCase()} by`} min={0} step="any" defaultValue={step} key={inputs.raise[x.limit]}
                    onBlur={(e) => { const t = e.target.value, n = Number(t); if (t === step) return; if (t && n >= 0 && n <= 1e9) set({ raise: { ...inputs.raise, [x.limit]: Number((n * size).toPrecision(12)) } }); else e.target.value = step }}
                    onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} /> <span className="unit">{unit}</span>{power && <small className="never">{plain(x.step)} MJ</small>}</TableCell>
                  <TableCell data-label="Actual gain">{x.gain_exact ? dollars(x.gain) : <>{dollars(x.gain_low)} to {dollars(x.gain_high)}<small className="never">Not proved closer</small></>}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </ScrollableTable>
      <p className="line">
        Upper bound: {dollars(total)} a day, if tasks could be split. The whole tasks above are worth {dollars(whole.worth)}. {whole.words}{whole.proved ? '' : `, at most ${dollars(whole.gap)} a day short`}.
      </p>
    </>
  )
}

function Changes({ rows, wide }: { rows: Change[]; wide: number }) {
  const end = (x: Change['below'], unit: string) => x ? <>{amount(x.at, unit)}<small className="never">{x.words}</small></> : <span className="tag">no change</span>
  return (
    <ScrollableTable className="data changes stack">
        <TableHeader><TableRow><TableHead scope="col">Input</TableHead><TableHead align="right" scope="col">Now</TableHead><TableHead align="right" scope="col">Changes below</TableHead><TableHead align="right" scope="col">Changes above</TableHead><TableHead align="right" scope="col">Moved {wide}% either way</TableHead></TableRow></TableHeader>
        <TableBody>
          {rows.map((c) => (
            <TableRow key={c.key}>
              <RowHead>{c.label}</RowHead><TableCell data-label="Now">{amount(c.now, c.unit)}</TableCell><TableCell data-label="Changes below">{end(c.below, c.unit)}</TableCell><TableCell data-label="Changes above">{end(c.above, c.unit)}</TableCell>
              <TableCell data-label={`Moved ${wide}%`}>{c.holds === null ? <span className="tag">it is 0</span> : c.holds ? 'Answer holds' : <b>Answer changes</b>}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </ScrollableTable>
  )
}

function ModelForm({ m, n, focus, change, remove }: { m: ModelInput; n: number; focus?: boolean; change: (part: Partial<ModelInput>) => void; remove?: () => void }) {
  const published = isPublished(m)
  // Behind an API only the price and the results are visible.
  const api = m.machine === API && m.energy_kj == null && m.seconds == null
  const text = (key: 'name' | 'machine', label: string, example: string) => (
    <label className="field"><span>{label}</span><Input type="text" value={m[key]} maxLength={80} placeholder={example} autoComplete="off" autoFocus={focus && key === 'name'} onChange={(e) => change({ [key]: e.target.value })} /></label>
  )
  const rest = <>
    <Optional label="Energy per task" unit="kWh" value={m.energy_kj} scale={1 / KWH / 1000} round help={m.energy_kj == null ? 'Blank means unknown.' : `${plain(m.energy_kj / 1000)} MJ`} onChange={(energy_kj) => change({ energy_kj, range: null })} />
    {!published && <>
      <Optional label="Machine time per task" unit="seconds" value={m.seconds} onChange={(seconds) => change({ seconds })} />
      {m.cost === null && !api && <Optional label="Machine price" unit="$ / hour" value={m.machine_price} help="Used with the time when cost is blank." onChange={(machine_price) => change({ machine_price })} />}
      <Optional label="Tasks tested" value={m.tested} onChange={(tested) => change({ tested })} />
    </>}
  </>
  return (
    <fieldset className="model">
      <legend><span className="swatch" style={{ background: color(n) }} />Model {n + 1}<span className="from">{sourceOf(m)}</span></legend>
      {text('name', 'Model', 'Name')}{!api && text('machine', 'Machine', '8x H100')}
      {published
        ? <Optional label="Value per task" unit="$" value={m.value} onChange={(value) => change({ value, range: null })} />
        : <Optional label="Success rate" unit="%" value={m.success} scale={100} max={100} onChange={(success) => change({ success })} />}
      <Optional label={api ? 'Price per task' : 'Cost per task'} unit="$" value={m.cost} onChange={(cost) => change({ cost, range: null })} />
      {api ? <>
        <p className="note">Energy is blank because the API does not report it. Blank means unknown, so the energy limit is off for this comparison.</p>
        <Fold title="I know more about it"><div className="knobs">{text('machine', 'Machine', '8x H100')}{rest}</div></Fold>
      </> : rest}
      {remove && <Button type="button" look="quiet" onClick={remove}>Remove</Button>}
    </fieldset>
  )
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return <section aria-labelledby={id}><h2 id={id}>{title}</h2>{children}</section>
}

/** Compares AI models by what limits the person using them. Everything is worked out in src/gpuggs/modelchoice.py. */
export function ModelsPage({ engine }: { engine: Engine }) {
  const [start] = useState(read)
  const [inputs, setInputs] = useState(start.inputs)
  const touched = useRef(false)      // only what someone changed is saved, never an example or a link they looked at
  const edit = (x: ChoiceInputs | ((old: ChoiceInputs) => ChoiceInputs)) => { touched.current = true; setInputs(x) }
  const [damaged, setDamaged] = useState(start.damaged)
  const [visiting, setVisiting] = useState(start.visiting)
  const [note, setNote] = useState<{ text: string; bad?: boolean; undo?: ChoiceInputs } | null>(null)
  const [shown, setShown] = useState<Shown>({ of: start.inputs, result: null, problem: '' })
  const [imported, setImported] = useState<Imported | null>(null)
  const [added, setAdded] = useState(-1)      // the form to start typing in
  const [copied, setCopied] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const own = useRef<HTMLDivElement>(null)
  const { ask, status, failure } = engine
  const example = inputs.models === PAPER.models
  // Which inputs a result belongs to is kept with it, so an old one can never pass for the current one.
  const known = answers.get(JSON.stringify(inputs))
  const { of, result, problem } = known ? { of: inputs, ...known } : shown
  const working = of !== inputs && status !== 'failed'

  useEffect(() => {
    const go = () => {
      if (!/^#models(\/|$)/.test(location.hash)) return
      const got = read()
      touched.current = false
      setInputs(got.inputs); setDamaged(got.damaged); setVisiting(got.visiting); setImported(null); setNote(null)
    }
    addEventListener('hashchange', go)
    return () => removeEventListener('hashchange', go)
  }, [])

  // The address always holds every input, so reloading or sharing it gives the same page.
  useEffect(() => {
    setCopied('')
    const text = EXAMPLES.find((x) => x.inputs === inputs)?.id ?? toLink(inputs)
    if (touched.current && !visiting && !save(inputs)) setNote({ text: 'Not saved. This browser blocks storage. Use Export to keep these numbers.', bad: true })
    const timer = setTimeout(() => {
      if (/^#models(\/|$)/.test(location.hash)) history.replaceState(null, '', `#models/${text}`)
    }, 150)
    return () => clearTimeout(timer)
  }, [inputs, visiting])

  useEffect(() => {
    const text = JSON.stringify(inputs), before = answers.get(text)
    if (before) return setShown({ of: inputs, ...before })
    if (status !== 'ready') return
    let live = true
    // Waiting this long skips the steps of a drag or a typed number. The worker drops any that still pile up.
    const timer = setTimeout(() => void ask('choose', text).then((reply) => {
      if (reply === null) return
      const got = JSON.parse(reply) as { error: string } | { error: null; result: ChoiceResult }
      const answer = got.error === null ? { result: got.result, problem: '' } : { result: null, problem: got.error }
      answers.set(text, answer)
      if (answers.size > 30) answers.delete(answers.keys().next().value!)
      if (live) setShown({ of: inputs, ...answer })
    }), 60)
    return () => { live = false; clearTimeout(timer) }
  }, [inputs, status, ask])

  const keep = async (form: 'csv' | 'json') => {
    const text = await ask('export', JSON.stringify({ tool: 'choose', inputs, form }))
    if (text) saveResult('gpuggs-models-results', form, text)
  }
  const set = (part: Partial<ChoiceInputs>) => edit((x) => ({ ...x, ...part }))
  const setModel = (i: number, part: Partial<ModelInput>) => edit((x) => ({ ...x, models: x.models.map((m, j) => (j === i ? { ...m, ...part, ...(m.from && Object.keys(part).some((k) => k !== 'name' && k !== 'machine') && { from: 'edited' as const }) } : m)) }))
  const bring = async (files: File[]) => {
    if (!files.length) return
    const text = await ask('summaries', JSON.stringify(await Promise.all(files.map(async (f) => ({ name: f.name, text: await f.text() })))))
    if (text === null) return
    const got = JSON.parse(text) as Imported
    setImported(got)
    if (got.models.length) edit((x) => ({ ...x, models: [...(x.models === PAPER.models ? [] : x.models.filter((m) => m.name || m.cost !== null)), ...got.models.map((m) => ({ ...m.row, from: 'measured' as const }))].slice(0, MOST) }))
  }
  const copy = async () => {
    const link = `${location.href.split('#')[0]}#models/${toLink(inputs)}`
    try { await navigator.clipboard.writeText(link); setCopied('Link copied. Anyone with it can see these numbers.') } catch { setCopied('Copy the address of this page instead.') }
  }

  /** Replace everything with a comparison from a file, with a way back. */
  const load = async (f?: File) => {
    if (!f) return
    try {
      smallEnough(f)
      const got = fromFile(await f.text())
      setNote({ text: 'Imported.', undo: inputs }); setImported(null); setVisiting(false); edit(got)
    } catch (e) { setNote({ text: (e as Error).message, bad: true }) }
  }

  const waiting = !result && !problem
  const main = result?.changes.filter((c) => /^(limit|all|boost):/.test(c.key)) ?? []
  const rest = result?.changes.filter((c) => !/^(limit|all|boost):/.test(c.key)) ?? []
  const small = result?.models.filter((m) => m.sure) ?? []
  const typed = !inputs.models.every(isPublished)
  return (
    <main className="models">
      <h1>Balancing models</h1>
      <p className="lead">Split the work between a big model and a small one.</p>
      {damaged && <Notice bad>This link is damaged, so {saved() ? 'your own comparison' : 'the example'} is shown.</Notice>}
      {visiting && <Notice>
        This is not your saved comparison. Yours is untouched. <button className="link" onClick={() => { location.hash = '#models' }}>Open mine</button> or{' '}
        <button className="link" onClick={() => { touched.current = true; setVisiting(false) }}>save this one instead</button>.
      </Notice>}
      <div className="both with-map">
      <div className={`choice reply${working ? ' working' : ''}`} aria-live="polite">
        {working && result && <p className="calculating">Calculating. Below is your earlier result.</p>}
        {result && <>
          <p className="pick">{result.action}</p>
          <p className="assumes">{result.assumes}</p>
          {(result.why || result.turn) && <p className="sum">{result.why} {result.turn}</p>}
          <p className="note">
            {dollars(result.whole.worth)} a day, estimated from benchmark tasks. <Source published={result.models.some((m) => m.success === null)} typed={result.models.some((m) => m.success !== null)} />
          </p>
          <p className="note">
            {result.whole.words}{result.whole.proved ? ' in whole tasks' : ''}.{' '}
            {example && <>The starting numbers come from the <a href={PAPER_URL} target="_blank" rel="noreferrer">Joules to GDP</a> paper, Table 23, arXiv 2610.30858v2, 2 November 2026. They were measured on large servers.</>}
          </p>
          {(inputs === START || inputs === PAPER) && <p className="line">{inputs === START
            ? <a href="#models/paper">See it with {energy(PAPER.limits.energy!)}</a> : <a href="#models/energy">See it with {energy(START.limits.energy!)}</a>}</p>}
        </>}
        {result && <SaveImage name="models" disabled={working || !!problem} picture={() => ({
          tool: 'Balancing models', action: result.action, assumes: result.assumes, chart: modelMap(result, of, blend),
          fact: `${result.why} ${result.turn} ${dollars(result.whole.worth)} a day, estimated from benchmark tasks. This is not income.`.trim(),
          tag: EXAMPLES.some((x) => x.inputs === of) ? 'Example data, from arXiv 2610.30858' : of.models === PAPER.models ? 'Published results, arXiv 2610.30858' : of.models.some(isPublished) ? 'Published and entered numbers' : 'Entered numbers',
        })} />}
        {problem && <Notice bad>{problem}</Notice>}
        {status === 'failed' && <Notice bad>The engine did not load, so only the example works.{of !== inputs && ' The results shown are not for your numbers.'} {failure}</Notice>}
        <p className="line"><button className="link" onClick={() => own.current?.scrollIntoView()}>Use your own numbers</button></p>
        {waiting && status !== 'failed' && <p className="note">{status === 'ready' ? 'Calculating.' : 'Loading the engine. This takes a few seconds the first time.'}</p>}
      </div>

      {result && <div className={`choice${working ? ' working' : ''}`}>
        <Section id="map-title" title="Best model at each limit">
          <DecisionMap result={result} inputs={inputs} />
        </Section>
      </div>}
      </div>

      <Section id="limits-in" title="Your limits">
        <p className="note">Leave a limit blank if you never reach it.{inputs.models.some(isPublished) && ' The published energy covers GPU, CPU and memory. Building overhead, such as cooling, is not counted.'}</p>
        <div className="knobs">
          {LIMITS.map(({ key, label, unit }) => result?.off[key]
            ? <div className="field" key={key}><span>{label}</span><small>{result.off[key]}</small></div>
            : <Optional key={key} label={label} unit={unit} value={inputs.limits[key]} {...(key === 'energy' && { scale: 1 / KWH, round: true, help: inputs.limits.energy === null ? undefined : `${plain(inputs.limits.energy)} MJ` })}
                onChange={(x) => set({ limits: { ...inputs.limits, [key]: x } })} />)}
        </div>
        <Fold className="advanced" title="Advanced settings">
        <div className="knobs">
          <Slider label="Value of a success" shown={`${inputs.scale.toFixed(2)}x`} value={inputs.scale} max={3} step={.05} help="1 is expert time at the median wage." onChange={(scale) => set({ scale })} />
          <Slider label="Review cost per task" shown={dollars(inputs.review)} value={inputs.review} max={100} step={1} help="Checking each result by hand. The paper leaves this out." onChange={(x) => set({ review: x })} />
          <Slider label="Cost of a missed failure" shown={dollars(inputs.missed)} value={inputs.missed} max={200} step={1} disabled={!typed}
            help={typed ? 'Paid each time a task fails.' : 'Off here. The paper gives a value per task and no success rate.'} onChange={(x) => set({ missed: x })} />
          <div className="field">
            <CheckBoxItem checked={inputs.own_machine} onChange={(on) => set({ own_machine: on, electricity: 0 })} label="I run my own machine, and my costs leave out power" />
            {inputs.own_machine
              ? <Slider label="Electricity" shown={`${dollars(inputs.electricity)} / kWh`} value={inputs.electricity} max={1} step={.01} help="Added to the cost of every task." onChange={(electricity) => set({ electricity })} />
              : <small>Cloud prices already include power.</small>}
          </div>
        </div>
        </Fold>
      </Section>

      {result && <div className={`choice${working ? ' working' : ''}`}>
        {working && <p className="calculating">Calculating. Below is your earlier result.</p>}
        <div className="topics">
        <Topic id="measures" title={result.models.some((m) => m.per.hour !== null) ? 'Three ways to rank them' : 'Two ways to rank them'}>
          <p className="note">What a finished task is worth, estimated from benchmark tasks, minus the cost of running, reviewing and failing.</p>
          <Measures result={result} inputs={of.models.length === result.models.length ? of : null} />
          {result.models.some((m) => m.range) && <p className="note">The published ranges describe value per MJ as one ratio. They are not used in the answer.</p>}
          {result.notes.filter((x) => !Object.values(result.off).includes(x)).map((x) => <p className="note" key={x}>{x}</p>)}
        </Topic>
        <Topic id="limits" title="What limits you">
          <p className="note">Dollar values a day, estimated from benchmark tasks.</p>
          <Limits result={result} inputs={inputs} set={set} />
        </Topic>
        <Topic id="changes" title="What would change the answer">
          <p className="note">Each input is moved alone, until a different set of models gets tasks. This assumes tasks can be split. In whole tasks the change can come slightly sooner or later.</p>
          <div className="knobs"><NumberField label="Move every input by" unit="%" value={inputs.percent} min={0} max={100} onChange={(x) => set({ percent: x })} /></div>
          <Changes rows={main} wide={result.percent} />
          <Fold title="Cost, energy, time and success rate of each model"><Changes rows={rest} wide={result.percent} /></Fold>
          {small.map((m) => (
            <p className="line" key={m.label}>
              {m.label} was tested on {m.sure!.tested} tasks. Its success rate is likely between {percent(m.sure!.low)} and {percent(m.sure!.high)} (90% range).{' '}
              {m.sure!.holds ? 'The answer is the same at both ends.' : `At the low end the answer is ${m.sure!.then[0]}. At the high end it is ${m.sure!.then[1]}.`}
            </p>
          ))}
        </Topic>
        </div>
      </div>}

      <div ref={own}><Section id="own-title" title="Your own numbers">
        <p className="note">Up to {MOST} models. Type them in, or load summary.json from ipw run or ipw bench, one file per model. Files stay on this computer.</p>
        <div className="row">
          <Button onClick={() => { setImported(null); setNote({ text: 'Started empty.', undo: inputs }); set({ models: [blank(), blank()] }) }}>Start empty</Button>
          <Button disabled={inputs.models.length >= MOST} onClick={() => { setAdded(inputs.models.length); set({ models: [...inputs.models, blank()] }) }}>Add a model</Button>
          <Button disabled={inputs.models.length >= MOST} onClick={() => { setAdded(inputs.models.length); set({ models: [...inputs.models, apiModel()] }) }}>Add an API model</Button>
          {inputs !== START && <Button onClick={() => { setImported(null); touched.current = false; setVisiting(!!saved()); setInputs(START) }}>Back to the example</Button>}
        </div>
        <Fold title="Load, save or share">
        <div className="row">
          <Button disabled={status !== 'ready'} onClick={() => file.current?.click()}>Load summary.json</Button>
          <input ref={file} hidden type="file" multiple accept=".json,application/json" onChange={(e) => { void bring([...e.target.files ?? []]); e.target.value = '' }} />
          <Button onClick={() => void copy()}>Copy link</Button>
          <Button onClick={() => download('gpuggs-models.json', 'application/json', toFile(inputs))}>Export</Button>
          {(['csv', 'json'] as const).map((f) => <Button key={f} disabled={!result || status !== 'ready'} onClick={() => void keep(f)}>Results as {formatName(f)}</Button>)}
          <label className={buttonClass()}>Import<input type="file" accept=".json,application/json" onChange={(e) => { void load(e.target.files?.[0]); e.target.value = '' }} /></label>
        </div>
        <p className="note">Saved in this browser as you type. Export makes a file you can load again here or on another computer. Results hold every number, with the version and your settings.</p>
        </Fold>
        <p role="status" className="note">{copied}</p>
        {note && <p role={note.bad ? 'alert' : 'status'} className={note.bad ? 'problem' : ''}>{note.text}{note.undo && <> <button className="link" onClick={() => { edit(note.undo!); setNote(null) }}>Undo</button></>}</p>}
        {imported && <div className="imported">
          {imported.problems.map((p, i) => <p className="problem" role="alert" key={i}>{p.file}: {p.message}</p>)}
          {imported.warnings.map((w) => <p className="line" key={w}>{w}</p>)}
          {imported.models.map((m, i) => (
            <div key={i}><h3>{m.row.name || m.file}</h3><ul className="plain-list">{m.notes.map((x) => <li key={x}>{x}</li>)}</ul></div>
          ))}
        </div>}
        {example ? <p className="line">The example rows are read only. <button className="link" onClick={() => set({ models: PAPER.models.map((m) => ({ ...m })) })}>Edit a copy</button></p> : <>
          {typed && <div className="knobs">
            <NumberField label="Expert time per task" unit="hours" value={inputs.expert_hours} min={0} max={1e6} onChange={(x) => set({ expert_hours: x })} from={inputs.expert_hours === PAPER.expert_hours ? 'Assumed' : 'You entered'} />
            <NumberField label="Expert pay" unit="$ / hour" value={inputs.wage} min={0} max={1e6} onChange={(x) => set({ wage: x })} from={inputs.wage === PAPER.wage ? 'Assumed' : 'You entered'}
              help={`One success is worth ${dollars(inputs.expert_hours * inputs.wage * inputs.scale)}. Both start as placeholders, so enter your own.`} />
          </div>}
          {problem && <p className="problem">{problem}</p>}
          {inputs.models.map((m, i) => <ModelForm key={i} m={m} n={i} focus={i === added} change={(part) => setModel(i, part)}
            remove={inputs.models.length > 1 ? () => set({ models: inputs.models.filter((_, j) => j !== i) }) : undefined} />)}
        </>}
      </Section></div>

      <Section id="about-title" title="Before you rely on this">
        <ul className="plain-list">
          <li>Every dollar value is estimated from benchmark tasks: expert hours times the median wage. It is not income, profit or measured productivity.</li>
          <li>The paper covers 220 tasks, one AI judge and one agent setup. Its costs are cloud list prices.</li>
          <li>Each row is a model on a machine. Differences come from both.</li>
          <li>Tasks are treated as interchangeable on average. In reality, harder tasks may need the bigger model.</li>
          <li>No AI judge runs in G-PUGGs.</li>
          <li>G-PUGGs is independent. The method builds on published results from <a href="https://arxiv.org/abs/2511.07885" target="_blank" rel="noreferrer">Intelligence Per Watt</a> and <a href={PAPER_URL} target="_blank" rel="noreferrer">Joules to GDP</a>.</li>
        </ul>
      </Section>
    </main>
  )
}
