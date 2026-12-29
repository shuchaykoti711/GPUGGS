import { SOURCE } from './first'
import { percent } from './format'
import { PICKS } from './pick'
import { buttonClass, RowHead, ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui'
type Bar = { name: string; from: number; to: number; gpu: number; gpus: number }
const A = { name: 'A', from: 0, to: 10, gpu: 0, gpus: 3 }, B = { name: 'B', from: 10, to: 15, gpu: 0, gpus: 4 }
const PLANS: [string, Bar[]][] = [
  ['First come, first served', [A, B, { name: 'C', from: 15, to: 21, gpu: 3, gpus: 1 }]],
  ['Backfill', [A, B, { name: 'C', from: 2, to: 8, gpu: 3, gpus: 1 }]],
]
const HOUR = 18, ROW = 17

/** The worked example from docs/engine.md: three jobs on four GPUs under two schedulers. */
function Schedules() {
  return (
    <figure className="schedules">
      {PLANS.map(([title, bars]) => (
        <div key={title}>
          <p>{title}</p>
          <svg viewBox={`-6 0 ${22 * HOUR + 6} ${4 * ROW + 20}`} role="img"
            aria-label={`${title}: ${bars.map((b) => `job ${b.name} runs from hour ${b.from} to ${b.to} on ${b.gpus} GPU${b.gpus > 1 ? 's' : ''}`).join(', ')}`}>
            {[0, 1, 2, 3].map((g) => <rect key={g} y={g * ROW} width={21 * HOUR} height={ROW - 2} fill="var(--bay)" />)}
            {bars.map((b) => (
              <g key={b.name}>
                <rect x={b.from * HOUR + 1} y={b.gpu * ROW} width={(b.to - b.from) * HOUR - 2} height={b.gpus * ROW - 2} fill={b.name === 'C' ? 'var(--accent)' : 'var(--axis)'} />
                <text x={b.from * HOUR + 8} y={b.gpu * ROW + 12.5} fill={b.name === 'C' ? 'var(--accent-ink)' : 'var(--ink)'}>{b.name}</text>
              </g>
            ))}
            {[0, 5, 10, 15, 20].map((h) => <text key={h} className="tick" x={h * HOUR} y={4 * ROW + 15} textAnchor="middle">{h}</text>)}
          </svg>
        </div>
      ))}
      <figcaption>
        Four GPUs, hours along the bottom. A holds three GPUs until hour 10 and B needs all four. In strict order C waits until
        hour 15 while one GPU sits idle. Backfill starts C at hour 2, since it ends at 8 and B can still start at 10.
      </figcaption>
    </figure>
  )
}

const Out = ({ to, children }: { to: string; children: string }) => <a href={to} target="_blank" rel="noreferrer">{children}</a>
/** Checked against each paper and repository on 28 December 2026. */
export const Sources = () => (
  <ol className="sources">
    <li>
      <b>Joules-to-GDP.</b> Zeinali, Saad-Falcon, Narayan, Abbasi, Hartley, Hennessy, Ré and Mirhoseini, 2026. Balancing models opens on
      its Table 23 and uses its net value per task. <Out to="https://arxiv.org/abs/2610.30858v2">arXiv 2610.30858</Out>
    </li>
    <li>
      <b>Intelligence per Watt.</b> Saad-Falcon, Narayan and others, 2025, with code from Hazy Research at Stanford. Its result
      files can be loaded as your own measurements. <Out to="https://arxiv.org/abs/2511.07885">arXiv 2511.07885</Out>,{' '}
      <Out to="https://github.com/HazyResearch/intelligence-per-watt">code</Out>
    </li>
    <li>
      <b>Helios traces.</b> Hu, Sun, Yan, Wen and Zhang, SC 2021. Real job records from SenseTime's GPU clusters, used to check the queue
      model. <Out to="https://doi.org/10.1145/3458817.3476223">Paper</Out>, <Out to="https://github.com/S-Lab-System-Group/HeliosData">data, CC BY 4.0</Out>
    </li>
    <li>
      <b>Plenty of Room in the Middle.</b> Sheinberg, Gupta, Plazonic, Halverson and Li, 2026. It measured idle and lightly used
      GPUs on one Princeton cluster. Which fix replays its suggestions on your log. <Out to="https://arxiv.org/abs/2610.36329">arXiv 2610.36329</Out>
    </li>
    <li>
      <b>Smallest area first.</b> Carastan-Santos, de Camargo, Trystram and Zrigui, CCGrid 2019. The rule behind smallest jobs
      first, tested there on other clusters. <Out to="https://hal.science/hal-02237895">HAL</Out>
    </li>
    <li>
      <b>EASY backfill.</b> Lifka, The ANL/IBM SP scheduling system, 1995. The queue rule used here.{' '}
      <Out to="https://doi.org/10.1007/3-540-60153-8_35">Paper</Out>
    </li>
  </ol>
)
const Apart = () => <p className="note">G-PUGGs is a separate project. None of these authors made, reviewed or endorsed it.</p>

/** A plain link. Nothing is loaded from GitHub. */
export const Star = () => <p className="star">If you like this, <Out to={SOURCE}>star it on GitHub</Out>.</p>

/** One job's wait, cut in two. A drawing, so it has no numbers. */
const OneWait = () => (
  <figure className="one-wait">
    <div className="split-bar" role="img" aria-label="A wait has two parts: first too few GPUs were free, then enough were free and the job still waited."><i className="swatch short" /><i className="swatch free" /></div>
    <div className="ends"><span>Submitted</span><span>Started</span></div>
    <figcaption><i className="swatch short" />Too few GPUs were free. More GPUs would help.</figcaption>
    <figcaption><i className="swatch free" />Enough were free, but the job still waited. Look at the order and the rules first.</figcaption>
  </figure>
)

/** The scores of the first worked example, with the range each could really be in. */
const Ranges = () => (
  <figure className="spans">
    {PICKS[0].result.models.map((m, j) => (
      <div key={m.name}>
        <p><span>{m.name}: {m.right} of {m.tested} right</span><span>likely {percent(m.low)} to {percent(m.high)}</span></p>
        <div className="track" aria-hidden="true"><i style={{ left: `${m.low * 100}%`, width: `${(m.high - m.low) * 100}%`, background: `var(--series-${j + 1})` }} /><b style={{ left: `${m.rate * 100}%` }} /></div>
      </div>
    ))}
    <figcaption>Made-up scores. When the ranges overlap this much, the scores alone cannot say which model is better.</figcaption>
  </figure>
)

/** The short version, under the opening sentence. */
export const HowShort = () => (
  <section className="how" aria-labelledby="how-title">
    <h2 id="how-title">How it works</h2>
    <div className="beside">
      <div>
        <h3>Why jobs waited</h3>
        <p>
          From your log, each wait is split in two: the time when too few GPUs were free, and the time when enough were. Then the
          same jobs are replayed with one thing changed at a time, and the fixes are ranked.
        </p>
        <p>If the plain replay is more than 2x off what happened, no savings are shown.</p>
      </div>
      <OneWait />
    </div>
    <div className="order">
      <h3>The same jobs in a different order</h3>
      <Schedules />
    </div>
    <div>
      <h3>Fix, rent or buy</h3>
      <ol className="stages">
        <li><b>Simulate the queue</b> The clock jumps from one job arrival or finish to the next. Each job takes all its GPUs at once and keeps them until it ends.</li>
        <li><b>Repeat it 60 times</b> Each run covers 14 months, and the first two only fill the queue. Every option gets the same 60 job histories.</li>
        <li><b>Add the prices last</b> Change a price or the value of an hour, and the answer updates without a new simulation.</li>
      </ol>
      <p className="sum-line"><span>hours saved × value of an hour</span> <span>− cost a month</span> <span>= what you gain</span></p>
    </div>
    <div className="beside">
      <div>
        <h3>Which model should you run?</h3>
        <p>
          A test score is only a sample. The best plan is worked out at the low, measured and high end of every range. If it never
          changes, you have tested enough.
        </p>
        <Ranges />
      </div>
      <div>
        <h3>Balancing models</h3>
        <p>What one task is worth on each model:</p>
        <dl className="tally">
          <div><dt>Value of the finished work × how often it succeeds</dt><dd>+</dd></div>
          <div><dt>Running it</dt><dd>−</dd></div>
          <div><dt>Reviewing it</dt><dd>−</dd></div>
          <div><dt>Failures</dt><dd>−</dd></div>
        </dl>
        <p>The solver then finds the split of tasks that is worth the most within your tasks, energy, money and machine time.</p>
      </div>
    </div>
    <p><a className={buttonClass('normal', 'large')} href="#how">Read the full method</a></p>
    <div className="cited">
      <h3>Sources</h3>
      <Sources />
      <Apart />
    </div>
  </section>
)

/** The full method. Every number here comes from docs/ or src/gpuggs. */
export const How = () => (
  <main className="method">
    <h1>How it works</h1>
    <p>
      The queue engine is about 320 lines of Python with no dependencies. Your browser runs it through Pyodide, so a job log is read
      and simulated on your own machine.
    </p>

    <section>
    <h2>Jobs</h2>
    <p>
      Without a log, arrivals follow a Poisson process and run times are lognormal. The median is the job length you enter. The
      default spread, sigma 1.8, means most jobs are short and a few run for days, up to a cap of 168 hours. The arrival rate is
      then set so the GPU-hours requested match your busy percentage.
    </p>
    <p>
      With a log, each run is filled by drawing whole weeks from it at random, with repeats. Drawing weeks keeps the quiet
      weekends and the Monday rush. Fewer than four full weeks is too little to draw from.
    </p>
    </section>
    <section>
    <h2>Scheduler</h2>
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
    <Schedules />
    </section>
    <section>
    <h2>Future demand</h2>
    <p>Every job is given a random number u between 0 and 1. At a demand multiplier m, copy k of that job is kept when</p>
    <p className="formula">k + u &lt; m</p>
    <p>
      At +25%, m is 1.25. All of today's jobs stay and about a quarter gain a second copy. Copies from a log are moved by up to
      12 hours either way. For made-up jobs the extra ones are drawn fresh, because exact copies of long jobs would bunch up and
      inflate the waits.
    </p>
    </section>
    <section>
    <h2>Options</h2>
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
    </section>
    <section>
    <h2>Money</h2>
    <p>Turnaround is wait plus run time. For an option x compared with today's pool:</p>
    <p className="formula">net benefit = v × (turnaround today − turnaround x) × jobs − added cost</p>
    <p>
      All of it is per month, and v is your dollar value for one hour. A purchase is costed as price, minus discounted resale,
      plus yearly running costs, spread into equal monthly payments. At the example prices, a $33,000 GPU kept for three years
      costs $1,116.60 a month.
    </p>
    </section>
    <section>
    <h2>Picking a winner</h2>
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
    </section>
    <section>
    <h2>Why jobs waited</h2>
    <p>
      A log with start times shows how many GPUs were free at every moment. Each job's wait is split into the time when too few were
      free for it and the time when enough were. That uses recorded times only. To rank the fixes, your jobs are replayed with one
      thing changed at a time. No savings are shown when the plain replay is more than 2x off the real waits. On Helios, with
      estimated run times, 68% of the windows were within 2x, so it would show no savings for about a third of them.
      A good average can hide a bad one: in 22 of 60 Helios windows that passed, one-GPU or multi-GPU jobs alone were off by more
      than 2x. The page says so and shows no savings for that kind. A close replay also does not mean the savings are within 2x.
    </p>
    <p>
      Each fix also gets a cost. More GPUs use the monthly cost below. Other fixes cost staff time: hours to set up, spread over the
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
    </section>
    <section>
    <h2>Checking it against real queues</h2>
    <p>
      If your log has start times, the engine replays it in 28-day windows and compares its average waits with the recorded ones. A
      typical miss of 1.5x or less over four windows gets full support. Up to 2x gets a caution. Past 2x, dollar results are
      hidden. They are also hidden with fewer than two windows, so a log needs at least eight full weeks. Under backfill it
      needs twelve if it has no time limits, because the first four go to building estimates.
    </p>
    <p>
      Both averages cover the same jobs. A job bigger than the pool cannot be replayed, so it is left out of both and counted.
    </p>
    </section>
    <section>
    <h2>Balancing models</h2>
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
    </section>
    <section>
    <h2 id="checked">How this was checked</h2>
    <p>
      875 automated tests run on every update. They cover the queue, the prices, the model solver and the app, and they
      check that your browser gives the same numbers as Python.
    </p>
    <p>
      The queue model was replayed on Helios, a public record of real GPU clusters: 251 four-week windows from 73 pools. This is
      how far the simulated average wait was from the recorded one.
    </p>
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
      The engine was also compared with separate code. A slower simulator that shares no code with it must give every job the same start time on
      random workloads. An earlier implementation, kept in the reference folder, must pick the same best option for the example lab at -20%, today's and +25% demand,
      with average waits within about 20%.
    </p>
    </section>
    <section>
    <h2>Left out</h2>
    <p>
      The model has one pool of identical GPUs. It ignores priorities, fairshare, user limits, node placement and preemption. GPU
      sharing is modeled only in Which fix. Two jobs share when their peak memory adds up to at most 90% of the GPU, if the log has it. If not, memory is not checked and the result may be too optimistic. It does not forecast demand, and matching past queues does not prove that a purchase will pay off.
    </p>
    </section>
    <section>
    <h2>Sources</h2>
    <Sources />
    <Apart />
    <p>
      The code, tests and the Helios study are open. <a href={SOURCE} target="_blank" rel="noreferrer">Source on GitHub</a>. Tables, buttons, tabs, fields, menus and other controls come from <a href="https://github.com/thesysdev/openui" target="_blank" rel="noreferrer">OpenUI</a>, <a href="openui-license.txt">MIT license</a>.
    </p>
    <Star />
    <p><a href="#">All pools</a></p>
    </section>
  </main>
)
