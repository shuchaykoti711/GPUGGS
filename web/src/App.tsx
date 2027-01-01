import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ExamplesPage, storyOf } from './examples'
import { movedTo } from './format'
import { Home, NewPool } from './home'
import { Side } from './first'
import { remember, takeOver } from './handover'
import { How } from './guide'
import { ModelsPage } from './models'
import { PickPage } from './pick-page'
import { PoolPage, TABS, type Tab } from './pool'
import { entries, FILES, Research } from './research'
import { usePools, type Pools, type Saved } from './pools'
import { useCosts, useWaiting } from './waiting'
import { ENGINE, useEngine, type Engine } from './useEngine'
import { Notice } from './ui'

const STUDIES = entries(FILES)
interface Place { page: 'home' | 'new' | 'how' | 'examples' | 'models' | 'pick' | 'research' | 'pool'; pool: string | null; tab: Tab | null }
function here(): Place {
  const [page, pool, tab] = location.hash.slice(1).split('/')
  if (page === 'pool' && pool) return { page, pool, tab: TABS.find(([id]) => id === tab)?.[0] ?? null }
  return { page: page === 'new' || page === 'how' || page === 'examples' || page === 'models' || page === 'pick' || (page === 'research' && STUDIES.length > 0) ? page : 'home', pool: null, tab: null }
}

/** The page is in the address, so Back and reload work. */
function usePlace() {
  const [place, setPlace] = useState(here)
  useEffect(() => {
    const go = () => setPlace((old) => {
      const next = here()
      if (next.page !== old.page || next.pool !== old.pool) scrollTo(0, 0)
      return next
    })
    addEventListener('hashchange', go)
    return () => removeEventListener('hashchange', go)
  }, [])
  return place
}

/** Keeps the engine on one pool: opens its saved results and log, then runs whenever its inputs change. */
function useSession(store: Pools, engine: Engine, id: string | null, demand: string) {
  const [opened, setOpened] = useState<string | null>(null)
  const saved = useRef<Saved | null>(null)
  const chosen = useRef<File | null>(null)       // a log picked by hand, kept once it proves readable
  const { open, readLog, send, log, readingLog, status } = engine
  const { ready, open: load, find, change, keepLog } = store
  const scenario = store.pools.find((p) => p.id === id)?.scenario

  useEffect(() => {
    if (!ready) return
    if (!id) return open(null)      // the pool was deleted, so stop its simulation
    let live = true
    setOpened(null)
    chosen.current = null
    void load(id).then((got) => {
      if (!live) return
      saved.current = got.saved
      open(got.saved?.engine === ENGINE ? got.saved.view : null)       // an answer from an earlier version is not shown
      if (got.file && find(id)?.scenario.workload.kind === 'import') readLog(got.file)
      setOpened(id)
    })
    return () => { live = false }
    // The store's functions work on current data, so only the pool matters here.
  }, [id, ready])

  useEffect(() => {
    if (!id || !log) return
    const file = chosen.current
    chosen.current = null
    const now = find(id)?.scenario
    if (log.error !== null || !now || !file) return
    keepLog(id, file)
    // Start using a new log at once, unless a partition must be picked first.
    if (log.partitions.length === 1 || now.workload.kind === 'import') change(id, { ...now, workload: { kind: 'import' } })
  }, [log])

  const marginal = scenario && (scenario.demand.find((d) => d.name === demand)?.multiplier ?? scenario.demand[0].multiplier)
  // A short pause, so typing "12" does not first simulate "1".
  useEffect(() => {
    if (!id || !scenario || opened !== id || status !== 'ready' || readingLog) return
    const timer = setTimeout(() => { send(id, scenario, marginal!, saved.current); saved.current = null }, 200)
    return () => clearTimeout(timer)
  }, [id, opened, scenario, marginal, status, readingLog, send])

  const chooseLog = useCallback((file: File) => { chosen.current = file; readLog(file) }, [readLog])
  /** Go back to the log stored with this pool. */
  const reuseLog = useCallback(() => {
    if (id) void load(id).then(({ file }) => { if (file) chooseLog(file) })
  }, [id, chooseLog])
  const waiting = useWaiting(store, engine, id, opened === id)
  const ranked = waiting.done || (!waiting.old && waiting.view?.ranked === true)
  const costs = useCosts(store.pools.find((p) => p.id === id), waiting.view, engine, !ranked)
  const lead = costs.costs && ranked && opened === id ? JSON.stringify(costs.costs.lead ?? null) : null
  useEffect(() => { if (id && lead) store.setLead(id, JSON.parse(lead)) }, [id, lead])
  return { open: opened === id, chooseLog, reuseLog, waiting, costs }
}

