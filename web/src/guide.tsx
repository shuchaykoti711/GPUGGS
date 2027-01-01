import { useEffect, useState, type ReactNode } from 'react'
import { SOURCE } from './first'
import { colorOf, demandTitle, money, percent, rate } from './format'
import lab from './generated/example.json'
import numbers from './generated/how.json'
import models from './generated/models.json'
import { Apart, Ranges, Schedule, Sources, Star, type Bar } from './how'
import { late } from './results'
import type { Row, View } from './types'
import { Button, Fold, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow, Tabs, TabsContent, TabsList, TabsTrigger } from './ui'

/* The full method, in five chapters. Each step has one idea, a picture to try, and the details folded below it.
   Numbers in the pictures come from generated/, which web/scripts/precompute.py writes. */
const DemandLines = late((x) => x.DemandLines), HeliosDots = late((x) => x.HeliosDots)
const VIEW = lab.view as unknown as View

/** One choice out of a few, as a row of buttons. */
function Pick<T extends string | number>({ label, options, value, onChange }: { label: string; options: readonly (readonly [T, string])[]; value: T; onChange: (x: T) => void }) {
  return (
    <div className="pick-one" role="group" aria-label={label}>
      <span>{label}</span>
      {options.map(([x, words]) => <Button key={x} aria-pressed={x === value} onClick={() => onChange(x)}>{words}</Button>)}
    </div>
  )
}

/** A step: what it does in a sentence or two, a picture, and the rest for who wants it. */
const Step = ({ title, short, picture, more, children }: { title: string; short: ReactNode; picture: ReactNode; more?: string; children?: ReactNode }) => (
  <section className="step">
    <div>
      <h2>{title}</h2>
      <p>{short}</p>
      {children && <Fold title={more ?? 'More detail'}>{children}</Fold>}
    </div>
    <div className="try">{picture}</div>
  </section>
)

/** Bars with their numbers written out, so they need no axis. */
const Bars = ({ rows, most }: { rows: { name: string; part: number; text: string; look?: string }[]; most: number }) => (
  <ul className="bars">
    {rows.map((r) => (
      <li key={r.name}><span>{r.name}</span><b>{r.text}</b><i className={r.look ?? 'fix'} style={{ width: `${Math.max(0, r.part / most) * 100}%` }} /></li>
    ))}
  </ul>
)
const Key = ({ items }: { items: [look: string, words: string][] }) => (
  <p className="key">{items.map(([look, words]) => <span key={words}><i className={`swatch ${look}`} />{words}</span>)}</p>
)

/* The queue */
const PATHS = {
  log: [['Read the log', 'When each job was submitted, started and ended, and how many GPUs it took.'], ['Replay it', 'The same jobs go through the queue again, to see if the waits come out right.'],
    ['Change one thing', 'Backfill, fewer idle jobs, more GPUs. Each one is replayed by itself.'], ['Compare', 'You see which fix helps most, what it costs, and if the answer holds up.']],
  none: [['Enter a few numbers', 'GPUs, people, how busy, and a typical job length.'], ['Make up jobs', 'Random jobs that match those numbers, 60 times over.'],
    ['Try each option', 'Every option gets the same 60 job histories.'], ['Add the prices', 'You see what each option gains or costs a month.']],
} as const
function Path() {
  const [from, setFrom] = useState<keyof typeof PATHS>('log')
  return (
    <>
      <Pick label="I have" options={[['log', 'A job log'], ['none', 'No log']]} value={from} onChange={setFrom} />
      <ol className="stages path">{PATHS[from].map(([name, words]) => <li key={name}><b>{name}</b> {words}</li>)}</ol>
    </>
  )
}

const Lengths = () => {
  const most = Math.max(...numbers.lengths.flatMap((x) => [x.jobs, x.time]))
  return (
    <figure>
      <Key items={[['short', 'Share of jobs'], ['free', 'Share of GPU time']]} />
      <ul className="twin">
        {numbers.lengths.map((x) => (
          <li key={x.name}>
            <span>{x.name}</span>
            <div>
              <p><i className="swatch short" style={{ width: `${(x.jobs / most) * 80}%` }} />{percent(x.jobs)}</p>
              <p><i className="swatch free" style={{ width: `${(x.time / most) * 80}%` }} />{x.time < 0.005 ? 'under 1%' : percent(x.time)}</p>
            </div>
          </li>
        ))}
      </ul>
      <figcaption>Made-up jobs with the example settings. Jobs over a day are about 5% of jobs and use about half of the GPU time.</figcaption>
    </figure>
  )
}

