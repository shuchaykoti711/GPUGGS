import { useEffect, useMemo, useRef, useState } from 'react'
import { count, move } from './format'
import type { Replay, ReplayPool, View } from './types'
import type { Engine } from './useEngine'
import { Button } from './ui'

type Job = { n: number; submit: number; left: number; start: number; end: number; gpus: number; cloud: boolean; bays: number[] }
interface Played { id: string; gpus: number; jobs: Job[] }

/** Give every job the lowest free bays. GPUs are identical, so which ones it gets is only for the picture. */
export function place(pool: ReplayPool): Played {
  const jobs = pool.jobs.map(([n, submit, left, start, end, gpus, cloud]): Job =>
    ({ n, submit: submit!, left: left ?? Infinity, start: start ?? Infinity, end: end ?? Infinity, gpus, cloud: !!cloud, bays: [] }))
  const until = new Array<number>(pool.gpus).fill(-Infinity)
  for (const j of jobs.filter((x) => !x.cloud && x.start < Infinity).sort((a, b) => a.start - b.start)) {
    for (let i = 0; i < until.length && j.bays.length < j.gpus; i++) if (until[i] <= j.start) { j.bays.push(i); until[i] = j.end }
  }
  return { id: pool.id, gpus: pool.gpus, jobs }
}

/** What the pool looks like at hour t. */
export function frame(pool: Played, t: number) {
  const bays = new Array<Job | null>(pool.gpus).fill(null)
  const line: Job[] = []
  let cloud = 0, waited = 0
  for (const j of pool.jobs) {
    if (j.submit > t) continue
    waited += Math.max(0, Math.min(t, j.start) - Math.max(0, j.submit))
    if (j.end <= t) continue
    if (j.left > t) line.push(j)
    else if (j.cloud) cloud += 1
    else for (const b of j.bays) bays[b] = j
  }
  return { bays, line: line.sort((a, b) => a.submit - b.submit), cloud, waited, free: bays.filter((b) => !b).length }
}

const LINE = 6
const jobs = (n: number) => `${count(n)} job${n === 1 ? '' : 's'}`
function status({ free, line }: ReturnType<typeof frame>) {
  if (!line.length) return free ? `${free} free. Nobody is waiting.` : 'Every GPU is busy. Nobody is waiting.'
  if (!free) return `Every GPU is busy. ${jobs(line.length)} waiting.`
  return `${free} free, too few for the first job in line, which needs ${line[0].gpus}. ${jobs(line.length)} waiting.`
}

function Side({ pool, t, title }: { pool: Played; t: number; title: string }) {
  const f = frame(pool, t)
  const cols = pool.gpus <= 8 ? pool.gpus : pool.gpus <= 64 ? Math.ceil(pool.gpus / Math.ceil(pool.gpus / 12)) : 32
  const rows = Math.ceil(pool.gpus / cols), w = 480 / cols, h = Math.min(52, Math.max(12, 200 / rows)), gap = cols > 16 ? 2 : 4
  return (
    <section className="side-by-side">
      <h2>{title}</h2>
      <svg viewBox={`0 0 480 ${rows * h}`} role="img" aria-label={`${pool.gpus - f.free} of ${pool.gpus} GPUs busy`}>
        {f.bays.map((j, i) => <rect key={i} x={(i % cols) * w + gap / 2} y={Math.floor(i / cols) * h + gap / 2} width={w - gap} height={h - gap} className={j ? `job-${j.n % 3}` : 'bay'} />)}
      </svg>
      <p className="total"><b>{count(f.waited)} h</b> spent waiting so far, all jobs added up</p>
      <p className="now">{status(f)}</p>
      <ol className="queue" aria-label="Jobs waiting">
        {f.line.slice(0, LINE).map((j) => (
          <li key={j.n}><span aria-hidden="true">{'▮'.repeat(Math.min(j.gpus, 8))}</span>{j.gpus} GPU{j.gpus > 1 ? 's' : ''}<small>waiting {t - j.submit < 1 ? 'under 1' : Math.floor(t - j.submit)} h</small></li>
        ))}
        {f.line.length > LINE && <li className="more">and {count(f.line.length - LINE)} more</li>}
      </ol>
      {pool.jobs.some((j) => j.cloud) && <p className="note">{f.cloud ? `${jobs(f.cloud)} in the cloud.` : 'Nothing in the cloud.'}</p>}
    </section>
  )
}

