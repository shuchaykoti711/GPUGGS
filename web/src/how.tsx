import { SOURCE } from './first'
import { percent } from './format'
import { PICKS } from './pick'
import { buttonClass } from './ui'
export type Bar = { name: string; from: number; to: number; gpu: number; gpus: number }
const A = { name: 'A', from: 0, to: 10, gpu: 0, gpus: 3 }, B = { name: 'B', from: 10, to: 15, gpu: 0, gpus: 4 }
const PLANS: [string, Bar[]][] = [
  ['First come, first served', [A, B, { name: 'C', from: 15, to: 21, gpu: 3, gpus: 1 }]],
  ['Backfill', [A, B, { name: 'C', from: 2, to: 8, gpu: 3, gpus: 1 }]],
]
const HOUR = 18, ROW = 17

/** Who holds which of four GPUs, hour by hour. */
export const Schedule = ({ title, bars, hours = 21 }: { title: string; bars: Bar[]; hours?: number }) => (
  <svg viewBox={`-6 0 ${(hours + 1) * HOUR + 6} ${4 * ROW + 20}`} role="img"
    aria-label={`${title}: ${bars.map((b) => `job ${b.name} runs from hour ${b.from} to ${b.to} on ${b.gpus} GPU${b.gpus > 1 ? 's' : ''}`).join(', ')}`}>
    {[0, 1, 2, 3].map((g) => <rect key={g} y={g * ROW} width={hours * HOUR} height={ROW - 2} fill="var(--bay)" />)}
    {bars.map((b) => (
      <g key={b.name}>
        <rect x={b.from * HOUR + 1} y={b.gpu * ROW} width={(b.to - b.from) * HOUR - 2} height={b.gpus * ROW - 2} fill={b.name === 'C' ? 'var(--accent)' : 'var(--axis)'} />
        <text x={b.from * HOUR + 8} y={b.gpu * ROW + 12.5} fill={b.name === 'C' ? 'var(--accent-ink)' : 'var(--ink)'}>{b.name}</text>
      </g>
    ))}
    {[0, 5, 10, 15, 20, 25].filter((h) => h <= hours).map((h) => <text key={h} className="tick" x={h * HOUR} y={4 * ROW + 15} textAnchor="middle">{h}</text>)}
  </svg>
)

/** The worked example from docs/engine.md: three jobs on four GPUs under two schedulers. */
const Schedules = () => (
  <figure className="schedules">
    {PLANS.map(([title, bars]) => <div key={title}><p>{title}</p><Schedule title={title} bars={bars} /></div>)}
    <figcaption>
      Four GPUs, hours along the bottom. A holds three GPUs until hour 10 and B needs all four. In strict order C waits until
      hour 15 while one GPU sits idle. Backfill starts C at hour 2, since it ends at 8 and B can still start at 10.
    </figcaption>
  </figure>
)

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
export const Apart = () => <p className="note">G-PUGGs is a separate project. None of these authors made, reviewed or endorsed it.</p>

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
export const Ranges = () => (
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
