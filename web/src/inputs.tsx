import { useEffect, useId, useState, type ReactNode } from 'react'
import { demandName } from './format'
import type { OptionInput, Scenario, Workload } from './types'
import { EXAMPLE, SOURCES } from './useEngine'

export const HOUR_HELP = 'People often keep working while a job waits, so this is usually well below hourly pay. If unsure, see which answers hold across the whole map.'
const Source = ({ of: x }: { of: (typeof SOURCES)['gpu'] }) => (
  <div className="source">
    <small>{x.text}</small>
    <details><summary>Prices seen</summary>
      <ul className="plain-list">{x.listings.map((i) => (
        <li key={i.url}><a href={i.url} target="_blank" rel="noreferrer">{i.seller}</a>: {i.price}. {i.item}. {i.status}. Seen {i.seen}.</li>
      ))}</ul>
    </details>
  </div>
)

const problemWith = (text: string, min: number, max: number, whole?: boolean) => {
  const x = Number(text)
  return !text.trim() || !Number.isFinite(x) ? 'Enter a number'
    : x < min || x > max ? `Use ${min} to ${max}` : whole && !Number.isInteger(x) ? 'Use a whole number' : ''
}

/** Keeps what the person types. Passes a value on only when it is a number in range. */
export function NumberField({ label, unit, value, min, max, step = 'any', whole, onChange, help }: {
  label: string; unit?: string; value: number; min: number; max: number; step?: number | 'any'; whole?: boolean
  onChange: (x: number) => void; help?: string
}) {
  const id = useId()
  const clean = Number(value.toPrecision(10))
  const [text, setText] = useState(String(clean))
  useEffect(() => { setText((t) => (Number(t) === clean && t.trim() ? t : String(clean))) }, [clean])
  const problem = problemWith(text, min, max, whole)
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <span className="with-unit">
        <input
          id={id} type="number" inputMode="decimal" value={text} min={min} max={max} step={step} aria-invalid={!!problem}
          aria-describedby={problem || help ? `${id}-note` : undefined}
          onChange={(e) => {
            setText(e.target.value)
            if (!problemWith(e.target.value, min, max, whole)) onChange(Number(e.target.value))
          }}
        />
        {unit && <span className="unit">{unit}</span>}
      </span>
      {(problem || help) && <small id={`${id}-note`} className={problem ? 'problem' : ''}>{problem || help}</small>}
    </div>
  )
}

function Group({ title, open, id, children }: { title: string; open?: boolean; id?: string; children: ReactNode }) {
  return <details className="group" id={id} open={open}><summary>{title}</summary><div className="fields">{children}</div></details>
}

const ADD: { label: string; make: OptionInput }[] = [
  { label: 'Buy', make: { kind: 'buy', add_gpus: 3 } },
  { label: 'Rent', make: { kind: 'rent', max_wait_h: 12 } },
  { label: 'Optimize', make: { kind: 'optimize', speedup: 1.5, share: 1, hours: 160, wage: 100 } },
]