const A: Bar = { name: 'A', from: 0, to: 10, gpu: 0, gpus: 3 }, B: Bar = { name: 'B', from: 10, to: 15, gpu: 0, gpus: 4 }
const PLANS: Record<string, { bars: Bar[]; words: string }> = {
  order: { bars: [A, B, { name: 'C', from: 15, to: 21, gpu: 3, gpus: 1 }], words: 'B needs all four GPUs, so it waits for A. C is behind B, so it waits until hour 15 while one GPU sits idle.' },
  backfill: { bars: [A, B, { name: 'C', from: 2, to: 8, gpu: 3, gpus: 1 }], words: 'C starts at hour 2. It ends at 8, so B can still start at 10. Nobody waits longer.' },
  wrong: { bars: [A, { ...B, from: 22, to: 27 }, { name: 'C', from: 2, to: 22, gpu: 3, gpus: 1 }], words: 'C said 6 hours but ran 20. Now B waits until hour 22. Good time limits matter.' },
}
function Order() {
  const [plan, setPlan] = useState('order')
  const { bars, words } = PLANS[plan]
  return (
    <figure className="schedules">
      <Pick label="Rule" options={[['order', 'In order'], ['backfill', 'Backfill'], ['wrong', 'Backfill, wrong guess']]} value={plan} onChange={setPlan} />
      <Schedule title={words} bars={bars} hours={27} />
      <figcaption aria-live="polite">{words} Four GPUs, hours along the bottom.</figcaption>
    </figure>
  )
}

/* Why jobs wait */
/** The example in docs/math.md: 4 GPUs, A holds 3 of them from hour 1 to 10, and B wants 2 from hour 1 and starts at 11. */
function FreeNow() {
  const [hour, setHour] = useState(4)
  const free = hour < 10 ? 1 : 4, enough = free >= 2
  return (
    <figure className="free-now">
      <label htmlFor="free-hour">Drag through the wait: <b>hour {hour}</b></label>
      <input id="free-hour" type="range" min={1} max={10} value={hour} onChange={(e) => setHour(Number(e.target.value))} />
      <div className="gpus" aria-hidden="true">{[0, 1, 2, 3].map((g) => <i key={g} className={g < 4 - free ? 'used' : ''}>{g < 4 - free ? 'Job A' : 'Free'}</i>)}</div>
      <p aria-live="polite"><i className={`swatch ${enough ? 'free' : 'short'}`} />Job B needs 2 GPUs and {free} {free === 1 ? 'is' : 'are'} free. {enough ? 'Enough were free, but it still waited.' : 'Too few are free.'}</p>
      <div className="split-bar" role="img" aria-label="Of a 10 hour wait, too few GPUs were free for 9 hours and enough were free for 1."><i className="swatch short" style={{ flex: 9 }} /><i className="swatch free" style={{ flex: 1 }} /></div>
      <figcaption>B waits 10 hours. For 9 too few GPUs were free, and for 1 enough were.</figcaption>
    </figure>
  )
}

const signed = (x: number) => (Math.abs(x) < 0.005 ? '0%' : x < 0 ? `${percent(-x)} worse` : percent(x))
const Fixes = () => (
  <figure>
    <Key items={[['fix', 'No new GPUs'], ['grow', 'More GPUs']]} />
    <Bars most={1} rows={numbers.fixes.map((f) => ({ name: f.name, part: f.gain[0], look: f.new ? 'grow' : 'fix', text: [...new Set(f.gain.map(signed))].join(' to ') }))} />
    <figcaption>How much less waiting, in the made-up Blocked line example. Two numbers mean a low and a high guess. The bar shows the low one. Sharing is ranked on the time jobs finish, so running slower counts against it.</figcaption>
  </figure>
)

