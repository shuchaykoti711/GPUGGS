import { useState } from 'react'
import list from '../examples.json'
import type { Pools } from './pools'
import { EXAMPLE } from './useEngine'

const FILES = import.meta.glob<string>('./generated/examples/*.json', { eager: true, query: '?url', import: 'default' })
const LOGS = import.meta.glob<string>('./generated/examples/*.csv', { eager: true, query: '?url', import: 'default' })
export const logUrl = (id: string) => new URL(LOGS[`./generated/examples/${id}.csv`], document.baseURI).href
export const exampleUrl = (id: string) => new URL(FILES[`./generated/examples/${id}.json`], document.baseURI).href

/** The first example everywhere: in the list, on the opening page and in the sidebar of a new visitor. */
export const FIRST = 'example-jam'
/** The finished report behind the main button on the opening page. */
export const LEAD = 'example-line'
const others = list.map((x) => ({ id: x.id, name: x.scenario.name, gpus: x.scenario.pool?.gpus ?? EXAMPLE.pool.gpus, story: x.story, watch: x.watch, log: 'log' in x }))
const ALL = [
  ...others.filter((x) => x.id === FIRST),
  { id: 'example', name: EXAMPLE.name, gpus: EXAMPLE.pool.gpus, story: 'Six people share 8 GPUs that are busy 70% of the time. A few jobs run for days, and those cause most of the waiting.', watch: 'A single long job can hold up the line for hours.', log: false },
  ...others.filter((x) => x.id !== FIRST),
]
export const storyOf = (id: string) => ALL.find((x) => x.id === id) ?? null

/** Published models under one tight limit. Their results ship with the app. */
export const MODEL_STORIES = [
  { id: 'energy', name: 'Power runs short', kind: 'AI models', story: '1,000 tasks a day, and 55.6 kWh (200 MJ) of energy to do them with. The biggest model cannot do them all.' },
  { id: 'spending', name: 'Money runs short', kind: 'AI models', story: '1,000 tasks a day on $500. No model on the list is cheap enough to finish them.' },
]
const ModelRows = () => MODEL_STORIES.map((x) => (
  <li key={x.id}>
    <span><b>{x.name}</b><small>{x.kind}</small></span>
    <p>{x.story}</p>
    <a className="button" href={`#models/${x.id}`} aria-label={`Open ${x.name}`}>Open</a>
  </li>
))

/** Pools to watch, then model comparisons. only limits it to one pool. */
export function ExampleList({ store, only }: { store: Pools; only?: string }) {
  const [opening, setOpening] = useState<string | null>(null)
  const [problem, setProblem] = useState('')
  const open = async (id: string, log: boolean) => {
    setOpening(id)
    try { await store.addExample(id); location.hash = `#pool/${id}/${log ? 'why' : 'watch'}` } catch (e) { setProblem((e as Error).message); setOpening(null) }
  }
  return <>
    <ul className="examples">
      {ALL.filter((x) => !only || x.id === only).map((x) => (
        <li key={x.id}>
          <span><b>{x.name}</b><small>{x.gpus} GPUs{x.log && ', from a job log'}</small></span>
          <p>{x.story}</p>
          <button disabled={opening !== null} aria-label={`${x.log ? 'Open' : 'Watch'} ${x.name}`} onClick={() => void open(x.id, x.log)}>{opening === x.id ? 'Opening' : x.log ? 'Open' : 'Watch'}</button>
        </li>
      ))}
      <ModelRows />
    </ul>
    {problem && <p className="problem" role="alert">{problem}</p>}
  </>
}

export const ExamplesPage = ({ store }: { store: Pools }) => (
  <main className="examples-page">
    <h1>Examples</h1>
    <p>
      A GPU is the chip that trains AI models and renders film. Teams often share a few, so jobs wait in line. Each example is a
      made-up team. Press Watch to see a week of its line, next to the same week after the best fix. Two come with a
      made-up job log and show why its jobs waited. The last two compare AI models instead, using published results.
    </p>
    <ExampleList store={store} />
    <p><a href="#new">Add your own GPUs</a> when you are ready. You can also change any number inside an example.</p>
  </main>
)
