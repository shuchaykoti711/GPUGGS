import { Bars, Step } from './ui'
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

/** Without a study, the address opens the home page. */
export const Research = ({ list }: { list: Entry[] }) => (
  <main className="research">
    <h1>Research</h1>
    <p className="lead">Questions about GPU queues, tested on public job records.</p>
    {list.map((x) => {
      const cut = x.answer.indexOf('. ') + 1
      return (
        <Step key={x.title} title={x.title} short={x.question} more="Method and limits" picture={<>
          <p className="verdict">{x.answer.slice(0, cut)}</p>
          {x.bars && <Bars rows={x.bars} most={Math.max(1, ...x.bars.map((b) => b.part))} />}
          <p className="rest">{x.answer.slice(cut)}</p>
          <p className="note"><time dateTime={x.date}>{day(x.date)}</time>{x.method.startsWith('Exploratory') && ', exploratory'}. <a href={x.code} target="_blank" rel="noreferrer">Code and data</a></p>
        </>}>
          <p>{x.method}</p>
          <ul className="plain-list">{x.limits.map((y) => <li key={y}>{y}</li>)}</ul>
        </Step>
      )
    })}
  </main>
)
