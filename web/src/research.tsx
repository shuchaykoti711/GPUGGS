/** One finished study, read from studies/NAME/research.json. */
export interface Entry { title: string; date: string; question: string; answer: string; method: string; limits: string[]; code: string }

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

/** Not linked anywhere until the first study is finished. Without one, the address opens the home page. */
export const Research = ({ list }: { list: Entry[] }) => (
  <main className="method">
    <h1>Research</h1>
    {list.map((x) => (
      <article key={x.title}>
        <h2>{x.title}</h2>
        <p className="note"><time dateTime={x.date}>{x.date}</time></p>
        <p>{x.question}</p>
        <p><b>{x.answer}</b></p>
        <p>{x.method}</p>
        <ul className="plain-list">{x.limits.map((y) => <li key={y}>{y}</li>)}</ul>
        <p><a href={x.code} target="_blank" rel="noreferrer">Code and data</a></p>
      </article>
    ))}
  </main>
)
