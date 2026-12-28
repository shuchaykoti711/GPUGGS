import { hours, money } from './format'
import type { Row, View } from './types'

/** An option as an instruction. */
function move({ id, kind }: Row) {
  if (kind === 'keep') return 'Change nothing'
  if (kind === 'reschedule') return 'Turn on backfill'
  return id.replace('Rent after', 'Rent cloud after').replace('Optimize code', 'Speed up code').replace(/^Buy (\d+) GPU/, 'Buy $1 more GPU')
}

/** The best option at today's demand, with the three numbers that matter. */
export function Verdict({ view, k }: { view: View; k: number }) {
  const today = view.scenarios.find((s) => s.multiplier === 1)
  if (!today) return null
  const keep = today.options[0]
  const best = today.options.find((o) => o.id === today.cells[k].best)
  if (!best) return <h1>Nothing here handles today's load</h1>
  return (
    <>
      <h1>{move(best)}</h1>
      {best.kind !== 'keep' && (
        <dl className="numbers">
          {!today.overloaded && <div><dt>Net gain a month</dt><dd>{money(best.by_v[k].net!)}</dd></div>}
          <div><dt>Added cost a month</dt><dd>{money(best.cash!)}</dd></div>
          <div><dt>Average wait</dt><dd>{!today.overloaded && <><span>{hours(keep.wait_h!)}</span> to </>}{hours(best.wait_h!)}</dd></div>
        </dl>
      )}
    </>
  )
}
