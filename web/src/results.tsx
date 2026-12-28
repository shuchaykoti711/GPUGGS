import { useState } from 'react'
import { BacktestChart, MarginalBars, Spread } from './charts'
import { colorOf, count, demandTitle, hours, money, percent, rate, short } from './format'
import type { DemandView, View } from './types'

type Colors = Record<string, number>
const Swatch = ({ color }: { color: string }) => <span className="swatch" style={{ background: color }} aria-hidden="true" />

export function DecisionMap({ view, k, demand, colors, onSelect }: {
  view: View; k: number; demand: string; colors: Colors; onSelect: (demand: string, v: number) => void
}) {
  const kinds = Object.fromEntries(view.options.map((o) => [o.id, o.kind]))
  const used = view.options.filter((o) => view.scenarios.some((s) => s.cells.some((c) => c.best === o.id)))
  const safe = view.safest[k]
  return (
    <section aria-labelledby="map-title">
      <h2 id="map-title">Best option by demand and value of an hour</h2>
      <p className="note">Rows: dollars per job-hour of earlier results. Columns: change in demand. Pick a cell to see what it means.</p>
      <table className="map">
        <thead>
          <tr>
            <th scope="col"><span className="hidden">Value of an hour</span></th>
            {view.scenarios.map((s) => (
              <th scope="col" key={s.name}>{s.name === 'same' ? 'Today' : s.name}{s.overloaded && <small>pool overloaded</small>}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.v_grid.map((v, row) => (
            <tr key={v}>
              <th scope="row">{rate(v)}</th>
              {view.scenarios.map((s) => {
                const { best } = s.cells[row]
                const on = s.name === demand && row === k
                const name = best ? short(best, kinds[best]) : 'None'
                return (
                  <td key={s.name}>
                    <button
                      className={`cell${s.overloaded ? ' over' : ''}${best ? '' : ' none'}`} aria-pressed={on} onClick={() => onSelect(s.name, v)}
                      style={{ ['--c' as string]: best ? colorOf(colors, best) : 'transparent' }}
                      aria-label={`${demandTitle(s.name)}, ${rate(v)} per hour: ${best ?? 'no option carries the demand'}${s.overloaded ? ', current pool overloaded' : ''}`}
                    >{name}</button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="legend" aria-label="Options in the map">
        {used.map((o) => <li key={o.id}><Swatch color={colorOf(colors, o.id)} />{o.id}</li>)}
        {view.scenarios.some((s) => s.overloaded) && <li><span className="swatch over" aria-hidden="true" />Current pool overloaded</li>}
      </ul>
      <p className="safest">
        {safe.id
          ? <><b>Safest at {rate(view.v_grid[k])} an hour: {safe.id}.</b> It carries every scenario and is never more than {money(safe.max_regret!)} a month behind the best option.</>
          : <><b>No safest option.</b> None of the listed options carries the demand in every scenario.</>}
      </p>
    </section>
  )
}

export function Outcomes({ view, s, k, colors }: { view: View; s: DemandView; k: number; colors: Colors }) {
  const [more, setMore] = useState(false)
  const keep = s.options[0]
  const best = s.cells[k].best
  const over = s.overloaded
  const induced = s.options.some((r) => r.response > 1)
  return (
    <section aria-labelledby="outcomes-title">
      <h2 id="outcomes-title">Outcomes at {demandTitle(s.name)}, {rate(view.v_grid[k])} per hour</h2>
      {over && (
        <p className="notice">
          The current pool is asked for {percent(keep.load)} of its GPU-hours, so its queue would keep growing and its wait has no settled value.
          Net benefit is hidden. Options that carry the demand are ranked by total cost: cash plus the value of all turnaround hours.
        </p>
      )}
      {best === null && <p className="notice">No listed option carries this demand. Add a larger purchase or a rent option.</p>}
      {best === keep.id && <p className="notice">Nothing beats keeping the current pool here. Every other option costs more than the time it saves.</p>}
      <div className="scroll" tabIndex={0} role="region" aria-label="Outcomes table">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Option</th>
              {over ? <th scope="col">Total cost / mo</th> : <th scope="col">Net benefit / mo</th>}
              <th scope="col">Cash / mo</th><th scope="col">Mean wait</th>
              {!over && <><th scope="col">Pays off</th><th scope="col">10th pct.</th></>}
              <th scope="col">Load</th>
              {more && <>{!over && <th scope="col">Worst tenth</th>}<th scope="col">Turnaround</th><th scope="col">Cloud GPU-h / mo</th><th scope="col">User queue-h / mo</th>{induced && <th scope="col">Extra jobs</th>}</>}
            </tr>
          </thead>
          <tbody>
            {s.options.map((r) => {
              const p = r.by_v[k]
              return (
                <tr key={r.id} className={r.id === best ? 'best' : undefined}>
                  <th scope="row"><Swatch color={colorOf(colors, r.id)} />{r.id}{r.id === best && <span className="tag">best</span>}</th>
                  {!r.carries || !p
                    ? <td colSpan={over ? 3 : 5} className="cannot">Cannot carry this demand</td>
                    : <>
                      <td>{over ? money(p.total_cost) : money(p.net!)}</td><td>{money(r.cash!)}</td><td>{hours(r.wait_h!)}</td>
                      {!over && (r.kind === 'keep' ? <><td>-</td><td>-</td></> : <><td>{percent(p.share_positive!)}</td><td>{money(p.p10!)}</td></>)}
                    </>}
                  <td>{percent(r.load)}</td>
                  {more && (r.carries && p
                    ? <>{!over && <td>{r.kind === 'keep' ? '-' : money(p.worst_tenth!)}</td>}<td>{hours(r.turnaround_h!)}</td><td>{count(r.cloud_gpu_hours!)}</td><td>{count(r.user_queue_hours!)}</td>{induced && <td>{r.response_capped ? 'over ' : '+'}{percent(r.response - 1)}</td>}</>
                    : <td colSpan={(over ? 3 : 4) + (induced ? 1 : 0)} />)}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="note">
        <button className="link" onClick={() => setMore(!more)} aria-expanded={more}>{more ? 'Fewer columns' : 'More columns'}</button>
        {!over && <> "Pays off" is the share of {view.replicates} simulated years with a net benefit above zero. It is not a probability of the future.</>}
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
      {!rows && <p className="notice">Simulating pools with 1 to 8 more GPUs.</p>}
      {rows && s.overloaded && (firstUsable
        ? <p className="notice">The pool needs {firstUsable} more GPU{firstUsable > 1 ? 's' : ''} to carry this demand. Values start with the GPU after that.</p>
        : <p className="notice">Even 8 more GPUs do not carry this demand.</p>)}
      {rows && <MarginalBars rows={rows} k={k} />}
      {rows?.some((r) => r.net_by_v) && (
        <details>
          <summary>Show as table</summary>
          <table className="data narrow">
            <thead><tr><th scope="col">Added GPU</th><th scope="col">Net benefit / mo</th><th scope="col">Load</th></tr></thead>
            <tbody>{rows.map((r) => <tr key={r.gpu}><th scope="row">{r.gpu}</th><td>{r.net_by_v ? money(r.net_by_v[k]) : '-'}</td><td>{percent(r.load)}</td></tr>)}</tbody>
          </table>
        </details>
      )}
    </section>
  )
}

export function BacktestView({ view }: { view: View }) {
  const r = view.reliability
  return (
    <section aria-labelledby="backtest-title">
      <h2 id="backtest-title">Does the engine reproduce past queues?</h2>
      <p className="lead"><b>{r.label}.</b> {r.reason}</p>
      {r.windows.length > 0 && <>
        <ul className="legend" aria-label="Legend">
          <li><span className="swatch round" style={{ background: 'var(--ink)' }} aria-hidden="true" />Recorded</li>
          <li><span className="swatch round ring" aria-hidden="true" />Simulated</li>
        </ul>
        <BacktestChart windows={r.windows} />
        <details>
          <summary>Show as table</summary>
          <div className="scroll" tabIndex={0} role="region" aria-label="Backtest table">
            <table className="data narrow">
              <thead><tr><th scope="col">28 days from</th><th scope="col">Jobs</th><th scope="col">Recorded wait</th><th scope="col">Simulated wait</th><th scope="col">Off by</th><th scope="col">Predicting zero</th></tr></thead>
              <tbody>{r.windows.map((w) => (
                <tr key={w.begin}><th scope="row">{new Date(w.begin * 1000).toISOString().slice(0, 10)}</th><td>{count(w.jobs)}</td><td>{hours(w.recorded_h)}</td><td>{hours(w.simulated_h)}</td><td>{w.factor.toFixed(2)}x</td><td>{w.zero_factor.toFixed(2)}x</td></tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      </>}
      {r.grade === 'example' && <p className="note">To check your own pool, open Your jobs in the inputs, choose "Use my job log" and pick a Slurm or CSV export.</p>}
      <p className="note">{r.note}</p>
    </section>
  )
}
