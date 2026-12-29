// A small database inside the browser. Nothing here talks to a server.
const STORES = ['pools', 'runs', 'results', 'logs'] as const
export type Store = (typeof STORES)[number]
type Item = { id: string }

let opening: Promise<IDBDatabase> | null = null
const open = () => (opening ??= new Promise((resolve, reject) => {
  const request = indexedDB.open('gpuggs', 1)
  request.onupgradeneeded = () => STORES.forEach((s) => request.result.createObjectStore(s, { keyPath: 'id' }))
  request.onsuccess = () => {
    request.result.onversionchange = () => request.result.close()   // never block another tab
    resolve(request.result)
  }
  request.onerror = () => reject(request.error)
  setTimeout(() => reject(new Error('it did not answer, another tab may be holding it')), 15000)   // a busy computer can need several seconds
}))

async function use<T>(store: Store, mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open()
  return new Promise((resolve, reject) => {
    const t = db.transaction(store, mode)
    const request = work(t.objectStore(store))
    t.oncomplete = () => resolve(request.result)
    t.onerror = t.onabort = () => reject(t.error)
  })
}

export const all = <T extends Item>(store: Store) => use<T[]>(store, 'readonly', (s) => s.getAll())

// When storage is blocked, results and logs still last until the tab closes. The caller hears about the failure.
const memory = new Map<string, Item>()
export const get = <T extends Item>(store: Store, id: string) =>
  use<T | undefined>(store, 'readonly', (s) => s.get(id)).catch(() => memory.get(`${store}/${id}`) as T | undefined)
export async function put<T extends Item>(store: Store, item: T) {
  try { await use(store, 'readwrite', (s) => s.put(item)) } catch (e) { memory.set(`${store}/${item.id}`, item); throw e }
}
export async function remove(store: Store, id: string) {
  memory.delete(`${store}/${id}`)
  await use(store, 'readwrite', (s) => s.delete(id))
}
