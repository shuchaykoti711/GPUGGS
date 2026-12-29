import { cutoffOf, exact, hours, money, move } from './format'
import type { View } from './types'

/** The best option at today's demand, with what it gains, costs and does to the wait. */
export function Verdict({ view, k, edit }: { view: View; k: number; edit: () => void }) {
  const today = view.scenarios.find((s) => s.multiplier === 1)
  if (!today) return null
  const keep = today.options[0]
  const best = today.options.find((o) => o.id === today.cells[k].best)
  if (!best) return <h1>No option stays below {exact(cutoffOf(view))} busy</h1>
  const note = view.speedup?.[k]
  return (
    <>
      <h1>{move(best)}</h1>
      {note && <p className="assumes">{note.if} <button className="link" onClick={edit}>Edit this assumption</button></p>}
      {best.kind !== 'keep' && (
        <p className="sum">
          {today.overloaded
            ? <>Adds <b>{money(best.cash!)}</b> a month in cost and holds the average wait at <b>{hours(best.wait_h!)}</b>.</>
            : <><b>{money(best.by_v[k].net!)}</b> a month better off, after <b>{money(best.cash!)}</b> in added cost. The average wait goes from <b>{hours(keep.wait_h!)}</b> to <b>{hours(best.wait_h!)}</b>.</>}
        </p>
      )}
      {note && <p className="without">{note.without}</p>}
    </>
  )
}