const { idle, share, bar } = numbers.guesses
/** Every mix here was replayed. The picture only looks the result up. */
function Guesses() {
  const [held, setHeld] = useState(idle[0].at), [part, setPart] = useState(share[0].at), [slow, setSlow] = useState(1.2)
  const rows = [{ name: 'Stop idle jobs', gain: idle.find((x) => x.at === held)!.gain }, { name: 'Let small jobs share a GPU', gain: share.find((x) => x.at === part)!.gain.find((x) => x.slower === slow)!.gain }]
  const winner = rows.filter((r) => r.gain >= bar).sort((a, b) => b.gain - a.gain)[0]
  return (
    <figure className="guesses">
      <Pick label="Idle jobs hold" options={idle.map((x) => [x.at, percent(x.at)] as const)} value={held} onChange={setHeld} />
      <Pick label="Jobs that share" options={share.map((x) => [x.at, percent(x.at)] as const)} value={part} onChange={setPart} />
      <Pick label="They run" options={share[0].gain.map((x) => [x.slower, `${x.slower}x as long`] as const)} value={slow} onChange={setSlow} />
      <p className="verdict" aria-live="polite">{winner ? <>The answer changes: <b>{winner.name[0].toLowerCase() + winner.name.slice(1)}</b></> : <>The answer stays: <b>more GPUs</b></>}</p>
      <div className="with-bar" style={{ '--bar': bar / 0.4 } as React.CSSProperties}>
        <Bars most={0.4} rows={rows.map((r) => ({ name: r.name, part: r.gain, text: signed(r.gain), look: r.gain >= bar ? 'fix' : 'grow' }))} />
      </div>
      <figcaption>A test log with 32 GPUs, where the answer is more GPUs. The line marks {percent(bar)}. A fix that needs no new GPUs takes over from there. Each fix was replayed by itself.</figcaption>
    </figure>
  )
}

/* Fix, rent or buy */
const KEEP = 'Keep current pool', SHOWN = [KEEP, 'Buy 1 GPU', 'Rent after 4 h'], COLORS = { 'Buy 1 GPU': 1, 'Rent after 4 h': 4 }
const LINES = SHOWN.map((id) => ({ id, color: colorOf(COLORS, id), points: VIEW.scenarios.flatMap((s) => {
  const r = s.options.find((o) => o.id === id)!
  return r.wait_h === null ? [] : [{ m: s.multiplier, wait: r.wait_h }]
}) }))
/** Made-up dice, one for each of eight jobs. Two are under 0.25, so +25% copies two. */
const DICE = [0.08, 0.62, 0.91, 0.17, 0.44, 0.73, 0.35, 0.56]
function Demand() {
  const [name, setName] = useState('same')
  const { multiplier } = VIEW.scenarios.find((s) => s.name === name)!
  const wait = (id: string) => LINES.find((l) => l.id === id)!.points.find((p) => p.m === multiplier)?.wait
  return (
    <figure>
      <Pick label="Demand" options={VIEW.scenarios.map((s) => [s.name, s.name === 'same' ? 'Today' : s.name] as const)} value={name} onChange={setName} />
      <div className="dice" role="img" aria-label={`Eight jobs become ${DICE.reduce((n, u) => n + [0, 1].filter((k) => k + u < multiplier).length, 0)}.`}>
        {DICE.map((u) => <span key={u}>{[0, 1].map((k) => <i key={k} className={k + u < multiplier ? (k ? 'copy' : 'kept') : ''} />)}</span>)}
      </div>
      <Key items={[['short', "Today's jobs"], ['free', 'Extra copies']]} />
      <DemandLines lines={LINES} at={multiplier} />
      <p className="key">{LINES.map((l) => <span key={l.id}><i className="swatch" style={{ background: l.color }} />{l.id}: <b>{wait(l.id) === undefined ? 'queue keeps growing' : `${wait(l.id)!.toFixed(1)} h`}</b></span>)}</p>
      <figcaption>Average wait in the example lab at {demandTitle(name)}. A line stops where there is more work than GPUs.</figcaption>
    </figure>
  )
}

