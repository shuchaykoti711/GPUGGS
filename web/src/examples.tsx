import { useState } from 'react'
import list from '../examples.json'
import type { Pools } from './pools'
import { EXAMPLE } from './useEngine'

const FILES = import.meta.glob<string>('./generated/examples/*.json', { eager: true, query: '?url', import: 'default' })
export const exampleUrl = (id: string) => new URL(FILES[`./generated/examples/${id}.json`], document.baseURI).href

const ALL = [
  { id: 'example', name: EXAMPLE.name, gpus: EXAMPLE.pool.gpus, story: 'Six people share 8 GPUs that are busy 70% of the time. A few jobs run for days, and those cause most of the waiting.', watch: 'A single long job can hold up the line for hours.' },
  ...list.map((x) => ({ id: x.id, name: x.scenario.name, gpus: x.scenario.pool?.gpus ?? EXAMPLE.pool.gpus, story: x.story, watch: x.watch })),
]
export const storyOf = (id: string) => ALL.find((x) => x.id === id) ?? null

export function ExampleList({ store }: { store: Pools }) {
  const [opening, setOpening] = useState<string | null>(null)
  const [problem, setProblem] = useState('')
  const open = async (id: string) => {
    setOpening(id)
    try { await store.addExample(id); location.hash = `#pool/${id}/watch` } catch (e) { setProblem((e as Error).message); setOpening(null) }
  }
  return <>
    <ul className="examples">
      {ALL.map((x) => (
        <li key={x.id}>
          <span><b>{x.name}</b><small>{x.gpus} GPUs</small></span>
          <p>{x.story}</p>
          <button disabled={opening !== null} aria-label={`Watch ${x.name}`} onClick={() => void open(x.id)}>{opening === x.id ? 'Opening' : 'Watch'}</button>
        </li>
      ))}
    </ul>
    {problem && <p className="problem" role="alert">{problem}</p>}
  </>
}

export const ExamplesPage = ({ store }: { store: Pools }) => (
  <main className="examples-page">
    <h1>Examples</h1>
    <p>
      A GPU is the chip that trains AI models and renders film. Teams often share a few, so jobs wait in line. Each example is a
      made-up team. Press Watch to see a week of its line, next to the same week after the best fix.
    </p>
    <ExampleList store={store} />
    <p><a href="#new">Add your own GPUs</a> when you are ready. You can also change any number inside an example.</p>
  </main>
)
