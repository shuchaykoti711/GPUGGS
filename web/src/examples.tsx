import { useState, type ReactNode } from 'react'
import list from '../examples.json'
import { CASES } from './pick'
import type { Pools } from './pools'
import { EXAMPLE } from './useEngine'
import { Button } from './ui'

const FILES = import.meta.glob<string>('./generated/examples/*.json', { eager: true, query: '?url', import: 'default' })
const LOGS = import.meta.glob<string>('./generated/examples/*.csv', { eager: true, query: '?url', import: 'default' })
export const logUrl = (id: string) => new URL(LOGS[`./generated/examples/${id}.csv`], document.baseURI).href
export const exampleUrl = (id: string) => new URL(FILES[`./generated/examples/${id}.json`], document.baseURI).href

/** The first example everywhere: in the list, on the opening page and in the sidebar of a new visitor. */
export const FIRST = 'example-jam'
/** The finished report behind the main button on the opening page. */
export const LEAD = 'example-line'
const others = list.map((x) => ({ id: x.id, name: x.scenario.name, gpus: x.scenario.pool?.gpus ?? EXAMPLE.pool.gpus, story: x.story, watch: x.watch, log: 'log' in x, ...('question' in x && { question: x.question as string, tab: x.tab as string }) }))
export interface Story { id: string; name: string; gpus: number; story: string; watch: string; log: boolean; question?: string; tab?: string }
const ALL: Story[] = [
  ...others.filter((x) => x.id === FIRST),
  { id: 'example', name: EXAMPLE.name, gpus: EXAMPLE.pool.gpus, story: 'Six people share 8 GPUs that are busy 70% of the time. A few jobs run for days, and those cause most of the waiting.', watch: 'A single long job can hold up the line for hours.', log: false },
  ...others.filter((x) => x.id !== FIRST),
]
export const storyOf = (id: string) => ALL.find((x) => x.id === id) ?? null

/** Published models under one tight limit. Their results ship with the app. */
export const MODEL_STORIES = [
  { id: 'energy', name: 'Power runs short', story: '1,000 tasks a day, and 55.6 kWh (200 MJ) of energy to do them with. The biggest model cannot do them all.' },
  { id: 'spending', name: 'Money runs short', story: '1,000 tasks a day on $500. No model on the list is cheap enough to finish them.' },
]

/** One block for each GPU, so the sizes can be compared at a glance. */
const Blocks = ({ gpus }: { gpus: number }) => <div className="blocks" role="img" aria-label={`${gpus} GPUs`}>{Array.from({ length: gpus }, (_, i) => <i key={i} />)}</div>

interface Item { id: string; title: string; about: string; story: string; more?: string; picture?: ReactNode; does: string; to: string; pool?: boolean }
const pool = (id: string): Item => {
  const x = storyOf(id)!
  return {
    id, title: x.question ?? x.name, about: `${x.gpus} GPUs${x.log ? ', from a job log' : ''}. Made-up team.`, story: x.story, more: x.watch, picture: <Blocks gpus={x.gpus} />, pool: true,
    does: x.question ? 'See the answer' : x.log ? 'Open' : 'Watch', to: `#pool/${id}/${x.tab ?? (x.log ? 'why' : 'watch')}`,
  }
}
const GROUPS: [string, Item[]][] = [
  ['Jobs are stuck', ['example-line', 'example-idle', 'example-jam', 'example-full'].map(pool)],
  ['Buy or rent', ['example-lab', 'example', 'example-quiet', 'example-class', 'example-startup', 'example-studio'].map(pool)],
  ['Which AI model', [
    ...CASES.map((x): Item => ({
      id: x.id, title: x.question, about: 'Made-up scores.', story: x.story, does: 'See the answer', to: `#pick/${x.id}`,
      picture: <div className="spans">{x.result.models.map((m, j) => (
        <div key={m.name}><p><span>{m.name}</span><span>{m.right} of {m.tested} right</span></p>
          <div className="track" aria-hidden="true"><i style={{ left: `${m.low * 100}%`, width: `${(m.high - m.low) * 100}%`, background: `var(--series-${j + 1})` }} /><b style={{ left: `${m.rate * 100}%` }} /></div></div>))}</div>,
    })),
    ...MODEL_STORIES.map((x): Item => ({ id: x.id, title: x.name, about: 'Published results.', story: x.story, does: 'Open', to: `#models/${x.id}` })),
  ]],
]

export const COUNT = GROUPS.reduce((n, [, items]) => n + items.length, 0)

/** A list on the left and the chosen example beside it. On a phone the example opens under its name. */
export function ExamplesPage({ store }: { store: Pools }) {
  const [now, setNow] = useState(LEAD)
  const [opening, setOpening] = useState(false)
  const [problem, setProblem] = useState('')
  const open = async (x: Item) => {
    setOpening(true)
    try { if (x.pool) await store.addExample(x.id); location.hash = x.to } catch (e) { setProblem((e as Error).message); setOpening(false) }
  }
  return (
    <main className="examples-page">
      <h1>Examples</h1>
      <p className="lead">Choose one to see what it is about. You can change any number once it is open.</p>
      <div className="browse">
        {GROUPS.map(([group, items]) => (
          <section key={group} aria-label={group}>
            <h2>{group}</h2>
            <ul>{items.map((x) => (
              <li key={x.id}>
                <button aria-expanded={x.id === now} onClick={() => setNow(x.id)}>{x.title}</button>
                {x.id === now && <div className="chosen">
                  <h3>{x.title}</h3>
                  <p className="note">{x.about}</p>
                  {x.picture}
                  <p>{x.story}</p>
                  {x.more && <p>{x.more}</p>}
                  <Button look="main" size="large" disabled={opening} onClick={() => void open(x)}>{opening ? 'Opening' : x.does}</Button>
                  {problem && <p className="problem" role="alert">{problem}</p>}
                </div>}
              </li>
            ))}</ul>
          </section>
        ))}
      </div>
      <p className="note">Ready for your own? <a href="#new">Add your GPUs</a></p>
    </main>
  )
}
