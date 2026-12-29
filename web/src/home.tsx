import { useEffect, useState } from 'react'
import { download, hours, money, percent, smallEnough, when } from './format'
import { exampleUrl, LEAD, logUrl } from './examples'
import { Welcome } from './first'
import { pressedEarly, settle } from './handover'
import { HowShort, Star } from './how'
import { chosenPart, Command, MatchColumns, NOT_MODELED, WhichJobs } from './importer'
import { HOUR_HELP, NumberField } from './inputs'
import { PICKS } from './pick'
import { fixFirst, headline, type Pools } from './pools'
import { PugOnRack } from './pug'
import type { LogInfo, Scenario } from './types'
import { ENGINE, EXAMPLE, type Engine } from './useEngine'
import { Button, buttonClass, Choice, Input, RadioGroup, RadioItem } from './ui'

const TryExamples = () => <p className="no-data">Don't have any data? <a href="#examples">Simulate with examples</a></p>

/** Every saved pool with its latest result. */
export function Home({ store }: { store: Pools }) {
  const [message, setMessage] = useState<{ text: string; bad?: boolean } | null>(null)
  const { pools, runs } = store
  const first = pools.every((p) => p.id.startsWith('example'))
  const latest = runs.filter((r) => r.engine === ENGINE).slice(0, 6)      // answers of earlier versions stay in History
  const [opening, setOpening] = useState(pressedEarly)
  const open = async (id: string, tab: string) => {
    setOpening(true)
    try { await store.addExample(id); location.hash = `#pool/${id}/${tab}` } catch { location.hash = '#examples' }
  }
  // Fetched before anything else, so the main button opens at once on a slow connection.
  useEffect(() => {
    settle(Promise.all([exampleUrl(LEAD), logUrl(LEAD)].map((x) => fetch(x).then((r) => r.blob()))))
    if (opening) void open(LEAD, 'why')
  }, [])
  const name = (id: string) => pools.find((p) => p.id === id)?.scenario.name
  const restore = async (file?: File) => {
    if (!file) return
    try {
      smallEnough(file)
      const { pools: n, models, pick } = store.restore(await file.text())
      const said = [
        n ? `Restored ${n} pool${n > 1 ? 's' : ''}.` : models || pick ? '' : 'Everything in this backup is already here.',
        models === 'restored' ? 'Restored your AI model comparison.' : models === 'blocked' ? 'This browser refused to store the model comparison.'
          : models === 'kept' ? 'You already have an AI model comparison here, so it was kept. To use the one in the backup, import this file on the Balancing models page.' : '',
        pick === 'restored' ? 'Restored your model test.' : pick === 'blocked' ? 'This browser refused to store the model test.'
          : pick === 'kept' ? 'You already have a model test here, so it was kept.' : '',
      ]
      setMessage({ text: said.filter(Boolean).join(' ') })
    } catch (e) { setMessage({ text: (e as Error).message, bad: true }) }
  }
  const paths = <>
    <div className="entries">
      <section aria-labelledby="cluster-title">
        <h2 id="cluster-title">I run or study a shared cluster</h2>
        <p>Load a Slurm or CSV job log. See why jobs waited, then which fix would help most.</p>
        <a href="#new/log">Load a job log</a>
      </section>
      <section aria-labelledby="lab-title">
        <h2 id="lab-title">Our startup shares a few GPUs</h2>
        <p>No log needed. Enter GPUs, people, how busy and a typical job length. Compare fixing the queue, renting and buying in dollars a month.</p>
        <a href="#new">Enter a few numbers</a>
        <button className="link" onClick={() => void open('example-lab', 'overview')}>See a made-up startup lab</button>
      </section>
      <section aria-labelledby="solo-title">
        <h2 id="solo-title">I run models at home</h2>
        <p>Find out which model to run on a big batch of tasks, and if you have tested enough to choose.</p>
        <a href={`#pick/${PICKS[0].id}`}>Which model should you run?</a>
      </section>
    </div>
    <section aria-labelledby="tools-title">
      <h2 id="tools-title">More tools</h2>
      <ul className="examples">
        <li>
          <span><b>Which model should you run?</b></span>
          <p>See if you know enough to choose, or need to test more.</p>
          <a className={buttonClass()} href="#pick" aria-label="Open Which model should you run?">Open</a>
        </li>
        <li>
          <span><b>Balancing models</b></span>
          <p>Split the work between a big model and a small one.</p>
          <a className={buttonClass()} href="#models" aria-label="Open Balancing models">Open</a>
        </li>
      </ul>
    </section>
  </>
  return (
    <main className="home">
      {first && <>
        <Welcome opening={opening} open={() => void open(LEAD, 'why')} />
        {paths}
        <section aria-labelledby="do-title">
          <h2 id="do-title">With your own GPUs</h2>
          <ol className="steps">
            <li>Load a Slurm or CSV job log with start times. No log? Enter how many GPUs you share and how busy they are.</li>
            <li>See why jobs waited. Then your own jobs are replayed with one change at a time, and the fixes are ranked.</li>
            <li>Compare what fixing, renting and buying cost. Change any number and it runs again.</li>
          </ol>
          <TryExamples />
        </section>
      </>}
      {(!first || pools.length > 1) && <section aria-labelledby="pools-title">
        <div className="bar">
          {first ? <h2 id="pools-title">Pools</h2> : <h1 id="pools-title">Pools</h1>}
          {!first && <a className={buttonClass('main')} href="#new">New pool</a>}
        </div>
        {pools.length === 0 ? <p>No pools yet.</p> : (
          <ul className="pools">
            {pools.map((p) => {
              const w = p.scenario.workload, x = p.summary, first = fixFirst(p)
              return (
                <li key={p.id}>
                  <a href={`#pool/${p.id}`}>
                    <span className="who"><b>{p.scenario.name}</b><small>{p.scenario.pool.gpus} GPUs, {w.kind === 'synthetic' ? `${percent(w.load)} busy` : p.logName ?? 'job log'}</small></span>
                    <span className="does">{first ? <>{first.name}<small>{first.gain}{x?.advice === 'full' && x.move && ` Of buying, renting and scheduling: ${x.move}.`}</small></> : <>{headline(x, p.old)}{x?.advice === 'full' && x.assumes && <small>{x.assumes}</small>}</>}</span>
                    <span className="gain">{first ? <>{money(first.month)}<small>staff cost a month</small></> : x?.advice === 'full' && x.net !== null && x.net > 0 ? <>{money(x.net)}<small>gain a month</small></> : x?.advice === 'full' && x.overloaded && x.cash !== null ? <>{money(x.cash)}<small>added cost a month</small></> : null}</span>
                    <small className="at-time">{p.updated ? when(p.updated) : 'Example'}</small>
                  </a>
                </li>
              )
            })}
          </ul>
        )}
      </section>}
      {!first && paths}
      {latest.length > 0 && !first && (
        <section aria-labelledby="recent-title">
          <h2 id="recent-title">Recent results</h2>
          <ul className="recent">
            {latest.map((r) => (
              <li key={r.id}>
                <small>{when(r.at)}</small>
                <span><a href={`#pool/${r.pool}/history`}>{name(r.pool)}</a>: {pools.some((p) => p.id === r.pool && fixFirst(p)) && 'of buying, renting and scheduling, '}{headline(r.summary)}{r.summary.wait !== null && r.summary.advice === 'full' ? `, ${hours(r.summary.wait)} average wait` : ''}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {first && <HowShort />}
      <section aria-labelledby="data-title">
        <h2 id="data-title">Your data</h2>
        <p className="note">
          Your pools, results, job logs, model comparison and model test are saved in this browser, on this computer. G-PUGGs has no server, accounts or
          tracking, so nobody else can see them, including whoever made the app. Deleting a pool erases its results, history and
          job log.
        </p>
        <p className="note">Clearing this browser's site data also erases everything, so keep a backup file. Backups leave out job logs.
        </p>
        <p className="note">Saved work belongs to this web address, {location.host}. It does not follow to another address, browser or computer. Back up here and restore there.</p>
        <div className="row">
          <Button onClick={() => download(`gpuggs-backup-${new Date().toISOString().slice(0, 10)}.json`, 'application/json', store.backup())}>Back up</Button>
          <label className={buttonClass()}>Restore a backup<input type="file" accept=".json,application/json" onChange={(e) => { void restore(e.target.files?.[0]); e.target.value = '' }} /></label>
        </div>
        {message && <p className={message.bad ? 'problem' : ''} role={message.bad ? 'alert' : 'status'}>{message.text}</p>}
      </section>
      {!first && <HowShort />}
      <Star />
    </main>
  )
}

const EXAMPLE_USERS = (EXAMPLE.workload as Extract<Scenario['workload'], { kind: 'synthetic' }>).users

/** The few numbers a pool needs. The rest starts from the example and can be changed later. */
export function NewPool({ store, engine }: { store: Pools; engine: Engine }) {
  const [name, setName] = useState('')
  const [gpus, setGpus] = useState(8)
  const [own, setOwn] = useState(location.hash === '#new/log')
  const [file, setFile] = useState<File | null>(null)
  const [info, setInfo] = useState<LogInfo | null>(null)      // what the chosen file holds
  const [work, setWork] = useState<Extract<Scenario['workload'], { kind: 'import' }>>({ kind: 'import' })
  const { ask, status } = engine
  useEffect(() => {
    setInfo(null)
    setWork({ kind: 'import' })
    if (!file || status !== 'ready') return
    let live = true
    void (async () => {
      const text = file.size > 200e6 ? JSON.stringify({ error: 'The file is over the limit of 200 MB. Export a shorter period.' }) : await ask('look', JSON.stringify({ log: await file.text() }))
      if (live && text) setInfo(JSON.parse(text) as LogInfo)
    })().catch((e: Error) => { if (live) setInfo({ error: e.message }) })
    return () => { live = false }
  }, [file, status, ask])
  const read = info?.error === null ? info : null
  const { done: picked = false, peak = null } = read ? chosenPart(read, work) : {}
  const [load, setLoad] = useState(70)
  const [length, setLength] = useState(1)
  const [people, setPeople] = useState(EXAMPLE_USERS)
  const [policy, setPolicy] = useState('easy')
  const [v, setV] = useState(1)
  const [making, setMaking] = useState(false)
  const [problem, setProblem] = useState('')
  const sample = async () => {
    const got = await fetch('sample-jobs.csv').catch(() => null)
    if (!got?.ok) return setProblem('The sample log did not load.')
    setProblem('')
    setFile(new File([await got.blob()], 'sample-jobs.csv'))
    setGpus(8)
  }
  const base = EXAMPLE.workload as Extract<Scenario['workload'], { kind: 'synthetic' }>
  const create = async () => {
    setMaking(true)
    const id = await store.create({
      ...EXAMPLE, name: name.trim() || `Pool ${store.pools.length + 1}`, v: own ? EXAMPLE.v : v, pool: { ...EXAMPLE.pool, gpus, policy },
      options: policy === 'fcfs' ? [...EXAMPLE.options, { kind: 'reschedule' }] : EXAMPLE.options,
      workload: own ? work : {
        ...base, users: people, load: load / 100, median_runtime_h: length, max_runtime_h: Math.max(base.max_runtime_h, length),
        gpu_mix: base.gpu_mix.filter(([size]) => size <= gpus),
      },
    }, own ? file : null)
    location.hash = `#pool/${id}`
  }
  return (
    <main className="new">
      <form onSubmit={(e) => { e.preventDefault(); void create() }}>
        <h1>New pool</h1>
        <div className="field">
          <label htmlFor="pool-name">Name</label>
          <Input id="pool-name" type="text" value={name} maxLength={60} placeholder="Vision lab" autoComplete="off" onChange={(e) => setName(e.target.value)} />
        </div>
        <NumberField label="GPUs in the pool" unit="GPUs" value={gpus} min={1} max={512} whole onChange={setGpus} />
        <fieldset className="source">
          <legend>Jobs</legend>
          <RadioGroup aria-label="Jobs" value={own ? 'log' : 'describe'} onValueChange={(x) => setOwn(x === 'log')}>
            <RadioItem value="describe" label="Describe them" />
            <RadioItem value="log" label="Use a Slurm or CSV job log" />
          </RadioGroup>
        </fieldset>
        {own ? (
          <div className="field">
            <p>Slurm: run this with your own dates, then choose the file it writes. Use at least 4 weeks.</p>
            <Command />
            <p>Or a CSV with submit, start and end times and GPUs for each job.</p>
            <span className="with-unit">
              <label className={buttonClass()}>Choose file<input type="file" accept=".csv,.txt,.tsv,text/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
              <span className="unit">{file?.name ?? 'No file chosen'}</span>
            </span>
            {file && !info && status !== 'failed' && <p className="note" role="status">Reading the file.</p>}
            {info?.error && <p className="problem" role="alert">{info.error}</p>}
            {file && info && <MatchColumns key={file.name + file.size} file={file} info={info} engine={engine} done={setFile} />}
            {read && <WhichJobs info={read} w={work} pick={setWork} />}
            {peak && peak !== gpus && <p>At most {peak} GPUs were in use at once in this log. That is a first guess to check, because the pool may have more. <button type="button" className="link" onClick={() => setGpus(peak)}>Use {peak}</button></p>}
            <small>The file is stored in this browser with the pool. It is not uploaded.</small>
            <small>{NOT_MODELED}</small>
            <p className="no-data">No log at hand: <button type="button" className="link" onClick={() => void sample()}>use a made-up one</button> or <a href="sample-jobs.csv" download>download it</a> to see the format.</p>
            {problem && <p className="problem" role="alert">{problem}</p>}
          </div>
        ) : <>
          <NumberField label="People who share them" unit="people" value={people} min={1} max={1000} whole onChange={setPeople} />
          <NumberField label="Share of the time the GPUs are busy" unit="%" value={load} min={1} max={300} onChange={setLoad} help="Above 100 means more work arrives than the pool can do." />
          <NumberField label="Length of a typical job" unit="hours" value={length} min={0.01} max={1000} onChange={setLength} help="Half your jobs run shorter, half run longer." />
        </>}
        <div className="field">
          <label htmlFor="rule">How jobs start</label>
          <Choice id="rule" value={policy} onChange={setPolicy} options={[['easy', 'Small jobs can go ahead into gaps (backfill)'], ['fcfs', 'Strictly in order']]} />
          <small>Slurm uses backfill unless it was turned off. A plain list or a chat channel is in order.</small>
        </div>
        {!own && <NumberField label="Value of getting one job's result an hour sooner" unit="$" value={v} min={0} max={1e6} onChange={setV}
          help={HOUR_HELP} />}
        <div className="go">
          <Button look="main" size="large" disabled={making || (own && (!file || (status !== 'failed' && !picked)))}>Create and run</Button>
          <a href="#">Cancel</a>
        </div>
        <TryExamples />
        <p className="note">Prices and options start from the example. You can change them in the pool's inputs.</p>
      </form>
      <div>
        <PugOnRack gpus={gpus} load={own ? null : load / 100} />
        <div className="fit">
          <section aria-labelledby="fit-title">
            <h2 id="fit-title">Good fit</h2>
            <p>One pool of similar GPUs with a shared queue.</p>
          </section>
          <section aria-labelledby="unfit-title">
            <h2 id="unfit-title">Not a good fit</h2>
            <ul className="plain-list">
              <li>Mixed GPUs. <a href="https://github.com/deionchaudhary1/compute-scope" target="_blank" rel="noreferrer">ComputeScope</a> simulates those.</li>
              <li>Heavy use of priorities or fairshare.</li>
            </ul>
          </section>
        </div>
      </div>
    </main>
  )
}
