import { EXAMPLES } from './choice'
import { assignColors, colorOf, gridIndex, leadOf, money, percent } from './format'
import example from './generated/example.json'
import numbers from './generated/how.json'
import { COUNT } from './examples'
import { PICKS } from './pick'
import { entries, FILES } from './research'
import type { ReactNode } from 'react'
import type { View } from './types'

const LAB = example.view as unknown as View
/** Fixing, renting and buying in the example lab, with an hour worth $1. */
export const WAYS = LAB.ways![gridIndex(LAB, 1)]
/** Percent of the waiting in the Blocked line example when too few GPUs were free. A test checks it against that example. */
export const SHORT = 37
const colors = assignColors({}, LAB.options)

const Lines = ({ rows }: { rows: { name: string; part: number; text: string; grow?: boolean }[] }) => (
  <span className="lines">{rows.map((r) => <span key={r.name}><span>{r.name}</span><i className={r.grow ? 'swatch grow' : 'swatch fix'} style={{ width: `${r.part * 100}%` }} /><b>{r.text}</b></span>)}</span>
)
const ways = WAYS.filter((x) => x.gain !== null), most = Math.max(...ways.map((x) => x.gain!))
const fixes = ['Use backfill', '2 more GPUs'].map((name) => numbers.fixes.find((x) => x.name === name)!)
const split = EXAMPLES.find((x) => x.id === 'energy')!.result.models.map((m, j) => ({ name: m.label, n: m.whole, j })).filter((x) => x.n)

/** A week of a line in short: lit blocks are working. A drawing, so it has no numbers. */
const Week = () => <span className="week" aria-hidden="true">{[7, 8, 5, 8, 8, 6, 3].map((n, day) => <span key={day}>{Array.from({ length: 8 }, (_, g) => <i key={g} className={g < n ? 'lit' : ''} />)}</span>)}</span>

const QUEUE: [title: string, words: string, to: string, picture: ReactNode][] = [
  ['See why jobs waited', 'Were too few GPUs free, or did something else hold them up?', '#pool/example-line/why',
    <span><span className="split-bar" aria-hidden="true"><i className="swatch short" style={{ flex: SHORT }} /><i className="swatch free" style={{ flex: 100 - SHORT }} /></span>
      <small className="ends"><span>{SHORT}% too few free</span><span>{100 - SHORT}% something else</span></small></span>],
  ['Find the fix that helps most', 'Your own jobs are replayed with one thing changed at a time.', '#pool/example-line/fix',
    <Lines rows={fixes.map((f) => ({ name: f.name, part: f.gain[0], text: `${percent(f.gain[0])} less waiting`, grow: f.new }))} />],
  ['Compare renting with buying', 'What each gains a month, after its cost.', '#pool/example/compare',
    <Lines rows={ways.map((x) => ({ name: x.option!, part: x.gain! / most, text: money(x.gain!) }))} />],
  ['Plan for more people', 'The best choice at each demand level and value of an hour.', '#pool/example/overview',
    <span className="tiny-map" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${LAB.scenarios.length}, 1fr)` }}>
      {LAB.v_grid.flatMap((v, k) => LAB.scenarios.map((s) => <i key={`${v} ${s.name}`} style={{ background: colorOf(colors, leadOf(s.cells[k]) ?? '') }} />))}</span>],
  ['Watch a week of the line', 'The pool today beside the best fix, hour by hour.', '#pool/example-jam/watch', <Week />],
]
const MODELS: typeof QUEUE = [
  ['Pick a model', 'See if you have tested enough to choose one.', `#pick/${PICKS[0].id}`,
    <span className="tracks" aria-hidden="true">{PICKS[0].result.models.map((m, j) => (
      <span className="track" key={m.name}><i style={{ left: `${m.low * 100}%`, width: `${(m.high - m.low) * 100}%`, background: `var(--series-${j + 1})` }} /><b style={{ left: `${m.rate * 100}%` }} /></span>))}</span>],
  ['Split work between two models', 'For when tasks, energy or money run out.', '#models/energy',
    <span className="split-bar" aria-hidden="true">{split.map((x) => <i key={x.name} className="swatch" style={{ flex: x.n, background: `var(--series-${x.j + 1})` }} />)}</span>],
]

const Slots = ({ title, rows }: { title: string; rows: typeof QUEUE }) => <>
  <h3>{title}</h3>
  <ul>{rows.map(([name, words, to, picture]) => <li key={name}><a href={to}><span className="what"><b>{name}</b><small>{words}</small></span>{picture}</a></li>)}</ul>
</>

/** Everything the app can do, as slots in a rack. Each slot opens an example of it. */
export const Features = () => (
  <section className="features" aria-labelledby="features-title">
    <h2 id="features-title">What you can do here</h2>
    <div className="slots"><Slots title="Shared GPUs" rows={QUEUE} /><Slots title="AI models" rows={MODELS} /></div>
    <p className="note">Each one opens an example. There are <a href="#examples">{COUNT} examples</a>, <a href="#research">{entries(FILES).length} studies of real clusters</a> and a guide to <a href="#how">how it works</a>.</p>
  </section>
)
