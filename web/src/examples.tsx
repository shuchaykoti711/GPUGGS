import { useState } from 'react'
import list from '../examples.json'
import { CASES } from './pick'
import type { Pools } from './pools'
import { EXAMPLE } from './useEngine'
import { Button, buttonClass, Pick } from './ui'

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

const TOPICS = [['fix', 'Jobs are stuck'], ['buy', 'Buy or rent'], ['model', 'Which model']] as const
const POOLS = { fix: ['example-line', 'example-idle', 'example-jam', 'example-full'], buy: ['example-lab', 'example', 'example-quiet', 'example-class', 'example-startup', 'example-studio'] }

/** One block for each GPU, so the sizes can be compared at a glance. */
const Blocks = ({ gpus }: { gpus: number }) => <span className="blocks" role="img" aria-label={`${gpus} GPUs`}>{Array.from({ length: gpus }, (_, i) => <i key={i} />)}</span>

/** Examples of pools, in the order of the ids. */
export function ExampleList({ store, ids }: { store: Pools; ids: string[] }) {
  const [opening, setOpening] = useState<string | null>(null)
  const [problem, setProblem] = useState('')
  const open = async (x: Story) => {
    setOpening(x.id)
    try { await store.addExample(x.id); location.hash = `#pool/${x.id}/${x.tab ?? (x.log ? 'why' : 'watch')}` } catch (e) { setProblem((e as Error).message); setOpening(null) }
  }
  return <>
    <ul className="examples">
      {ids.map((id) => ALL.find((x) => x.id === id)!).map((x) => {
        const title = x.question ?? x.name, does = x.question ? 'See the answer' : x.log ? 'Open' : 'Watch'
        return (
          <li key={x.id}>
            <span><b>{title}</b><small>{x.gpus} GPUs{x.log && ', from a job log'}</small><Blocks gpus={x.gpus} /></span>
            <p>{x.story}</p>
            <Button disabled={opening !== null} aria-label={`${does}: ${title}`} onClick={() => void open(x)}>{opening === x.id ? 'Opening' : does}</Button>
          </li>
        )
      })}
    </ul>
    {problem && <p className="problem" role="alert">{problem}</p>}
  </>
}

const ModelList = () => (
  <ul className="examples">
    {CASES.map((x) => (
      <li key={x.id}>
        <span><b>{x.question}</b><small>Made-up scores</small></span>
        <p>{x.story}</p>
        <a className={buttonClass()} href={`#pick/${x.id}`} aria-label={`See the answer: ${x.question}`}>See the answer</a>
      </li>
    ))}
    {MODEL_STORIES.map((x) => (
      <li key={x.id}>
        <span><b>{x.name}</b><small>Published results</small></span>
        <p>{x.story}</p>
        <a className={buttonClass()} href={`#models/${x.id}`} aria-label={`Open: ${x.name}`}>Open</a>
      </li>
    ))}
  </ul>
)

export function ExamplesPage({ store }: { store: Pools }) {
  const [topic, setTopic] = useState<(typeof TOPICS)[number][0]>('fix')
  return (
    <main className="examples-page">
      <h1>Examples</h1>
      <p className="lead">{topic === 'model' ? 'Tasks for AI models, with a limit on time, money or power.' : 'Made-up teams that share GPUs. Open one to see its answer, or watch a week of its line.'}</p>
      <Pick label="Show" options={TOPICS} value={topic} onChange={setTopic} />
      {topic === 'model' ? <ModelList /> : <ExampleList key={topic} store={store} ids={POOLS[topic]} />}
      <p className="note">You can change any number inside an example. <a href="#new">Add your own GPUs</a> when you are ready.</p>
    </main>
  )
}
