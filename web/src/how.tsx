type Bar = { name: string; from: number; to: number; gpu: number; gpus: number }
const A = { name: 'A', from: 0, to: 10, gpu: 0, gpus: 3 }, B = { name: 'B', from: 10, to: 15, gpu: 0, gpus: 4 }
const PLANS: [string, Bar[]][] = [
  ['First come, first served', [A, B, { name: 'C', from: 15, to: 21, gpu: 3, gpus: 1 }]],
  ['Backfill', [A, B, { name: 'C', from: 2, to: 8, gpu: 3, gpus: 1 }]],
]
export const SOURCE = 'https://github.com/shuchaykoti711/GPUGGS'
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

/** The short version, under the opening sentence. */
export const HowShort = () => (
  <section className="how" aria-labelledby="how-title">
    <div>
      <h2 id="how-title">How it works</h2>
      <p>
        G-PUGGs is a discrete-event simulator. Its clock jumps from one job arrival or finish to the next. At each stop, finished
        jobs give back their GPUs, new jobs join the queue, and the scheduler starts what fits. A job takes all its GPUs at once
        and keeps them until it ends.
      </p>
      <p>
        One run covers 14 months. The first two only fill the queue and are not scored. Each option is run on the same 60 job
        histories, so they are compared like for like.
      </p>
      <p>
        Pricing comes last. Hours saved are multiplied by the dollar value you set, then the monthly cost of the option is
        subtracted.
      </p>
      <p><a href="#how">Read the full method</a></p>
    </div>
    <Schedules />
  </section>
)

/** The full method. Every number here comes from docs/ or src/gpuggs. */
export const How = () => (
  <main className="method">
    <h1>How it works</h1>
    <p>
      The queue engine is about 220 lines of Python with no dependencies. Your browser runs it through Pyodide, so a job log is read
      and simulated on your own machine.
    </p>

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

    <h2>Scheduler</h2>
    <p>
      The default is EASY backfill, a common rule on shared clusters. The oldest waiting job gets a reservation at the earliest time
      enough GPUs should be free. A later job may start before it if it should finish by then, or if it only uses GPUs the
      oldest job will leave spare.
    </p>
    <Schedules />
    <p>
      The scheduler sees estimated run times and never the real ones. Made-up jobs get an estimate between one and three times
      their true length. For a log, the estimate is the Slurm time limit. When there is no limit, it is the longest of the
      user's last five finished jobs.
    </p>

    <h2>Future demand</h2>
    <p>Every job is given a random number u between 0 and 1. At a demand multiplier m, copy k of that job is kept when</p>
    <p className="formula">k + u &lt; m</p>
    <p>
      At +25%, m is 1.25. All of today's jobs stay and about a quarter gain a second copy. Copies from a log are moved by up to
      12 hours either way. For made-up jobs the extra ones are drawn fresh, because exact copies of long jobs would bunch up and
      inflate the waits.
    </p>

    <h2>Options</h2>
    <p>
      Buying adds GPUs to the pool. Renting sends a job to the cloud once it has waited past your limit, and it starts there 10
      minutes later by default. Faster code divides the run time of the jobs it reaches. Everything else in the run stays the same.
    </p>

    <h2>Money</h2>
    <p>Turnaround is wait plus run time. For an option x compared with today's pool:</p>
    <p className="formula">net benefit = v × (turnaround today − turnaround x) × jobs − added cost</p>
    <p>
      All of it is per month, and v is your dollar value for one hour. A purchase is costed as price, minus discounted resale,
      plus yearly running costs, spread into equal monthly payments. At the example prices, a $33,000 GPU kept for three years
      costs $1,116.60 a month.
    </p>

    <h2>Picking a winner</h2>
    <p>
      The best option has the highest average net benefit. An option that leaves the GPUs 95% busy or more is
      never recommended. That cutoff is a chosen safety margin. If your current pool is past it, options are ranked by total
      cost, because its own wait is no steady baseline.
    </p>
    <table className="levels">
      <thead><tr><th scope="col">GPUs busy</th><th scope="col">What it means</th></tr></thead>
      <tbody>
        <tr><td>Below 95%</td><td>Normal</td></tr>
        <tr><td>95% to under 100%</td><td>Very long waits, little headroom</td></tr>
        <tr><td>100% or more</td><td>Demand exceeds capacity, the queue keeps growing</td></tr>
      </tbody>
    </table>
    <p>
      The safest option is chosen by regret. For each demand level, regret is the gap to the best option there. The safest one
      has the smallest worst gap.
    </p>

    <h2>Checking it against real queues</h2>
    <p>
      If your log has start times, the engine replays it in 28-day windows and compares its average waits with the recorded ones. A
      typical miss of 1.5x or less over four windows gets full support. Up to 2x gets a caution. Past 2x, dollar results are
      hidden. They are also hidden with fewer than two windows, so a log needs at least eight full weeks. Under backfill it
      needs twelve if it has no time limits, because the first four go to building estimates.
    </p>
    <p>
      The same replay was run on 251 windows from Helios, a public trace of GPU clusters. With estimates built from each user's
      history, the typical miss was 1.29x, and 68% of windows were within 2x. The worst window was off by 328x.
    </p>

    <h2>Comparing AI models</h2>
    <p>
      The <a href="#models">AI models page</a> does not simulate a queue. Each model has a net value per task: the value of the work
      minus running, review and failure costs. The best mix under your limits is always at a corner, where as many limits are met
      exactly as models are used. The solver checks every corner with exact fractions, then searches for the best split in whole
      tasks.
    </p>

    <h2>Left out</h2>
    <p>
      The model has one pool of identical GPUs. It ignores priorities, node placement, preemption and GPU sharing. Cloud GPUs are
      always available in it and run jobs at the same speed as yours.
    </p>
    <p>
      The code, tests and the Helios study are open. <a href={SOURCE} target="_blank" rel="noreferrer">Source on GitHub</a>
    </p>
    <p><a href="#">All pools</a></p>
  </main>
)