const OPTIONS = VIEW.scenarios.find((s) => s.name === 'same')!.options.filter((o) => o.kind !== 'keep' && !o.guess)
function Worth() {
  const [k, setK] = useState(VIEW.v_grid.indexOf(VIEW.v))
  const rows = OPTIONS.map((o) => ({ id: o.id, cost: o.cash!, net: o.by_v[k].net! })).map((r) => ({ ...r, value: r.net + r.cost }))
  const most = Math.max(...rows.flatMap((r) => [r.value, r.cost])), best = rows.reduce((a, b) => (b.net > a.net ? b : a))
  return (
    <figure>
      <Pick label="One hour sooner is worth" options={VIEW.v_grid.map((v, i) => [i, rate(v)] as const)} value={k} onChange={setK} />
      <p className="verdict" aria-live="polite">{best.net > 0 ? <><b>{best.id}</b> gains the most, {money(best.net)} a month</> : <><b>Change nothing.</b> No option is worth its cost</>}</p>
      <Key items={[['free', 'What the saved time is worth'], ['short', 'What it costs']]} />
      <ul className="twin">
        {rows.map((r) => (
          <li key={r.id} className={r === best && r.net > 0 ? 'best' : ''}>
            <span>{r.id}<small>{r.net < 0 ? 'loses' : 'gains'} {money(Math.abs(r.net))}</small></span>
            <div>
              <p><i className="swatch free" style={{ width: `${(r.value / most) * 75}%` }} />{money(r.value)}</p>
              <p><i className="swatch short" style={{ width: `${(r.cost / most) * 75}%` }} />{money(r.cost)}</p>
            </div>
          </li>
        ))}
      </ul>
      <figcaption>The example lab, a month, at today's demand. The bars are drawn to the longest one.</figcaption>
    </figure>
  )
}

const { price, resale, running } = numbers.month
const OneGpu = () => (
  <figure>
    <Bars most={price} rows={[{ name: 'Price, $33,000 over three years', part: price, text: money(price), look: 'grow' }, { name: 'Running it, $2,600 a year', part: running, text: `+ ${money(running)}`, look: 'grow' },
      { name: 'Sold for 20% at the end', part: resale, text: `− ${money(resale)}` }]} />
    <p className="verdict">One GPU costs <b>{money(price + running - resale)}</b> a month</p>
  </figure>
)