const SPEEDS = [['Slow', 1], ['Normal', 3], ['Fast', 12]] as const

/** One week of the simulated queue, played for the current pool and one option with the same jobs. */
export function Watch({ engine, view, best }: { engine: Engine; view: View; best: string | null }) {
  const others = view.options.filter((o) => o.kind !== 'keep')
  const keep = view.options.find((o) => o.kind === 'keep')!
  const [picked, setPicked] = useState<string | null>(null)
  const other = others.find((o) => o.id === picked) ?? others.find((o) => o.id === best) ?? others[0]
  const { status: engineStatus, valid, askReplay } = engine
  useEffect(() => {
    if (engineStatus === 'ready' && valid) askReplay([keep.id, ...(other ? [other.id] : [])])
  }, [engineStatus, valid, askReplay, keep.id, other])

  const replay = useMemo(() => (engine.replay ? JSON.parse(engine.replay) as Replay : null), [engine.replay])
  const pools = useMemo(() => replay?.pools.map(place) ?? [], [replay])
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(() => !matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [speed, setSpeed] = useState(3)
  const last = useRef(0)
  const end = replay?.hours ?? 168
  const running = playing && !!replay && t < end
  useEffect(() => {
    if (!running) return
    let id = requestAnimationFrame(function tick(at) {
      const passed = last.current ? Math.min(at - last.current, 100) : 0
      last.current = at
      setT((x) => Math.min(end, x + passed / 1000 * speed))
      id = requestAnimationFrame(tick)
    })
    return () => { cancelAnimationFrame(id); last.current = 0 }
  }, [running, speed, end])

  if (!replay) return <p className="empty" role="status">{engineStatus === 'failed' ? 'The replay needs the engine, which did not load.' : 'Loading the engine. The replay starts in a few seconds.'}</p>
  const shown = Math.min(t, end - 1e-6)
  const day = Math.floor(shown / 24) + 1, hour = Math.floor(shown % 24)
  return (
    <section className="watch" aria-label="Replay of one week">
      <p className="lead">One simulated week, with the same jobs on both sides. Each block is a GPU. A lit block is working, and blocks of the same job share a shade.</p>
      <div className="controls">
        <Button onClick={() => { if (t >= end) { setT(0); setPlaying(true) } else setPlaying(!playing) }}>{t >= end ? 'Play again' : playing ? 'Pause' : 'Play'}</Button>
        <output>Day {day}, {String(hour).padStart(2, '0')}:00</output>
        <input type="range" aria-label="Time in the week" aria-valuetext={`Day ${day}, ${hour}:00`} min={0} max={end} step={1} value={t} onChange={(e) => setT(+e.target.value)} />
        <select aria-label="Speed" value={speed} onChange={(e) => setSpeed(+e.target.value)}>{SPEEDS.map(([name, x]) => <option key={name} value={x}>{name}</option>)}</select>
      </div>
      {others.length > 0 && <div className="field at">
        <label htmlFor="other">Compare with</label>
        <select id="other" value={other?.id} onChange={(e) => setPicked(e.target.value)}>{others.map((o) => <option key={o.id} value={o.id}>{move(o)}{o.id === best ? ' (comes first)' : ''}</option>)}</select>
      </div>}
      <div className="pair">
        {pools.map((p, i) => <Side key={i} pool={p} t={shown} title={i ? move(view.options.find((o) => o.id === p.id) ?? { id: p.id, kind: 'keep' }) : 'The pool today'} />)}
      </div>
      <p className="note">
        {replay.crowded ? 'More work arrives than this pool can finish, so the replay starts with an empty pool to show the line growing.'
          : "The week shown is the one whose average wait is closest to this pool's usual wait. Costs and savings come from the full simulation, not from this week."}
      </p>
    </section>
  )
}
