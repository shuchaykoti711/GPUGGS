// A small database inside the browser. Nothing here talks to a server.
const STORES = ['pools', 'runs', 'results', 'logs'] as const
export type Store = (typeof STORES)[number]
type Item = { id: string }

let opening: Promise<IDBDatabase> | null = null
const open = () => (opening ??= new Promise((resolve, reject) => {
  const request = indexedDB.open('gpuggs', 1)
  request.onupgradeneeded = () => STORES.forEach((s) => request.result.createObjectStore(s, { keyPath: 'id' }))
  request.onsuccess = () => resolve(request.result)
  request.onerror = () => reject(request.error)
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
export const get = <T extends Item>(store: Store, id: string) => use<T | undefined>(store, 'readonly', (s) => s.get(id))
export const put = <T extends Item>(store: Store, item: T) => use(store, 'readwrite', (s) => s.put(item))
export const remove = (store: Store, id: string) => use(store, 'readwrite', (s) => s.delete(id))