export function Inputs({ scenario: s, change, workload }: { scenario: Scenario; change: (s: Scenario) => void; workload?: ReactNode }) {
  const set = <K extends keyof Scenario>(key: K, part: Partial<Scenario[K]>) => change({ ...s, [key]: { ...(s[key] as object), ...part } })
  const setOption = (i: number, part: object) => change({ ...s, options: s.options.map((o, j) => (j === i ? { ...o, ...part } as OptionInput : o)) })
  const setDemand = (i: number, percent: number) =>
    change({ ...s, demand: s.demand.map((d, j) => (j === i ? { name: demandName(percent), multiplier: 1 + percent / 100 } : d)) })
  const priced = <K extends 'ownership' | 'cloud'>(key: K, part: Partial<Scenario[K]>) =>
    change({ ...s, [key]: { ...s[key], ...part }, prices_are_example: false, prices_as_of: new Date().toISOString().slice(0, 10) })
  const dated = `${s.prices_are_example ? 'Example prices' : 'Prices you set'}, ${s.prices_as_of}.`
  const w = s.workload
  const setWork = (part: Partial<Extract<Workload, { kind: 'synthetic' }>>) => change({ ...s, workload: { ...w, ...part } as Workload })
  const mixTotal = w.kind === 'synthetic' ? w.gpu_mix.reduce((a, [, p]) => a + p, 0) : 1

  return (
    <>
      <Group title="Your jobs" open>
        {workload}
        {w.kind === 'synthetic' && <>
          <NumberField label="How busy the GPUs are today" unit="% of GPU-hours" value={w.load * 100} min={1} max={300} onChange={(x) => setWork({ load: x / 100 })} />
          <NumberField label="Typical job length (median)" unit="hours" value={w.median_runtime_h} min={0.01} max={1000} onChange={(x) => setWork({ median_runtime_h: x })} />
          <details>
          <summary>More about the jobs</summary>
          <div className="fields">
          <NumberField label="Runtime spread (sigma)" unit="log scale" value={w.sigma} min={0} max={3} onChange={(x) => setWork({ sigma: x })} help="0 makes all jobs equal. 1.8 gives a few very long jobs." />
          <NumberField label="Longest job" unit="hours" value={w.max_runtime_h} min={0.01} max={2000} onChange={(x) => setWork({ max_runtime_h: x })} />
          <fieldset className="mix">
            <legend>Job sizes</legend>
            {w.gpu_mix.map(([g, p], i) => (
              <NumberField key={g} label={`${g} GPU${g > 1 ? 's' : ''}`} unit="% of jobs" value={(p / mixTotal) * 100} min={0.1} max={100}
                onChange={(x) => {
                  const rest = mixTotal - p
                  setWork({ gpu_mix: w.gpu_mix.map(([h, q], j) => [h, j === i ? x / 100 : rest ? (q / rest) * (1 - x / 100) || 0.001 : q] as [number, number]) })
                }} />
            ))}
          </fieldset>
          <NumberField label="Users" value={w.users} min={1} max={1000} whole onChange={(x) => setWork({ users: x })} />
          </div>
          </details>
        </>}
      </Group>

      <Group title="Your GPUs" open>
        <NumberField label="GPUs you own" unit="GPUs" value={s.pool.gpus} min={1} max={512} whole onChange={(x) => set('pool', { gpus: x })} />
        <div className="field">
          <label htmlFor="policy">Scheduler</label>
          <select id="policy" value={s.pool.policy} onChange={(e) => {
            const policy = e.target.value
            const others = s.options.filter((o) => o.kind !== 'reschedule')
            change({ ...s, pool: { ...s.pool, policy }, options: policy === 'fcfs' ? [...others, { kind: 'reschedule' as const }].slice(0, 9) : others })
          }}>
            <option value="easy">Backfill (EASY)</option>
            <option value="fcfs">First come, first served</option>
            {s.pool.policy.endsWith('_oracle') && <option value={s.pool.policy}>{s.pool.policy} (hindsight)</option>}
          </select>
        </div>
      </Group>

      <Group title="Value of time" open>
        <NumberField label="Value of getting one job's result an hour sooner" unit="$" value={s.v} min={0} max={1e6} onChange={(v) => change({ ...s, v })} help={HOUR_HELP} />
      </Group>

      <Group title="Options to compare" id="options">
        <ul className="options">
          {s.options.map((o, i) => o.kind === 'keep' ? null : (
            <li key={i} data-kind={o.kind}>
              <div className="fields">
                {o.kind === 'buy' && <NumberField label="Buy" unit="GPUs" value={o.add_gpus} min={1} max={512} whole onChange={(x) => setOption(i, { add_gpus: x })} />}
                {o.kind === 'rent' && <NumberField label="Rent cloud after waiting" unit="hours" value={o.max_wait_h} min={0} max={10000} onChange={(x) => setOption(i, { max_wait_h: x })} />}
                {o.kind === 'reschedule' && <p>Switch to backfill</p>}
                {o.kind === 'optimize' && <>
                  <NumberField label="Speed up code by" unit="x" value={o.speedup} min={1.01} max={1000} onChange={(x) => setOption(i, { speedup: x })} />
                  <NumberField label="Jobs it reaches" unit="%" value={o.share * 100} min={1} max={100} onChange={(x) => setOption(i, { share: x / 100 })} />
                  <NumberField label="Engineering time, once" unit="hours" value={o.hours} min={0} max={1e6} onChange={(x) => setOption(i, { hours: x })} />
                  <NumberField label="Engineering cost" unit="$ / hour" value={o.wage} min={0} max={1e5} onChange={(x) => setOption(i, { wage: x })} />
                </>}
              </div>
              <button className="quiet" aria-label={`Remove option ${i}`} onClick={() => change({ ...s, options: s.options.filter((_, j) => j !== i) })}>Remove</button>
            </li>
          ))}
        </ul>
        <div className="row">
          {ADD.map((a) => <button key={a.label} disabled={s.options.length >= 9} onClick={() => change({ ...s, options: [...s.options, a.make] })}>Add {a.label.toLowerCase()}</button>)}
        </div>
      </Group>

      <Group title="Future demand">
        <ul className="options">
          {s.demand.map((d, i) => (
            <li key={i}>
              <NumberField label={`Scenario ${i + 1}`} unit="% change" value={Math.round((d.multiplier - 1) * 10000) / 100} min={-95} max={300} onChange={(x) => setDemand(i, x)} />
              {s.demand.length > 1 && <button className="quiet" aria-label={`Remove scenario ${d.name}`} onClick={() => change({ ...s, demand: s.demand.filter((_, j) => j !== i) })}>Remove</button>}
            </li>
          ))}
        </ul>
        <div className="row">
          <button disabled={s.demand.length >= 8} onClick={() => {
            const top = Math.max(...s.demand.map((d) => Math.round((d.multiplier - 1) * 100)))
            const next = top + 25 <= 300 ? top + 25 : Math.min(...s.demand.map((d) => Math.round((d.multiplier - 1) * 100))) - 5
            change({ ...s, demand: [...s.demand, { name: demandName(next), multiplier: 1 + next / 100 }] })
          }}>Add scenario</button>
        </div>
        <p className="note">No probabilities are attached, and results are never averaged across scenarios.</p>
      </Group>

      <Group title="Cost of owning">
        <p className="note">{dated}</p>
        <NumberField label="Price per GPU, card only" unit="$" value={s.ownership.price} min={0} max={1e7} onChange={(x) => priced('ownership', { price: x })} help="Add a share of the server's price if you have to buy one." />
        {s.ownership.price === EXAMPLE.ownership.price && <Source of={SOURCES.gpu} />}
        <NumberField label="Resale value at the end" unit="% of price" value={s.ownership.resale_share * 100} min={0} max={100} onChange={(x) => priced('ownership', { resale_share: x / 100 })} />
        <NumberField label="Power, space and support" unit="$ / GPU / year" value={s.ownership.yearly_cost} min={0} max={1e7} onChange={(x) => priced('ownership', { yearly_cost: x })} help={s.ownership.yearly_cost === EXAMPLE.ownership.yearly_cost ? 'An assumption, like the resale value and discount rate. Not a quote.' : undefined} />
        <NumberField label="Discount rate" unit="% / year" value={s.ownership.discount_rate * 100} min={0} max={100} onChange={(x) => priced('ownership', { discount_rate: x / 100 })} />
        <NumberField label="Years of use" unit="years" value={s.ownership.years} min={1} max={20} whole onChange={(x) => priced('ownership', { years: x })} />
      </Group>

      <Group title="Cost of cloud">
        <p className="note">{dated}</p>
        <NumberField label="Cloud price" unit="$ / GPU-hour" value={s.cloud.price_per_gpu_hour} min={0} max={1e4} onChange={(x) => priced('cloud', { price_per_gpu_hour: x })} />
        {s.cloud.price_per_gpu_hour === EXAMPLE.cloud.price_per_gpu_hour && <Source of={SOURCES.cloud} />}
        <NumberField label="Fee per cloud job" unit="$" value={s.cloud.fee_per_job} min={0} max={1e5} onChange={(x) => priced('cloud', { fee_per_job: x })} />
        <NumberField label="Time to start in the cloud" unit="minutes" value={s.cloud.provision_min} min={0} max={1e5} onChange={(x) => set('cloud', { provision_min: x })} />
        <p className="note">Assumes cloud GPUs are always available and jobs run at the same speed there.</p>
      </Group>

      <Group title="Experimental">
        <label className="check"><input type="checkbox" checked={s.induced.on} onChange={(e) => set('induced', { on: e.target.checked })} /> Users submit more when results come back faster</label>
        <div className="field">
          <label htmlFor="elasticity">Elasticity: {s.induced.elasticity.toFixed(1)}</label>
          <input id="elasticity" type="range" min={0} max={2} step={0.1} value={s.induced.elasticity} disabled={!s.induced.on} onChange={(e) => set('induced', { elasticity: Number(e.target.value) })} />
          <small>1.0 means turnaround 10% shorter brings about 10% more jobs. This behavior is unproven for GPU work. The first results take a minute or so.</small>
        </div>
      </Group>
    </>
  )
}
