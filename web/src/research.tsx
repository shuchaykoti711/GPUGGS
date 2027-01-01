import { Bars, Fold } from './ui'
/** One finished study, read from studies/NAME/research.json. */
export interface Entry { title: string; date: string; question: string; answer: string; method: string; limits: string[]; code: string; /** Numbers from the answer, drawn as bars. */ bars?: { name: string; part: number; text: string }[] }

/** Finished studies, newest first. A file with a missing part is refused, and a test looks for one. */
export function entries(files: Record<string, unknown>): Entry[] {
  const all = Object.entries(files).map(([path, data]) => {
    const x = data as Entry
    for (const key of ['title', 'date', 'question', 'answer', 'method', 'code'] as const) if (typeof x?.[key] !== 'string' || !x[key].trim()) throw new Error(`${path} has no ${key}.`)
    if (!Array.isArray(x.limits) || !x.limits.length) throw new Error(`${path} has no limits.`)
    return x
  })
  return all.sort((a, b) => b.date.localeCompare(a.date))
}
export const FILES = import.meta.glob('../../studies/*/research.json', { eager: true, import: 'default' })

const day = (x: string) => new Date(x).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })

/** A count out of a few is drawn one by one. Anything else is a bar. */
function Drawn({ bars }: { bars: NonNullable<Entry['bars']> }) {
  const counts = bars.map((b) => /^(\d+) of (\d+)$/.exec(b.text))
  if (!counts.every(Boolean)) return <Bars rows={bars} most={Math.max(1, ...bars.map((b) => b.part))} />
  return (
    <ul className="bars">{bars.map((b, i) => (
      <li key={b.name}><span>{b.name}</span><b>{b.text}</b><span className="marks" aria-hidden="true">{Array.from({ length: +counts[i]![2] }, (_, j) => <i key={j} className={j < +counts[i]![1] ? 'lit' : ''} />)}</span></li>
    ))}</ul>
  )
}

/** Read from top to bottom like an article, with the questions as its index. Without a study, the address opens the home page. */
export const Research = ({ list }: { list: Entry[] }) => (
  <main className="research">
    <nav aria-label="Studies">
      <h2>Questions</h2>
      <ol>{list.map((x, i) => <li key={x.title}><button className="link" onClick={() => document.getElementById(`study-${i}`)?.scrollIntoView()}>{x.title}</button></li>)}</ol>
    </nav>
    <div>
      <h1>Research</h1>
      <p className="lead">What public records of GPU clusters say about waiting.</p>
      {list.map((x, i) => {
        const cut = x.answer.indexOf('. ') + 1
        return (
          <article key={x.title} id={`study-${i}`}>
            <h2>{x.title}</h2>
            <p>{x.question}</p>
            <p className="finding">{x.answer.slice(0, cut)}</p>
            <p>{x.answer.slice(cut)}</p>
            {x.bars && <Drawn bars={x.bars} />}
            <p className="note"><time dateTime={x.date}>{day(x.date)}</time>{x.method.startsWith('Exploratory') && ', exploratory'}. <a href={x.code} target="_blank" rel="noreferrer">Code and data</a></p>
            <Fold title="Method and limits"><p>{x.method}</p><ul className="plain-list">{x.limits.map((y) => <li key={y}>{y}</li>)}</ul></Fold>
          </article>
        )
      })}
    </div>
  </main>
)
