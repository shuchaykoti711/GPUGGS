import { cutoffOf, exact, leadOf, hours, money, move } from './format'
import type { Lead, View } from './types'

/** The gain and the wait, in one line for the picture. */
export function gain(view: View, k: number) {
  const today = view.scenarios.find((s) => s.multiplier === 1), best = today?.options.find((o) => o.id === leadOf(today.cells[k]))
  if (!today || !best || best.kind === 'keep') return ''
  return today.overloaded ? `Holds the average wait at ${hours(best.wait_h!)}. Simulated.`
    : `${money(best.by_v[k].net!)} a month better off, after costs. The average wait goes from ${hours(today.options[0].wait_h!)} to ${hours(best.wait_h!)}. Simulated.`
}

/** What to do at today's demand, with what it gains, costs and does to the wait. */
export function Verdict({ view, k, edit }: { view: View; k: number; edit: () => void }) {
  const today = view.scenarios.find((s) => s.multiplier === 1)
  if (!today) return null
  const keep = today.options[0]
  const best = today.options.find((o) => o.id === leadOf(today.cells[k]))
  const act = view.action?.[k]
  if (!best) return <h1>{act?.do ?? `No option stays below ${exact(cutoffOf(view))} busy`}</h1>
  const note = view.speedup?.[k], assumes = act?.if ?? note?.if
  return (
    <>
      <h1>{act?.do ?? move(best)}</h1>
      {assumes && <p className="assumes">{assumes} <button className="link" onClick={edit}>Edit this assumption</button></p>}
      {best.kind !== 'keep' && (
        <p className="sum">
          {today.overloaded
            ? <>Adds <b>{money(best.cash!)}</b> a month in cost and holds the average wait at <b>{hours(best.wait_h!)}</b>.</>
            : <><b>{money(best.by_v[k].net!)}</b> a month better off, after <b>{money(best.cash!)}</b> in added cost. The average wait goes from <b>{hours(keep.wait_h!)}</b> to <b>{hours(best.wait_h!)}</b>.</>}
        </p>
      )}
      {act?.second && <p className="without">{act.second}</p>}
      {note && <p className="without">{note.without}</p>}
    </>
  )
}

/** The answer of Which fix, when that comes before the dollar comparison. The dollar answer follows it. */
export function FixFirst({ lead, pool, second }: { lead: Lead; pool: string; second: string | null }) {
  return (
    <>
      <h1>{lead.do}</h1>
      <p className="sum">{lead.gain} <a href={`#pool/${pool}/fix`}>See every fix</a></p>
      {second && <p className="without">Of the options compared on this page, the answer is: {second} They do not include stopping idle jobs, sharing GPUs or job order.</p>}
    </>
  )
}
