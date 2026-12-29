import { useState } from 'react'
import list from '../examples.json'
import { CASES } from './pick'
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
const others = list.map((x) => ({ id: x.id, name: x.scenario.name, gpus: x.scenario.pool?.gpus ?? EXAMPLE.pool.gpus, story: x.story, watch: x.watch, log: 'log' in x, ...('question' in x && { question: x.question as string, tab: x.tab as string }), ...('next' in x && { next: x.next as string }) }))
export interface Story { id: string; name: string; gpus: number; story: string; watch: string; log: boolean; question?: string; tab?: string; next?: string }
/** The order of the questions on the examples page. */
const ASKED = ['example-line', 'example-idle', 'example-lab']
const ALL: Story[] = [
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

/** Real questions first. Each opens on its answer. */
function Questions({ store }: { store: Pools }) {
  const [opening, setOpening] = useState<string | null>(null)
  const [problem, setProblem] = useState('')
  const open = async (x: Story) => {
    setOpening(x.id)
    try { await store.addExample(x.id); location.hash = `#pool/${x.id}/${x.tab}` } catch (e) { setProblem((e as Error).message); setOpening(null) }
  }
  return <>
    <ul className="examples">
      {ASKED.map((id) => ALL.find((x) => x.id === id)!).map((x) => (
        <li key={x.id}>
          <span><b>{x.question}</b><small>{x.name}, {x.gpus} GPUs{x.log && ', from a job log'}</small></span>
          <p>{x.story} <small>Made-up numbers.</small></p>
          <button disabled={opening !== null} aria-label={`See the answer: ${x.question}`} onClick={() => void open(x)}>{opening === x.id ? 'Opening' : 'See the answer'}</button>
        </li>
      ))}
      {CASES.map((x) => (
        <li key={x.id}>
          <span><b>{x.question}</b><small>Which model should you run?</small></span>
          <p>{x.story} <small>Made-up numbers.</small></p>
          <a className="button" href={`#pick/${x.id}`} aria-label={`See the answer: ${x.question}`}>See the answer</a>
        </li>
      ))}
    </ul>
    {problem && <p className="problem" role="alert">{problem}</p>}
  </>
}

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
      {ALL.filter((x) => (only ? x.id === only : !x.question)).map((x) => (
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
      A GPU is the chip that trains AI models and renders film. Teams often share a few, so jobs wait in line. These are real
      questions with made-up numbers. Each opens on its answer.
    </p>
    <Questions store={store} />
    <h2>More examples</h2>
    <p>
      Each is a made-up team. Press Watch to see a week of its line, next to the same week after the best fix. The last two
      compare AI models instead, using published results.
    </p>
    <ExampleList store={store} />
    <p><a href="#new">Add your own GPUs</a> when you are ready. You can also change any number inside an example.</p>
  </main>
)
