import type { ReactNode } from 'react'
import { NumberField } from './inputs'
import { PugOnCard } from './pug'
import type { Engine } from './useEngine'
import type { Scenario } from './types'

export function Home({ onExample }: { onExample: () => void }) {
  return (
    <main className="home">
      <div className="hero">
        <div>
          <h1>Should you buy more GPUs?</h1>
          <p className="pitch">
            G-PUGGs simulates the queue for your shared GPUs. Then it compares buying more, renting cloud,
            changing the scheduler and speeding up code.
          </p>
          <div className="row">
            <a className="button big primary" href="#setup">Set up my GPUs</a>
            <a className="button big" href="#results" onClick={onExample}>See an example</a>
          </div>
          <p className="note">Runs in your browser. Your data never leaves this computer.</p>
        </div>
        <div className="picture"><PugOnCard /></div>
      </div>
      <section aria-labelledby="how-title">
        <h2 id="how-title">How it works</h2>
        <ol className="how">
          <li><h3>Describe your GPUs</h3><p>Answer three short questions, or use a job log from Slurm or a CSV file.</p></li>
          <li><h3>It replays a year, many times</h3><p>Every option faces the same simulated jobs, at today's demand and at higher demand.</p></li>
          <li><h3>See what pays off</h3><p>Get one plain answer, then the costs, waits and limits behind it.</p></li>
        </ol>
        <p className="note">G-PUGGs compares options under demand you choose. It does not predict the future or promise a return.</p>
      </section>
    </main>
  )
}

const BUSY = [['Quiet', .4], ['Steady', .7], ['Packed', .9]] as const

export function Setup({ scenario: s, change, engine, source }: {
  scenario: Scenario; change: (s: Scenario) => void; engine: Engine; source: ReactNode
}) {
  const w = s.workload
  const waiting = engine.readingLog
  return (
    <main className="setup">
      <h1>Tell us about your GPUs</h1>
      <p className="pitch">Rough numbers are fine. You can change everything later.</p>
      {engine.status === 'failed' && <p className="notice bad" role="alert">The engine did not load, so your own numbers cannot be simulated. Reload the page to try again. ({engine.failure})</p>}
      <ol className="questions">
        <li>
          <h2>How many GPUs do you share?</h2>
          <NumberField label="GPUs in the pool" unit="GPUs" value={s.pool.gpus} min={1} max={512} whole onChange={(gpus) => change({ ...s, pool: { ...s.pool, gpus } })} />
        </li>
        <li>
          <h2>What runs on them?</h2>
          <div className="fields">
            {source}
            {w.kind === 'synthetic' && <>
              <div className="field">
                <span id="busy">How busy are they?</span>
                <div className="row" role="group" aria-labelledby="busy">
                  {BUSY.map(([name, load]) => (
                    <button key={name} className="choice" aria-pressed={w.load === load} onClick={() => change({ ...s, workload: { ...w, load } })}>
                      {name}<small>{load * 100}% in use</small>
                    </button>
                  ))}
                </div>
              </div>
              <NumberField label="How long does a typical job run?" unit="hours" value={w.median_runtime_h} min={0.01} max={1000}
                onChange={(x) => change({ ...s, workload: { ...w, median_runtime_h: x, max_runtime_h: Math.max(w.max_runtime_h, x) } })}
                help="Half of your jobs are shorter than this, half are longer." />
            </>}
          </div>
        </li>
        <li>
          <h2>What is an hour of waiting worth?</h2>
          <NumberField label="Value of getting one job's result an hour sooner" unit="$ per hour" value={s.v} min={0} max={1e6} onChange={(v) => change({ ...s, v })}
            help="Not sure? Keep this. The results show other values next to it." />
        </li>
      </ol>
      <div className="row">
        {waiting || engine.invalid
          ? <button className="big primary" disabled>Show my results</button>
          : <a className="button big primary" href="#results">Show my results</a>}
        <a className="button big" href="#">Back</a>
      </div>
      {engine.invalid && <p className="problem" role="alert">{engine.invalid}</p>}
      <p className="note">Costs start with example prices. Check them under Inputs before you rely on a result.</p>
    </main>
  )
}