const moved = movedTo(location.hostname, import.meta.env.VITE_SITE_URL as string)

export function App() {
  const place = usePlace()
  const store = usePools()
  const engine = useEngine(store.finish)
  const [demand, setDemand] = useState('same')
  // The last opened pool keeps running while other pages are read.
  const [active, setActive] = useState<string | null>(null)
  if (place.pool && place.pool !== active) { setActive(place.pool); setDemand('same') }
  const session = useSession(store, engine, store.pools.some((p) => p.id === active) ? active : null, demand)
  const pool = store.pools.find((p) => p.id === place.pool)
  // A link to a built-in example works in every browser. Deleting one does not bring it back, because the address stays the same.
  const [missing, setMissing] = useState('')
  useEffect(() => {
    if (!store.ready || !place.pool || !storyOf(place.pool) || store.find(place.pool)) return
    setMissing('opening')
    void store.addExample(place.pool).then(() => setMissing(''), (e: Error) => setMissing(e.message))
  }, [store.ready, place.pool])
  const busy = session.open && (engine.running || engine.stale) && engine.status === 'ready' && !engine.invalid

  const shown = store.ready || place.page !== 'home'
  useLayoutEffect(() => { if (shown) takeOver() }, [shown])
  const own = store.pools.some((p) => !p.id.startsWith('example'))
  useEffect(() => { if (store.ready) remember(own) }, [store.ready, own])

  useEffect(() => { document.title = pool && place.page === 'pool' ? `${pool.scenario.name}, G-PUGGs` : 'G-PUGGs: find the cheapest way to shorten your GPU queue' }, [pool, place.page])

  return (
    <div className="app">
      <Side page={place.page}>
        {store.pools.map((p) => (
          <li key={p.id}>
            <a className="nav" href={`#pool/${p.id}`} aria-current={place.pool === p.id ? 'page' : undefined}>
              <span>{p.scenario.name}</span>
              {busy && p.id === active && <small>{Math.round(engine.fraction * 100)}%</small>}
            </a>
          </li>
        ))}
      </Side>
      <div className="page">
        {moved && <Notice className="moved">
          G-PUGGs has a new address: <a href={`${moved}${/^#(models|pick)\//.test(location.hash) ? location.hash : ''}`}>{new URL(moved).host}</a>. Your pools are saved
          at this address and do not move by themselves. Use Back up on <a href="#">All pools</a>, then Restore there.
        </Notice>}
        {store.trouble && <Notice bad className="trouble">{store.trouble}</Notice>}
        {place.page === 'how' && <How />}
        {place.page === 'research' && <Research list={STUDIES} />}
        {place.page === 'pick' && <PickPage engine={engine} />}
        {place.page === 'models' && <ModelsPage engine={engine} />}
        {place.page === 'examples' && store.ready && <ExamplesPage store={store} />}
        {place.page === 'new' && store.ready && <NewPool store={store} engine={engine} />}
        {place.page === 'home' && store.ready && <Home store={store} />}
        {!store.ready && store.slow && ['examples', 'new', 'home', 'pool'].includes(place.page) && <main className="plain-page"><p role="status">Opening your saved pools.</p></main>}
        {place.page === 'pool' && store.ready && (pool
          ? <PoolPage key={pool.id} pool={pool} story={storyOf(pool.id)} tab={place.tab} store={store} engine={engine} session={session} demand={demand} setDemand={setDemand} />
          : missing && storyOf(place.pool!) ? <main className="plain-page"><p role="status">{missing === 'opening' ? 'Opening the example.' : missing}</p></main>
          : store.unread ? <main className="plain-page"><h1>Your saved pools could not be opened</h1><p>The browser did not give access to them. Nothing was deleted. Reload the page to try again.</p></main>
          : <main className="plain-page"><h1>This pool is not here</h1><p>It was deleted, or it was made in another browser. <a href="#">See all pools</a></p></main>)}
      </div>
    </div>
  )
}
