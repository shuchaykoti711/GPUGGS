import { hours, money } from './format'
import type { Row, View } from './types'

/** An option as an instruction. */
function move({ id, kind }: Row) {
  if (kind === 'keep') return 'Change nothing'
  if (kind === 'reschedule') return 'Turn on backfill'
  return id.replace('Rent after', 'Rent cloud after').replace('Optimize code', 'Speed up code').replace(/^Buy (\d+) GPU/, 'Buy $1 more GPU')
}

/** The best option at today's demand, with what it gains, costs and does to the wait. */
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
        <p className="sum">
          {today.overloaded
            ? <>Adds <b>{money(best.cash!)}</b> a month in cost and holds the average wait at <b>{hours(best.wait_h!)}</b>.</>
            : <><b>{money(best.by_v[k].net!)}</b> a month better off, after <b>{money(best.cash!)}</b> in added cost. The average wait goes from <b>{hours(keep.wait_h!)}</b> to <b>{hours(best.wait_h!)}</b>.</>}
        </p>
      )}
    </>
  )
}