/** How far each option is from the best one at each demand. Guessed speedups are left out, as in the app. */
const gaps = (k: number) => VIEW.scenarios.map((s) => {
  const can = s.options.filter((o) => o.carries && !o.guess), best = Math.min(...can.map((o) => o.by_v[k].total_cost))
  return { name: s.name, gap: (o: Row) => (can.some((x) => x.id === o.id) ? o.by_v[k].total_cost - best : null) }
})
function Regret() {
  const k = VIEW.v_grid.indexOf(VIEW.v), columns = gaps(k), names = VIEW.scenarios[0].options.filter((o) => !o.guess).map((o) => o.id), safe = VIEW.safest[k].id
  return (
    <figure>
      <ScrollableTable className="data gaps">
        <TableHeader><TableRow><TableHead scope="col">Option</TableHead>{columns.map((c) => <TableHead key={c.name} align="right" scope="col">{c.name === 'same' ? 'Today' : c.name}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{names.map((id) => (
          <TableRow key={id} className={id === safe ? 'best' : ''}>
            <RowHead>{id}</RowHead>
            {columns.map((c, i) => {
              const gap = c.gap(VIEW.scenarios[i].options.find((o) => o.id === id)!)
              return <TableCell key={c.name} className={gap === null ? 'full' : gap < 0.5 ? 'top' : ''}>{gap === null ? 'too busy' : gap < 0.5 ? 'best' : money(gap)}</TableCell>
            })}
          </TableRow>))}
        </TableBody>
      </ScrollableTable>
      <figcaption>The example lab. Each number is how much worse than the best choice that month would be. <b>{safe}</b> has the smallest worst gap, so it is the safest.</figcaption>
    </figure>
  )
}

/* Which model */
function Mix() {
  const [by, setBy] = useState<'task' | 'mj'>('task')
  const rows = models.result.models.map((m) => ({ name: m.name, part: m.per[by] })).sort((a, b) => b.part - a.part)
  return (
    <figure>
      <Pick label="You run out of" options={[['task', 'Tasks'], ['mj', 'Energy']]} value={by} onChange={setBy} />
      <p className="verdict" aria-live="polite"><b>{rows[0].name}</b> is worth the most per {by === 'task' ? 'task' : 'MJ of energy'}</p>
      <Bars most={rows[0].part} rows={rows.map((r, i) => ({ ...r, text: `$${r.part.toFixed(0)}`, look: i ? 'grow' : 'fix' }))} />
      <figcaption>Values from the Joules-to-GDP paper, after running cost. What you run out of first decides which model is best, and with two limits the answer is often a mix.</figcaption>
    </figure>
  )
}

/* Can you trust it */
const OFF = [['free', 'Within 1.5x'], ['near', 'Up to 2x'], ['short', 'Up to 5x'], ['worse', 'Over 5x']] as [string, string][]
function Checked() {
  const [show, setShow] = useState<'methods' | 'windows'>('methods')
  return (
    <figure>
      <Pick label="Show" options={[['methods', 'How often it is close'], ['windows', 'Every window']]} value={show} onChange={setShow} />
      {show === 'methods' ? (
        <>
          <Key items={OFF} />
          {numbers.helios.off.map((m) => {
            const all = m.windows.reduce((a, b) => a + b, 0)
            return (
              <div className="off" key={m.name}>
                <p><span>{m.name}</span><b>{percent((m.windows[0] + m.windows[1]) / all)} within 2x</b></p>
                <div className="split-bar" role="img" aria-label={m.windows.map((n, i) => `${OFF[i][1]}: ${n} windows`).join(', ')}>{m.windows.map((n, i) => <i key={i} className={`swatch ${OFF[i][0]}`} style={{ flex: n }} title={`${OFF[i][1]}: ${n} of ${all} windows`} />)}</div>
              </div>
            )
          })}
          <figcaption>251 four-week windows from 73 real pools.</figcaption>
        </>
      ) : (
        <>
          <Key items={[['free', 'Within 2x'], ['short', 'Further off']]} />
          <HeliosDots windows={numbers.helios.windows} />
          <figcaption>Backfill with estimated run times. On the line, the simulated wait is exactly the real one. The band is 2x. Point at a dot to read it. Both scales grow by ten each step.</figcaption>
        </>
      )}
    </figure>
  )
}
const Limits = () => {
  const [off, setOff] = useState(1.3)
  const [look, words] = off <= 1.5 ? ['free', 'Full support, with at least four windows.'] : off <= 2 ? ['near', 'Shown, with a caution.'] : ['worse', 'Dollar results are hidden.']
  return (
    <figure className="free-now">
      <label htmlFor="miss">If the replay is typically off by <b>{off.toFixed(1)}x</b></label>
      <input id="miss" type="range" min={1} max={3} step={0.1} value={off} onChange={(e) => setOff(Number(e.target.value))} />
      <p className="verdict" aria-live="polite"><i className={`swatch ${look}`} />{words}</p>
    </figure>
  )
}

const Queue = () => (
  <>
    <Step title="Start with what you have" short="A job log gives the best answer. Without one, a few numbers are enough to start." picture={<Path />}>
      <p>
        The queue engine is about 320 lines of Python with no dependencies. Your browser runs it through Pyodide, so a job log is read
        and simulated on your own machine.
      </p>
    </Step>
    <Step title="Most jobs are short" short="A few long jobs use about half of the GPU time. That is why one big job can hold up many small ones." picture={<Lengths />}>
      <p>
        Without a log, arrivals follow a Poisson process and run times are lognormal. The median is the job length you enter. The
        default spread, sigma 1.8, means most jobs are short and a few run for days, up to a cap of 168 hours. The arrival rate is
        then set so the GPU-hours requested match your busy percentage.
      </p>
      <p>
        With a log, each run is filled by drawing whole weeks from it at random, with repeats. Drawing weeks keeps the quiet
        weekends and the Monday rush. Fewer than four full weeks is too little to draw from.
      </p>
    </Step>
    <Step title="The order matters" short="Backfill lets a small job use a gap, as long as it does not delay the oldest one. Try the three cases." picture={<Order />}>
      <p>
        The default is EASY backfill, a common rule on shared clusters. The oldest waiting job gets a reservation at the earliest time
        enough GPUs should be free. A later job may start before it if it should finish by then, or if it only uses GPUs the
        oldest job will leave spare.
      </p>
      <p>
        The scheduler sees estimated run times and never the real ones. Made-up jobs get an estimate between one and three times
        their true length. For a log, the estimate is the Slurm time limit. When there is no limit, it is the longest of the
        user's last five finished jobs.
      </p>
    </Step>
  </>
)

const Waiting = () => (
  <>
    <Step title="Split each wait in two" short="Were too few GPUs free, or were enough free and the job still waited? More GPUs only help with the first." picture={<FreeNow />}>
      <p>
        A log with start times shows how many GPUs were free at every moment. Each job's wait is split into the time when too few were
        free for it and the time when enough were. That uses recorded times only.
      </p>
    </Step>
    <Step title="Try each fix on the same jobs" short="Your jobs are replayed with one thing changed at a time. Then the fixes are ranked." picture={<Fixes />}>
      <p>
        No savings are shown when the plain replay is more than 2x off the real waits. On Helios, with
        estimated run times, 68% of the windows were within 2x, so it would show no savings for about a third of them.
        A good average can hide a bad one: in 22 of 60 Helios windows that passed, one-GPU or multi-GPU jobs alone were off by more
        than 2x. The page says so and shows no savings for that kind. A close replay also does not mean the savings are within 2x.
      </p>
      <p>
        Each fix also gets a cost. More GPUs use the monthly cost of a GPU. Other fixes cost staff time: hours to set up, spread over the
        same years as a GPU, plus hours every month, at an hourly rate. The hours are guesses you can change. A fix helps when it cuts
        waiting by 5% or more. When no savings are shown, no costs are shown either.
      </p>
      <p>
        The cheapest fix that gets most of the benefit comes first. If one with no new hardware gets at least 90% of the best gain, it is
        the main answer and the best one comes second. You can change the 90%.
      </p>
      <p>
        Smallest jobs first orders the line by expected run time x GPUs, and jobs that have waited over 24 hours go ahead. Big jobs often
        pay for it, so their waiting is always shown. What one job cost everyone else comes from replaying the log without it. Those
        numbers do not add up across jobs.
      </p>
      <p><a href="#research">Research</a> has what this showed on real logs.</p>
    </Step>
    <Step title="Does the answer hold up?" short="Some things are guesses. Each one is tried at low and high values. If another fix would win, the page says which guess changes it." picture={<Guesses />}>
      <p>
        Without GPU use in the log, idle time and the share of jobs that would share are guesses. How much sharing slows jobs is always a
        guess, unless you type your own number. Only the guesses listed on the page are tried.
      </p>
      <p>
        When the answer changes, the page also says what to measure first. One guess that changes it on its own comes before any that
        only does so together with another.
      </p>
      <p>
        You can save the forecast before you change anything: the date, settings, guesses, answer and predicted waits. It has no names and
        no jobs, and it stays on your computer.
      </p>
    </Step>
  </>
)

const Spend = () => (
  <>
    <Step title="What if more people come?" short="Pick a demand level. Jobs are copied or dropped to match, and every option is simulated again." picture={<Demand />}>
      <p>Every job is given a random number u between 0 and 1. At a demand multiplier m, copy k of that job is kept when</p>
      <p className="formula">k + u &lt; m</p>
      <p>
        At +25%, m is 1.25. All of today's jobs stay and about a quarter gain a second copy. Copies from a log are moved by up to
        12 hours either way. For made-up jobs the extra ones are drawn fresh, because exact copies of long jobs would bunch up and
        inflate the waits.
      </p>
      <dl className="ways">
        <div><dt>Buying</dt><dd>Adds GPUs to the pool.</dd></div>
        <div><dt>Renting</dt><dd>Sends a job to the cloud once it has waited past your limit. It starts there 10 minutes later by default.</dd></div>
        <div><dt>Faster code</dt><dd>Divides the run time of the jobs it reaches.</dd></div>
      </dl>
      <p>
        Everything else in the run stays the same. Cloud GPUs are unlimited and as fast as yours unless you say otherwise under Advanced settings. With a limit, a job that
        cannot get cloud GPUs stays in line and takes whichever comes free first.
      </p>
      <p>
        A speedup is total run time
        before divided by total run time after, from jobs you timed. One you only type is a guess. It is priced and listed below the
        answer, and it is never the answer.
      </p>
    </Step>
    <Step title="What is an hour worth?" short="Time saved is turned into dollars with one number you choose. Change it and see the best option change." picture={<Worth />}>
      <p>Turnaround is wait plus run time. For an option x compared with today's pool:</p>
      <p className="formula">net benefit = v × (turnaround today − turnaround x) × jobs − added cost</p>
      <p>All of it is per month, and v is your dollar value for one hour.</p>
    </Step>
    <Step title="What a GPU costs" short="The price is only part of it. It also needs power and care, and you can sell it at the end." picture={<OneGpu />}>
      <p>
        A purchase is costed as price, minus discounted resale,
        plus yearly running costs, spread into equal monthly payments. At the example prices, a $33,000 GPU kept for three years
        costs $1,116.60 a month.
      </p>
    </Step>
    <Step title="Picking a winner" short="The best option gains the most today. The safest one has the smallest gap to the best in its worst case." picture={<Regret />}>
      <p>
        The best option has the highest average net benefit. An option that leaves the GPUs 95% busy or more is
        never recommended. That cutoff is a chosen safety margin, and you can change it. If your current pool is 95% busy or more, options are ranked by total
        cost, because its own wait is no steady baseline.
      </p>
      <ScrollableTable className="data words">
        <TableHeader><TableRow><TableHead scope="col">GPUs busy</TableHead><TableHead align="right" scope="col">What it means</TableHead></TableRow></TableHeader>
        <TableBody>
          <TableRow><TableCell>Below 95%</TableCell><TableCell>Normal</TableCell></TableRow>
          <TableRow><TableCell>95% to under 100%</TableCell><TableCell>Very long waits, little headroom</TableCell></TableRow>
          <TableRow><TableCell>100% or more</TableCell><TableCell>Demand exceeds capacity, the queue keeps growing</TableCell></TableRow>
        </TableBody>
      </ScrollableTable>
      <p>
        The safest option is chosen by regret. For each demand level, regret is the gap to the best option there. The safest one
        has the smallest worst gap. Demand levels are what-ifs. They have no odds attached and are never averaged.
      </p>
    </Step>
  </>
)

const Model = () => (
  <>
    <Step title="Have you tested enough?" short="A test score is only a sample. If the best plan is the same at both ends of every range, you have tested enough." picture={<Ranges />}>
      <p>
        <a href="#pick">Which model should you run</a> works out the best plan at the low, measured and high end of every range. If the
        plan changes, it says how many more prompts to test.
      </p>
    </Step>
    <Step title="Balancing models" short="The model that is best per task may not be the best per unit of energy. Switch the limit to see." picture={<Mix />}>
      <p>
        <a href="#models">Balancing models</a> does not simulate a queue. This is what a task is worth on each model:
      </p>
      <p className="formula">success rate × value − running cost − review − failure rate × cost of a failure</p>
      <p>
        The built-in rows skip that step and use the values the paper reports. The best mix under your limits is always at a corner, where as many limits are met
        exactly as models are used. The solver finds that corner with exact fractions, then searches for the best split in whole
        tasks. If it stops before proving the answer, the page says so.
      </p>
      <p>
        Dollar values are expert hours times a wage on benchmark tasks. They are not income or profit.
      </p>
    </Step>
  </>
)

const Trust = () => (
  <>
    <Step title="Tested on real queues" short="The queue model was replayed on Helios, a public record of real GPU clusters. This is how far its average waits were from the real ones." picture={<Checked />}>
      <ScrollableTable className="data">
        <TableHeader><TableRow><TableHead scope="col">Method</TableHead><TableHead align="right" scope="col">Typical miss</TableHead><TableHead align="right" scope="col">Within 2x</TableHead></TableRow></TableHeader>
        <TableBody>
          <TableRow><RowHead>Backfill, true run times (hindsight)</RowHead><TableCell>1.17x</TableCell><TableCell>82%</TableCell></TableRow>
          <TableRow><RowHead>Backfill, run times estimated from past jobs</RowHead><TableCell>1.29x</TableCell><TableCell>68%</TableCell></TableRow>
          <TableRow><RowHead>First come, first served</RowHead><TableCell>1.97x</TableCell><TableCell>51%</TableCell></TableRow>
          <TableRow><RowHead>Assume nobody waits</RowHead><TableCell>8.73x</TableCell><TableCell>16%</TableCell></TableRow>
        </TableBody>
      </ScrollableTable>
      <p>
        The worst window with estimated run times was off by 328x. That pool was 98% busy. Jobs that asked for a quarter of it or more
        had room about 0.4% of the time, yet 99% of them started within a minute. People may have waited before they submitted, or the
        record may show submission late. This checks past queues. It does not check a forecast or a purchase.
      </p>
      <p>
        936 automated tests run on every update. They cover the queue, the prices, the model solver and the app, and they
        check that your browser gives the same numbers as Python.
      </p>
      <p>
        The engine was also compared with separate code. A slower simulator that shares no code with it must give every job the same start time on
        random workloads. An earlier implementation, kept in the reference folder, must pick the same best option for the example lab at -20%, today's and +25% demand,
        with average waits within about 20%.
      </p>
    </Step>
    <Step title="Tested on your queue" short="A log with start times is checked first. If the replay is too far off, no dollar results are shown. Drag to see the limits." picture={<Limits />}>
      <p>
        If your log has start times, the engine replays it in 28-day windows and compares its average waits with the recorded ones. A
        typical miss of 1.5x or less over four windows gets full support. Up to 2x gets a caution. Past 2x, dollar results are
        hidden. They are also hidden with fewer than two windows, so a log needs at least eight full weeks. Under backfill it
        needs twelve if it has no time limits, because the first four go to building estimates.
      </p>
      <p>
        Both averages cover the same jobs. A job bigger than the pool cannot be replayed, so it is left out of both and counted.
      </p>
    </Step>
    <Step title="What is left out" short="The model is simpler than a real cluster. Keep these in mind." more="How sharing is checked"
      picture={<ul className="left-out">{['Different kinds of GPU in one pool', 'Priorities, fairshare and user limits', 'Which machine a job lands on', 'Jobs that get stopped and restarted', 'A forecast of future demand', 'Proof that a purchase will pay off'].map((x) => <li key={x}>{x}</li>)}</ul>}>
      <p>
        GPU sharing is modeled only in Which fix. Two jobs share when their peak memory adds up to at most 90% of the GPU, if the log has it. If not, memory is not checked and the result may be too optimistic.
      </p>
    </Step>
    <section>
      <h2>Sources</h2>
      <Sources />
      <Apart />
      <p>
        The code, tests and the Helios study are open. <a href={SOURCE} target="_blank" rel="noreferrer">Source on GitHub</a>. Tables, buttons, tabs, fields, menus and other controls come from <a href="https://github.com/thesysdev/openui" target="_blank" rel="noreferrer">OpenUI</a>, <a href="openui-license.txt">MIT license</a>.
      </p>
      <Star />
    </section>
  </>
)

const CHAPTERS = [['queue', 'The queue', Queue], ['waiting', 'Why jobs wait', Waiting], ['money', 'Fix, rent or buy', Spend], ['model', 'Which model', Model], ['trust', 'Can you trust it', Trust]] as const
const chapter = () => CHAPTERS.find(([id]) => location.hash === `#how/${id}`)?.[0] ?? 'queue'

/** The full method. The chapter is in the address, so Back and reload work. */
export function How() {
  const [now, setNow] = useState<string>(chapter)
  useEffect(() => {
    const go = () => { if (location.hash.startsWith('#how')) setNow(chapter()) }
    addEventListener('hashchange', go)
    // The line under the open tab is measured before the real font arrives, and OpenUI measures it again on a scroll.
    void document.fonts.ready.then(() => document.querySelector('.guide [role=tablist]')?.dispatchEvent(new Event('scroll')))
    return () => removeEventListener('hashchange', go)
  }, [])
  return (
    <main className="method guide">
      <h1>How it works</h1>
      <p className="lead">Five short chapters. Try the pictures, and open More detail for the exact rules.</p>
      <Tabs value={now} onValueChange={(id) => { location.hash = `how/${id}` }}>
        <TabsList aria-label="Chapters">{CHAPTERS.map(([id, name], i) => <TabsTrigger key={id} value={id} text={`${i + 1}. ${name}`} />)}</TabsList>
        {CHAPTERS.map(([id, , Body], i) => {
          const next = CHAPTERS[i + 1]
          return (
            <TabsContent key={id} value={id}>
              <Body />
              <p className="onward">{next
                ? <Button look="main" size="large" onClick={() => { location.hash = `how/${next[0]}`; scrollTo(0, 0) }}>Next: {next[1]}</Button>
                : <a href="#">All pools</a>}</p>
            </TabsContent>
          )
        })}
      </Tabs>
    </main>
  )
}
