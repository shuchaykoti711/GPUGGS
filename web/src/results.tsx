import { lazy, Suspense, useState, type ComponentType } from 'react'
import type * as Charts from './charts'
import { busy, colorOf, count, cutoffOf, demandTitle, ENOUGH, exact, hours, leadOf, money, percent, rate, short, tooBusy } from './format'
import type { DemandView, View } from './types'
import { Notice, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui'

/** The drawing library is large, so it loads with the first chart. */
function late<P extends object>(pick: (x: typeof Charts) => ComponentType<P>) {
  const Chart = lazy(() => import('./charts').then((x) => ({ default: pick(x) }),
    () => ({ default: (() => <p className="note">The chart did not load. Reload the page to try again.</p>) as ComponentType<P> }))) as unknown as ComponentType<P>
  return (props: P) => <Suspense fallback={<div className="chart" />}><Chart {...props} /></Suspense>
}
const BacktestChart = late((x) => x.BacktestChart), MarginalBars = late((x) => x.MarginalBars), Spread = late((x) => x.Spread)

type Colors = Record<string, number>
const Swatch = ({ color }: { color: string }) => <span className="swatch" style={{ background: color }} aria-hidden="true" />

export function DecisionMap({ view, k, demand, colors, onSelect }: {
  view: View; k: number; demand: string; colors: Colors; onSelect: (demand: string, v: number) => void
}) {
  const kinds = Object.fromEntries(view.options.map((o) => [o.id, o.kind]))
  const safe = view.safest[k]
  return (
    <section aria-labelledby="map-title">
      <h2 id="map-title">Best move, by demand and value of an hour</h2>
      <p className="note">Across: future demand. Down: what one hour sooner is worth. Pick a square to use it. A fix with no new hardware is named when it gets {exact(view.enough ?? ENOUGH)} of the best gain.</p>
      <table className="map">
        <thead>
          <tr>
            <th scope="col"><span className="hidden">Value of an hour</span></th>
            {view.scenarios.map((s) => (
              <th scope="col" key={s.name}>{s.name === 'same' ? 'Today' : s.name}{s.overloaded && <small>{s.level === 'over' ? 'over capacity' : 'little headroom'}</small>}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.v_grid.map((v, row) => (
            <tr key={v}>
              <th scope="row">{rate(v)}</th>
              {view.scenarios.map((s, col) => {
                const best = leadOf(s.cells[row])
                const on = s.name === demand && row === k
                // Neighbors with the same answer read as one region, named once at its corner.
                const left = col > 0 && leadOf(view.scenarios[col - 1].cells[row]) === best
                const above = row > 0 && leadOf(s.cells[row - 1]) === best
                const name = best ? short(best, kinds[best]) : 'None'
                return (
                  <td key={s.name}>
                    <button
                      className={`cell${left ? '' : ' edge-left'}${above ? '' : ' edge-top'}${best ? '' : ' none'}`} aria-pressed={on} onClick={() => onSelect(s.name, v)}
                      style={{ ['--c' as string]: best ? colorOf(colors, best) : 'transparent' }}
                      aria-label={`${demandTitle(s.name)}, ${rate(v)} per hour: ${best ?? `no option below ${exact(cutoffOf(view))} busy`}${s.overloaded ? `, current pool ${s.level === 'over' ? 'over capacity' : 'has little headroom'}` : ''}`}
                    >{(on || (!left && !above)) && name}</button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="safest">
        {safe.id
          ? <><b>Safest at {rate(view.v_grid[k])} an hour: {safe.id}.</b> Below {exact(cutoffOf(view))} busy at every demand level shown. Never more than {money(safe.max_regret!)} a month behind the best.</>
          : <><b>No safest option.</b> No listed option stays below {exact(cutoffOf(view))} busy at every demand level.</>}
      </p>
    </section>
  )
}

export function Outcomes({ view, s, k, colors }: { view: View; s: DemandView; k: number; colors: Colors }) {
  const [more, setMore] = useState(false)
  const keep = s.options[0]
  const best = s.cells[k].best, lead = leadOf(s.cells[k])
  const over = s.overloaded, cutoff = cutoffOf(view)
  const induced = s.options.some((r) => r.response > 1)
  return (
    <section aria-labelledby="outcomes-title">
      <h2 id="outcomes-title">Outcomes at {demandTitle(s.name)}, {rate(view.v_grid[k])} per hour</h2>
      {over && (
        <Notice>
          {s.level === 'over'
            ? `The current pool is asked for ${busy(keep.load, cutoff)} of its GPU-hours. Demand exceeds capacity, so the queue keeps growing.`
            : `The current pool would be ${busy(keep.load, cutoff)} busy, with very long waits and little headroom.`}{' '}
          That leaves no steady wait to compare with, so options are ranked by total cost: cash plus the value of all turnaround hours.
        </Notice>
      )}
      {best === null && <Notice>No listed option stays below {exact(cutoff)} busy, the safety cutoff used here. Add a larger purchase or a rent option.</Notice>}
      {best === keep.id && <Notice>Nothing beats keeping the current pool here. Every other option costs more than the time it saves.</Notice>}
      <ScrollableTable className="data" aria-label="Outcomes table">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Option</TableHead>
              {over ? <TableHead align="right" scope="col">Total cost / mo</TableHead> : <TableHead align="right" scope="col">Net benefit / mo</TableHead>}
              <TableHead align="right" scope="col">Cash / mo</TableHead><TableHead align="right" scope="col">Mean wait</TableHead>
              {!over && <><TableHead align="right" scope="col">Pays off</TableHead><TableHead align="right" scope="col">10th pct.</TableHead></>}
              <TableHead align="right" scope="col">Load</TableHead>
              {more && <>{!over && <TableHead align="right" scope="col">Worst tenth</TableHead>}<TableHead align="right" scope="col">Turnaround</TableHead><TableHead align="right" scope="col">Cloud GPU-h / mo</TableHead><TableHead align="right" scope="col">User queue-h / mo</TableHead>{induced && <TableHead align="right" scope="col">Extra jobs</TableHead>}</>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {[...s.options].sort((a, b) => Number(!!a.guess) - Number(!!b.guess)).map((r) => {
              const p = r.by_v[k], guess = view.options.find((o) => o.id === r.id)?.guess
              return (
                <TableRow key={r.id} className={r.id === lead ? 'best' : undefined}>
                  <RowHead><Swatch color={colorOf(colors, r.id)} />{r.id}{r.id === best && <span className="tag">, {over ? 'lowest cost' : 'highest gain'}</span>}{r.id === lead && lead !== best && <span className="tag">, comes first</span>}{guess && <small className="never">{guess}</small>}</RowHead>
                  {!r.carries || !p
                    ? <TableCell colSpan={over ? 3 : 5} className="cannot">{tooBusy(r, cutoff)}</TableCell>
                    : <>
                      <TableCell>{over ? money(p.total_cost) : money(p.net!)}</TableCell><TableCell>{money(r.cash!)}</TableCell><TableCell>{hours(r.wait_h!)}</TableCell>
                      {!over && (r.kind === 'keep' ? <><TableCell>-</TableCell><TableCell>-</TableCell></> : <><TableCell>{percent(p.share_positive!)}</TableCell><TableCell>{money(p.p10!)}</TableCell></>)}
                    </>}
                  <TableCell>{busy(r.load, cutoff)}</TableCell>
                  {more && (r.carries && p
                    ? <>{!over && <TableCell>{r.kind === 'keep' ? '-' : money(p.worst_tenth!)}</TableCell>}<TableCell>{hours(r.turnaround_h!)}</TableCell><TableCell>{count(r.cloud_gpu_hours!)}</TableCell><TableCell>{count(r.user_queue_hours!)}</TableCell>{induced && <TableCell>{r.response_capped ? 'over ' : '+'}{percent(r.response - 1)}</TableCell>}</>
                    : <TableCell colSpan={(over ? 3 : 4) + (induced ? 1 : 0)} />)}
                </TableRow>
              )
            })}
          </TableBody>
        </ScrollableTable>
      <p className="note">
        <button className="link" onClick={() => setMore(!more)} aria-expanded={more}>{more ? 'Fewer columns' : 'More columns'}</button>
        {' '}Waits, loads and costs are simulated.{!over && <> "Pays off" is the share of {view.replicates} simulated years with a net benefit above zero. It is not a probability of the future.</>}
      </p>
      {keep.carries && keep.wait_h !== null && (
        <p className="note">
          Today's pool here: {count(keep.wait_h * keep.jobs!)} job-hours of queueing a month, or {count(keep.user_queue_hours!)} when
          each hour counts once per user with a job waiting. Fifty queued jobs may be one person.
        </p>
      )}
      {!over && <><h3>Spread across simulated years</h3><Spread rows={s.options} k={k} colors={colors} /><p className="note">Each dot is one simulated year. The upright line is the average.</p></>}
    </section>
  )
}

export function MarginalView({ view, s, k }: { view: View; s: DemandView; k: number }) {
  const rows = view.marginal[s.name]
  const firstUsable = rows?.find((r) => r.carries)?.gpu
  return (
    <section aria-labelledby="marginal-title">
      <h2 id="marginal-title">What each added GPU is worth</h2>
      <p className="note">Net benefit per month of each owned GPU over the one before, at {demandTitle(s.name)} and {rate(view.v_grid[k])} per hour.</p>
      {!rows && <Notice>Simulating pools with 1 to 8 more GPUs.</Notice>}
      {rows && !s.options[0].carries && (firstUsable
        ? <Notice>The pool needs {firstUsable} more GPU{firstUsable > 1 ? 's' : ''} to get below {exact(cutoffOf(view))} busy. Values start with the GPU after that.</Notice>
        : <Notice>Even with 8 more GPUs the pool is {exact(cutoffOf(view))} busy or more.</Notice>)}
      {rows && <MarginalBars rows={rows} k={k} />}
      {rows?.some((r) => r.net_by_v) && (
        <details>
          <summary>Show as table</summary>
          <ScrollableTable className="data narrow">
            <TableHeader><TableRow><TableHead scope="col">Added GPU</TableHead><TableHead align="right" scope="col">Net benefit / mo</TableHead><TableHead align="right" scope="col">Load</TableHead></TableRow></TableHeader>
            <TableBody>{rows.map((r) => <TableRow key={r.gpu}><RowHead>{r.gpu}</RowHead><TableCell>{r.net_by_v ? money(r.net_by_v[k]) : '-'}</TableCell><TableCell>{busy(r.load, cutoffOf(view))}</TableCell></TableRow>)}</TableBody>
          </ScrollableTable>
        </details>
      )}
    </section>
  )
}

export function BacktestView({ view }: { view: View }) {
  const r = view.reliability
  return (
    <section aria-labelledby="backtest-title">
      <h2 id="backtest-title">Simulated queues against your real ones</h2>
      <p className="lead"><b>{r.label}.</b> {r.reason}</p>
      {r.windows.length > 0 && <>
        <ul className="legend" aria-label="Legend">
          <li><span className="swatch round" style={{ background: 'var(--ink)' }} aria-hidden="true" />Recorded, from your log</li>
          <li><span className="swatch round ring" aria-hidden="true" />Simulated</li>
        </ul>
        <BacktestChart windows={r.windows} />
        <p className="note">
          Both sides cover the same jobs.{view.quality?.dropped['larger than the pool'] ? ` ${count(view.quality.dropped['larger than the pool'])} jobs larger than the pool are left out of both, because it cannot run them.` : ''}
        </p>
        <details>
          <summary>Show as table</summary>
          <ScrollableTable className="data narrow" aria-label="Backtest table">
              <TableHeader><TableRow><TableHead scope="col">28 days from</TableHead><TableHead align="right" scope="col">Jobs</TableHead><TableHead align="right" scope="col">Recorded wait</TableHead><TableHead align="right" scope="col">Simulated wait</TableHead><TableHead align="right" scope="col">Off by</TableHead><TableHead align="right" scope="col">Predicting zero</TableHead></TableRow></TableHeader>
              <TableBody>{r.windows.map((w) => (
                <TableRow key={w.begin}><RowHead>{new Date(w.begin * 1000).toISOString().slice(0, 10)}</RowHead><TableCell>{count(w.jobs)}</TableCell><TableCell>{hours(w.recorded_h)}</TableCell><TableCell>{hours(w.simulated_h)}</TableCell><TableCell>{w.factor.toFixed(2)}x</TableCell><TableCell>{w.zero_factor.toFixed(2)}x</TableCell></TableRow>
              ))}</TableBody>
            </ScrollableTable>
        </details>
      </>}
      {r.grade === 'example' && <p className="note">To check your own queue, open Your jobs in the inputs, choose "Use my job log" and pick a Slurm or CSV export.</p>}
      <p className="note">{r.note}</p>
    </section>
  )
}

/** Where the best option changes as one price moves, and between which demand levels it changes. Worked out in src/gpuggs/study.py. */
export function BreakEven({ view, k, name }: { view: View; k: number; name: (id: string | null) => string }) {
  if (!view.break_even) return null
  const turns = view.turns?.[k] ?? []
  const cell = (ends: NonNullable<View['break_even']>[number][number]['gpu'], show: (x: number) => string) => {
    const parts = (['below', 'above'] as const).filter((side) => ends[side])
    return <TableCell>{parts.length ? parts.map((side) => <span className="never" key={side}>{side} {show(ends[side]!.at)}: <b>{name(ends[side]!.id)}</b></span>) : <span className="tag">no change</span>}</TableCell>
  }
  return (
    <section aria-labelledby="even-title">
      <h2 id="even-title">Break-even prices</h2>
      <p className="note">Where another option becomes best if one price moves and everything else stays.</p>
      <ScrollableTable className="data">
          <TableHeader><TableRow><TableHead scope="col">Demand</TableHead><TableHead align="right" scope="col">Best now</TableHead><TableHead align="right" scope="col">Price per GPU</TableHead><TableHead align="right" scope="col">Cloud price an hour</TableHead></TableRow></TableHeader>
          <TableBody>{view.break_even[k].map((x) => (
            <TableRow key={x.demand}><RowHead>{x.demand === 'same' ? 'Today' : x.demand}</RowHead><TableCell>{name(x.best)}</TableCell>{cell(x.gpu, money)}{cell(x.cloud, (y) => `$${y.toFixed(2)}`)}</TableRow>
          ))}</TableBody>
        </ScrollableTable>
      {turns.length > 0 && <ul className="plain-list turns">{turns.map((x) => <li key={x}>{x}</li>)}</ul>}
    </section>
  )
}
