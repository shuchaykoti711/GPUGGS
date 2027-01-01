import { createContext, useContext, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { CUTOFF, demandName, ENOUGH, STAFF } from './format'
import type { OptionInput, Scenario, View, Workload } from './types'
import { EXAMPLE, SOURCES } from './useEngine'
import { Button, CheckBoxItem, Choice, Fold, Input } from './ui'

export const HOUR_HELP = 'People often keep working while a job waits, so this is usually well below hourly pay. If unsure, see which answers hold across the whole map.'
const Source = ({ of: x }: { of: (typeof SOURCES)['gpu'] }) => (
  <div className="source">
    <small>{x.text}</small>
    <Fold title="Prices seen">
      <ul className="plain-list">{x.listings.map((i) => (
        <li key={i.url}><a href={i.url} target="_blank" rel="noreferrer">{i.seller}</a>: {i.price}. {i.item}. {i.status}. Seen {i.seen}.</li>
      ))}</ul>
    </Fold>
  </div>
)

const problemWith = (text: string, min: number, max: number, whole?: boolean) => {
  const x = Number(text)
  return !text.trim() || !Number.isFinite(x) ? 'Enter a number'
    : x < min || x > max ? `Use ${min} to ${max}` : whole && !Number.isInteger(x) ? 'Use a whole number' : ''
}

/** Keeps what the person types. Passes a value on only when it is a number in range. */
export function NumberField({ label, unit, value, min, max, step = 'any', whole, onChange, onClear, help, from }: {
  label: string; unit?: string; /** Null shows an empty field. Only with onClear. */ value: number | null; min: number; max: number; step?: number | 'any'; whole?: boolean
  onChange: (x: number) => void; /** The field may be left empty. */ onClear?: () => void; help?: string; from?: string
}) {
  const id = useId()
  const clean = value === null ? '' : String(Number(value.toPrecision(10)))
  const [text, setText] = useState(clean)
  useEffect(() => { setText((t) => (clean && t.trim() && Number(t) === Number(clean) ? t : clean)) }, [clean])
  const empty = (t: string) => !!onClear && !t.trim()
  const problem = empty(text) ? '' : problemWith(text, min, max, whole)
  return (
    <div className="field">
      <label htmlFor={id}>{label}{from && <span className="from">{from}</span>}</label>
      <span className="with-unit">
        <Input
          id={id} type="number" inputMode="decimal" value={text} min={min} max={max} step={step} aria-invalid={!!problem}
          aria-describedby={problem || help ? `${id}-note` : undefined}
          onChange={(e) => {
            setText(e.target.value)
            if (empty(e.target.value) && e.target.validity.valid) onClear!()
            else if (!problemWith(e.target.value, min, max, whole)) onChange(Number(e.target.value))
          }}
        />
        {unit && <span className="unit">{unit}</span>}
      </span>
      {(problem || help) && <small id={`${id}-note`} className={problem ? 'problem' : ''}>{problem || help}</small>}
    </div>
  )
}

/** True while the engine loads. The fields are off, and the sections still open and close. */
export const Locked = createContext(false)
function Group({ title, open, id, children }: { title: string; open?: boolean; id?: string; children: ReactNode }) {
  return <Fold className="group" id={id} open={open} title={title}><fieldset className="plain fields" disabled={useContext(Locked)}>{children}</fieldset></Fold>
}

const ADD: { label: string; make: OptionInput }[] = [
  { label: 'Buy', make: { kind: 'buy', add_gpus: 3 } },
  { label: 'Rent', make: { kind: 'rent', max_wait_h: 12 } },
  { label: 'Optimize', make: { kind: 'optimize', speedup: 1.5, share: 1, hours: 160, wage: 100 } },
]

/** A committed rental starts empty, because its price has no honest default. */
function AddCommit({ add, full }: { add: (o: OptionInput) => void; full: boolean }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState({ price: '', gpus: '', months: '' })
  const id = useId()
  if (!open) return <Button disabled={full} onClick={() => setOpen(true)}>Add committed rental</Button>
  const fields = [['price', 'Price', '$ / GPU-hour', 0, 1e4, false], ['gpus', 'GPUs', 'GPUs', 1, 512, true], ['months', 'Length', 'months', 1, 240, true]] as const
  const ready = fields.every(([key, , , min, max, whole]) => !problemWith(text[key], min, max, whole))
  return (
    <form className="fields" onSubmit={(e) => {
      e.preventDefault()
      if (!ready) return
      add({ kind: 'commit', price_per_gpu_hour: Number(text.price), gpus: Number(text.gpus), months: Number(text.months) })
      setText({ price: '', gpus: '', months: '' }); setOpen(false)
    }}>
      <p className="note">Cloud GPUs you pay for every hour, used or not. They join your pool at the speed of your own.</p>
      {fields.map(([key, label, unit, min, max, whole]) => {
        const problem = text[key] && problemWith(text[key], min, max, whole)
        return (
          <div className="field" key={key}>
            <label htmlFor={id + key}>{label}</label>
            <span className="with-unit"><Input id={id + key} type="number" inputMode="decimal" step="any" value={text[key]} aria-invalid={!!problem} onChange={(e) => setText({ ...text, [key]: e.target.value })} /><span className="unit">{unit}</span></span>
            {problem && <small className="problem">{problem}</small>}
          </div>
        )
      })}
      <div className="row"><Button disabled={!ready || full}>Add</Button><button type="button" className="link" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  )
}

/** Where a number comes from: as it was at the start, or typed. */
const origin = (now: unknown, start: unknown, was = 'Assumed') => (JSON.stringify(now) === JSON.stringify(start) ? was : 'You entered')

type Optimize = Extract<OptionInput, { kind: 'optimize' }>
type Found = View['options'][number]['measured']
/** The speedup of an option: typed, or worked out by the engine from runtimes measured before and after. */
function Speedup({ option: o, found, start, set }: { option: Optimize; found: Found; start?: Optimize; set: (part: Partial<Optimize>) => void }) {
  const [rows, setRows] = useState<[string, string][] | null>(() => o.measured?.map(([a, b]) => [String(a), String(b)]) ?? null)
  const sent = useRef(JSON.stringify(o.measured ?? null))
  useEffect(() => {       // inputs replaced from outside, such as by going back in the history
    const text = JSON.stringify(o.measured ?? null)
    if (text !== sent.current) { sent.current = text; setRows(o.measured?.map(([a, b]) => [String(a), String(b)]) ?? null) }
  }, [o.measured])
  const good = (x: string) => Number(x) > 0 && Number(x) <= 1e5
  const update = (next: [string, string][]) => {
    setRows(next)
    const full = next.filter(([a, b]) => good(a) && good(b)).map(([a, b]) => [Number(a), Number(b)] as [number, number])
    const measured = full.length ? full : null
    sent.current = JSON.stringify(measured)
    set({ measured })
  }
  if (!rows) return <>
    <NumberField label="Speed up code by" unit="x" value={o.speedup} min={1.01} max={1000} onChange={(x) => set({ speedup: x })} from={origin(o.speedup, start?.speedup)} help="A guess is listed but never the answer. Enter times you measured to let it be." />
    <button type="button" className="link" onClick={() => setRows([['', '']])}>Use measured runtimes</button>
  </>
  return (
    <fieldset className="runs">
      <legend>Hours for the same job, before and after<span className="from">Measured</span></legend>
      {rows.map(([a, b], i) => (
        <span className="with-unit" key={i}>
          {([0, 1] as const).map((side) => (
            <Input key={side} type="number" inputMode="decimal" step="any" min={0} aria-label={`Job ${i + 1}, hours ${side ? 'after' : 'before'}`} value={side ? b : a}
              aria-invalid={!!(side ? b : a) && !good(side ? b : a)} onChange={(e) => update(rows.map((r, j) => (j === i ? (side ? [r[0], e.target.value] : [e.target.value, r[1]]) : r)))} />
          ))}
          {rows.length > 1 && <Button type="button" look="quiet" aria-label={`Remove job ${i + 1}`} onClick={() => update(rows.filter((_, j) => j !== i))}>Remove</Button>}
        </span>
      ))}
      <small>{found ? `${found.speedup}x: total hours before over total hours after, ${found.runs} job${found.runs > 1 ? 's' : ''}.` : o.measured ? 'Working it out.' : `Until a job is filled in, ${o.speedup}x is used.`} Time the same jobs both ways.</small>
      <div className="row">
        <Button type="button" disabled={rows.length >= 50} onClick={() => setRows([...rows, ['', '']])}>Add a job</Button>
        <button type="button" className="link" onClick={() => { sent.current = 'null'; setRows(null); set({ measured: null, ...(found && { speedup: found.speedup }) }) }}>Type a speedup</button>
      </div>
    </fieldset>
  )
}

/** A low and a high price around the one in use. */
function Range({ label, unit, price, value, max, onChange }: { label: string; unit: string; price: number; value?: [number, number] | null; max: number; onChange: (x: [number, number] | null) => void }) {
  return <>
    <CheckBoxItem checked={!!value} onChange={(on) => onChange(on ? [Number((price * 0.75).toPrecision(3)), Number((price * 1.25).toPrecision(3))].map((x, i) => (i ? Math.max(x, price) : Math.min(x, price))) as [number, number] : null)} label={label} />
    {value && <>
      <NumberField label="Low" unit={unit} value={value[0]} min={0} max={price} onChange={(x) => onChange([x, value[1]])} from="You entered" />
      <NumberField label="High" unit={unit} value={value[1]} min={price} max={max} onChange={(x) => onChange([value[0], x])} from="You entered" />
    </>}
  </>
}

export function Inputs({ scenario: s, base, measured = [], change, workload }: {
  scenario: Scenario; /** What the pool started from. */ base: Scenario; measured?: Found[]; change: (s: Scenario) => void; workload?: ReactNode
}) {
  const set = <K extends keyof Scenario>(key: K, part: Partial<Scenario[K]>) => change({ ...s, [key]: { ...(s[key] as object), ...part } })
  const setOption = (i: number, part: object) => change({ ...s, options: s.options.map((o, j) => (j === i ? { ...o, ...part } as OptionInput : o)) })
  const setDemand = (i: number, percent: number) =>
    change({ ...s, demand: s.demand.map((d, j) => (j === i ? { name: demandName(percent), multiplier: 1 + percent / 100 } : d)) })
  /** A new price stays inside its low and high, by moving whichever is in the way. */
  const around = (range: [number, number] | null | undefined, price: number): [number, number] | null => (range ? [Math.min(range[0], price), Math.max(range[1], price)] : null)
  const setRange = (key: 'gpu' | 'cloud', x: [number, number] | null) => change({ ...s, price_range: { ...s.price_range, [key]: x } })
  const priced = <K extends 'ownership' | 'cloud'>(key: K, part: Partial<Scenario[K]>) =>
    change({ ...s, [key]: { ...s[key], ...part },
      ...(s.price_range && { price_range: {
        gpu: around(s.price_range.gpu, (part as Partial<Scenario['ownership']>).price ?? s.ownership.price),
        cloud: around(s.price_range.cloud, (part as Partial<Scenario['cloud']>).price_per_gpu_hour ?? s.cloud.price_per_gpu_hour) } }),
      prices_are_example: false, prices_as_of: new Date().toISOString().slice(0, 10) })
  const dated = `${s.prices_are_example ? 'Example prices' : 'Prices you set'}, ${s.prices_as_of}.`
  const w = s.workload
  const setWork = (part: Partial<Extract<Workload, { kind: 'synthetic' }>>) => change({ ...s, workload: { ...w, ...part } as Workload })
  const bw = base.workload.kind === 'synthetic' ? base.workload : null
  const mixTotal = w.kind === 'synthetic' ? w.gpu_mix.reduce((a, [, p]) => a + p, 0) : 1

  return (
    <>
      <Group title="Your jobs" open>
        {workload}
        {w.kind === 'synthetic' && <>
          <NumberField label="How busy the GPUs are today" unit="% of GPU-hours" value={w.load * 100} min={1} max={300} onChange={(x) => setWork({ load: x / 100 })} from={origin(w.load, bw?.load)} />
          <NumberField label="Typical job length (median)" unit="hours" value={w.median_runtime_h} min={0.01} max={1000} onChange={(x) => setWork({ median_runtime_h: x })} from={origin(w.median_runtime_h, bw?.median_runtime_h)} />
          <Fold title="More about the jobs">
          <div className="fields">
          <NumberField label="Runtime spread (sigma)" unit="log scale" value={w.sigma} min={0} max={3} onChange={(x) => setWork({ sigma: x })} from={origin(w.sigma, bw?.sigma)} help="0 makes all jobs equal. 1.8 gives a few very long jobs." />
          <NumberField label="Longest job" unit="hours" value={w.max_runtime_h} min={0.01} max={2000} onChange={(x) => setWork({ max_runtime_h: x })} from={origin(w.max_runtime_h, bw?.max_runtime_h)} />
          <fieldset className="mix">
            <legend>Job sizes<span className="from">{origin(w.gpu_mix, bw?.gpu_mix)}</span></legend>
            {w.gpu_mix.map(([g, p], i) => (
              <NumberField key={g} label={`${g} GPU${g > 1 ? 's' : ''}`} unit="% of jobs" value={(p / mixTotal) * 100} min={0.1} max={100}
                onChange={(x) => {
                  const rest = mixTotal - p
                  setWork({ gpu_mix: w.gpu_mix.map(([h, q], j) => [h, j === i ? x / 100 : rest ? (q / rest) * (1 - x / 100) || 0.001 : q] as [number, number]) })
                }} />
            ))}
          </fieldset>
          <NumberField label="Users" value={w.users} min={1} max={1000} whole onChange={(x) => setWork({ users: x })} from={origin(w.users, bw?.users)} />
          </div>
          </Fold>
        </>}
      </Group>

      <Group title="Your GPUs" open>
        <NumberField label="GPUs you own" unit="GPUs" value={s.pool.gpus} min={1} max={512} whole onChange={(x) => set('pool', { gpus: x })} from={origin(s.pool.gpus, base.pool.gpus)} />
        <div className="field">
          <label htmlFor="policy">Scheduler</label>
          <Choice id="policy" value={s.pool.policy} onChange={(policy) => {
            const others = s.options.filter((o) => o.kind !== 'reschedule')
            change({ ...s, pool: { ...s.pool, policy }, options: policy === 'fcfs' ? [...others, { kind: 'reschedule' as const }].slice(0, 9) : others })
          }} options={[['easy', 'Backfill (EASY)'], ['fcfs', 'First come, first served'], ...(s.pool.policy.endsWith('_oracle') ? [[s.pool.policy, `${s.pool.policy} (hindsight)`] as const] : [])]} />
        </div>
      </Group>

      <Group title="Value of time" open>
        <div id="hour"><NumberField label="Value of getting one job's result an hour sooner" unit="$" value={s.v} min={0} max={1e6} onChange={(v) => change({ ...s, v })} help={HOUR_HELP} from={origin(s.v, base.v)} /></div>
      </Group>

      <Group title="Options to compare" id="options">
        <ul className="options">
          {s.options.map((o, i) => o.kind === 'keep' ? null : (
            <li key={i} data-kind={o.kind}>
              <div className="fields">
                {o.kind === 'buy' && <NumberField label="Buy" unit="GPUs" value={o.add_gpus} min={1} max={512} whole onChange={(x) => setOption(i, { add_gpus: x })} />}
                {o.kind === 'rent' && <NumberField label="Rent cloud after waiting" unit="hours" value={o.max_wait_h} min={0} max={10000} onChange={(x) => setOption(i, { max_wait_h: x })} />}
                {o.kind === 'commit' && <>
                  <NumberField label="Commit to renting" unit="GPUs" value={o.gpus} min={1} max={512} whole onChange={(x) => setOption(i, { gpus: x })} from="You entered" />
                  <NumberField label="Committed price" unit="$ / GPU-hour" value={o.price_per_gpu_hour} min={0} max={1e4} onChange={(x) => setOption(i, { price_per_gpu_hour: x })} from="You entered" />
                  <NumberField label="Length" unit="months" value={o.months} min={1} max={240} whole onChange={(x) => setOption(i, { months: x })} from="You entered" help="Paid for every hour, used or not." />
                </>}
                {o.kind === 'reschedule' && <>
                  <p>Switch to backfill. No new hardware, but it takes staff time. The hours are guesses.</p>
                  {(['Staff time to set it up', 'Staff time to keep it going'] as const).map((label, n) => (
                    <NumberField key={label} label={label} unit={n ? 'hours a month' : 'hours'} value={(s.staff?.hours?.backfill ?? STAFF.backfill)[n]} min={0} max={1e5} onChange={(x) => {
                      const pair = [...(s.staff?.hours?.backfill ?? STAFF.backfill)] as [number, number]
                      pair[n] = x
                      change({ ...s, staff: { ...s.staff, hours: { ...s.staff?.hours, backfill: pair } } })
                    }} />
                  ))}
                  <NumberField label="Staff cost" unit="$ / hour" value={s.staff?.wage ?? STAFF.wage} min={0} max={1e5} onChange={(wage) => change({ ...s, staff: { ...s.staff, wage } })} />
                </>}
                {o.kind === 'optimize' && <>
                  <Speedup option={o} found={measured[i]} start={base.options.find((x) => x.kind === 'optimize')} set={(part) => setOption(i, part)} />
                  <NumberField label="Jobs it reaches" unit="%" value={o.share * 100} min={1} max={100} onChange={(x) => setOption(i, { share: x / 100 })} />
                  <NumberField label="Engineering time, once" unit="hours" value={o.hours} min={0} max={1e6} onChange={(x) => setOption(i, { hours: x })} />
                  <NumberField label="Engineering cost" unit="$ / hour" value={o.wage} min={0} max={1e5} onChange={(x) => setOption(i, { wage: x })} />
                  <NumberField label="Other cost, once" unit="$" value={o.other_cost ?? 0} min={0} max={1e9} onChange={(x) => setOption(i, { other_cost: x })} help="Licenses, test runs or a contractor." />
                </>}
              </div>
              <Button look="quiet" aria-label={`Remove option ${i}`} onClick={() => change({ ...s, options: s.options.filter((_, j) => j !== i) })}>Remove</Button>
            </li>
          ))}
        </ul>
        <div className="row">
          {ADD.map((a) => <Button key={a.label} disabled={s.options.length >= 9} onClick={() => change({ ...s, options: [...s.options, a.make] })}>Add {a.label.toLowerCase()}</Button>)}
        </div>
        <AddCommit full={s.options.length >= 9} add={(o) => change({ ...s, options: [...s.options, o] })} />
      </Group>

      <Group title="Future demand">
        <ul className="options">
          {s.demand.map((d, i) => (
            <li key={i}>
              <NumberField label={`Scenario ${i + 1}`} unit="% change" value={Math.round((d.multiplier - 1) * 10000) / 100} min={-95} max={300} onChange={(x) => setDemand(i, x)} />
              {s.demand.length > 1 && <Button look="quiet" aria-label={`Remove scenario ${d.name}`} onClick={() => change({ ...s, demand: s.demand.filter((_, j) => j !== i) })}>Remove</Button>}
            </li>
          ))}
        </ul>
        <div className="row">
          <Button disabled={s.demand.length >= 8} onClick={() => {
            const top = Math.max(...s.demand.map((d) => Math.round((d.multiplier - 1) * 100)))
            const next = top + 25 <= 300 ? top + 25 : Math.min(...s.demand.map((d) => Math.round((d.multiplier - 1) * 100))) - 5
            change({ ...s, demand: [...s.demand, { name: demandName(next), multiplier: 1 + next / 100 }] })
          }}>Add scenario</Button>
        </div>
        <p className="note">No probabilities are attached, and results are never averaged across scenarios.</p>
      </Group>

      <Group title="Prices">
        <p className="note">{dated}</p>
        <NumberField label="Price per GPU, card only" unit="$" value={s.ownership.price} min={0} max={1e7} onChange={(x) => priced('ownership', { price: x })} help="Add a share of the server's price if you have to buy one." from={origin(s.ownership.price, EXAMPLE.ownership.price)} />
        {s.ownership.price === EXAMPLE.ownership.price && <Source of={SOURCES.gpu} />}
        <NumberField label="Cloud price" unit="$ / GPU-hour" value={s.cloud.price_per_gpu_hour} min={0} max={1e4} onChange={(x) => priced('cloud', { price_per_gpu_hour: x })} from={origin(s.cloud.price_per_gpu_hour, EXAMPLE.cloud.price_per_gpu_hour, 'Published')} />
        {s.cloud.price_per_gpu_hour === EXAMPLE.cloud.price_per_gpu_hour && <Source of={SOURCES.cloud} />}
      </Group>

      <Group title="Advanced settings">
        <p className="note">These start from common values. Leave them alone if unsure.</p>
        <h3>Cloud</h3>
        <CheckBoxItem checked={!!s.cloud.max_gpus} onChange={(on) => set('cloud', { max_gpus: on ? Math.max(s.pool.gpus, ...(w.kind === 'synthetic' ? w.gpu_mix.map(([g]) => g) : [])) : null })} label="Limit cloud GPUs in use at once" />
        {s.cloud.max_gpus
          ? <NumberField label="Most cloud GPUs at once" unit="GPUs" value={s.cloud.max_gpus} min={1} max={1e5} whole onChange={(x) => set('cloud', { max_gpus: x })} from="You entered" help="A job that finds no room stays in line." />
          : <p className="note">No limit is assumed: a cloud GPU is always free.</p>}
        <NumberField label="Cloud GPU speed" unit="x yours" value={s.cloud.speed ?? 1} min={0.1} max={10} onChange={(x) => set('cloud', { speed: x })} from={origin(s.cloud.speed ?? 1, base.cloud.speed ?? 1)} help="2 means a job takes half as long there." />
        <NumberField label="Time to start in the cloud" unit="minutes" value={s.cloud.provision_min} min={0} max={1e5} onChange={(x) => set('cloud', { provision_min: x })} from={origin(s.cloud.provision_min, base.cloud.provision_min)} />
        <NumberField label="Fee per cloud job" unit="$" value={s.cloud.fee_per_job} min={0} max={1e5} onChange={(x) => priced('cloud', { fee_per_job: x })} from={origin(s.cloud.fee_per_job, base.cloud.fee_per_job)} />
        <h3>Owning</h3>
        <NumberField label="Resale value at the end" unit="% of price" value={s.ownership.resale_share * 100} min={0} max={100} onChange={(x) => priced('ownership', { resale_share: x / 100 })} from={origin(s.ownership.resale_share, base.ownership.resale_share)} />
        <NumberField label="Power, space and support" unit="$ / GPU / year" value={s.ownership.yearly_cost} min={0} max={1e7} onChange={(x) => priced('ownership', { yearly_cost: x })} from={origin(s.ownership.yearly_cost, base.ownership.yearly_cost)} />
        <NumberField label="Discount rate" unit="% / year" value={s.ownership.discount_rate * 100} min={0} max={100} onChange={(x) => priced('ownership', { discount_rate: x / 100 })} from={origin(s.ownership.discount_rate, base.ownership.discount_rate)} />
        <NumberField label="Years of use" unit="years" value={s.ownership.years} min={1} max={20} whole onChange={(x) => priced('ownership', { years: x })} from={origin(s.ownership.years, base.ownership.years)} />
        <h3>Low and high prices</h3>
        <Range label="Try a low and high GPU price" unit="$" price={s.ownership.price} value={s.price_range?.gpu} max={1e7} onChange={(x) => setRange('gpu', x)} />
        <Range label="Try a low and high cloud price" unit="$ / GPU-hour" price={s.cloud.price_per_gpu_hour} value={s.price_range?.cloud} max={1e4} onChange={(x) => setRange('cloud', x)} />
        <h3>Safety cutoff</h3>
        <NumberField label="Never recommend GPUs this busy" unit="% or more" value={(s.pool.cutoff ?? CUTOFF) * 100} min={50} max={99} onChange={(x) => set('pool', { cutoff: x / 100 })} from={origin(s.pool.cutoff ?? CUTOFF, base.pool.cutoff ?? CUTOFF)} help="Waits grow very fast as GPUs near 100%." />
        <h3>What comes first</h3>
        <NumberField label="Lead with a fix that needs no new hardware when it gets" unit="% of the best gain" value={(s.enough ?? ENOUGH) * 100} min={50} max={100} onChange={(x) => change({ ...s, enough: x / 100 })} from={origin(s.enough ?? ENOUGH, base.enough ?? ENOUGH)} help="100 always leads with the highest gain." />
        <h3>Experimental</h3>
        <CheckBoxItem checked={s.induced.on} onChange={(on) => set('induced', { on })} label="Users submit more when results come back faster" />
        <div className="field">
          <label htmlFor="elasticity">Elasticity: {s.induced.elasticity.toFixed(1)}</label>
          <input id="elasticity" type="range" min={0} max={2} step={0.1} value={s.induced.elasticity} disabled={!s.induced.on} onChange={(e) => set('induced', { elasticity: Number(e.target.value) })} />
          <small>1.0 means turnaround 10% shorter brings about 10% more jobs. This behavior is unproven for GPU work. The first results take a minute or so.</small>
        </div>
      </Group>
    </>
  )
}
