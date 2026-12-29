import { useState } from 'react'
import { count, percent } from './format'
import type { Engine } from './useEngine'
import type { Scenario } from './types'
import { Button, buttonClass } from './ui'

const SACCT = `sacct -a -X -P -S 2026-01-01 -E 2026-07-01 \\
  --format=JobIDRaw,User,Account,Partition,QOS,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES,AdminComment > jobs.txt`

export const NOT_MODELED = 'Slurm priorities, fairshare and node placement are not modeled. The backtest under Accuracy shows how much that matters for your log.'

/** Choose between synthetic jobs and a job log from this computer. */
export function WorkloadSource({ scenario: s, change, engine, synthetic, chooseLog, stored, reuseLog }: {
  scenario: Scenario; change: (s: Scenario) => void; engine: Engine; synthetic: Scenario['workload']
  chooseLog: (file: File) => void; stored: string | null; reuseLog: () => void
}) {
  const [own, setOwn] = useState(s.workload.kind === 'import')
  const [copied, setCopied] = useState(false)
  const { log, readingLog, checked } = engine
  const info = log && log.error === null ? log : null
  const partition = s.workload.kind === 'import' ? s.workload.partition : undefined
  const chosen = info && (info.partitions.length === 1 ? info.partitions[0] : info.partitions.find((p) => p.name === partition))
  const q = s.workload.kind === 'import' && !readingLog && !engine.invalid ? checked?.quality : null
  const pick = (name?: string) => change({ ...s, workload: name === undefined ? { kind: 'import' } : { kind: 'import', partition: name } })
  const source = (mine: boolean) => {
    setOwn(mine)
    if (!mine && s.workload.kind === 'import') change({ ...s, workload: synthetic })
    if (mine && info) pick(info.partitions.length === 1 ? undefined : partition)
  }
  return (
    <>
      <fieldset className="source">
        <legend className="hidden">Where jobs come from</legend>
        <label className="check"><input type="radio" name="source" checked={!own} onChange={() => source(false)} /> Describe my jobs</label>
        <label className="check"><input type="radio" name="source" checked={own} onChange={() => source(true)} /> Use my job log</label>
      </fieldset>
      {own && <>
        <p className="note">Slurm or CSV. The file is stored in this browser with the pool and is not uploaded. Results never show user names.</p>
        <p className="note">{NOT_MODELED}</p>
        <label className={buttonClass()}>Choose file<input type="file" accept=".csv,.txt,.tsv,text/*" onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) chooseLog(file)
        }} /></label>
        {stored && !info && !readingLog && <Button onClick={reuseLog}>Use {stored}</Button>}
        {readingLog && <p className="note" role="status">Reading the file.</p>}
        {log?.error && <p className="problem" role="alert">This file cannot be used. {log.error}</p>}
        {info && s.workload.kind !== 'import' && !readingLog && info.partitions.length === 1 &&
          <Button onClick={() => pick()}>Use this log</Button>}
        {info && info.partitions.length > 1 && (
          <div className="field">
            <label htmlFor="partition">Partition that matches the pool</label>
            <select id="partition" value={partition ?? ''} onChange={(e) => pick(e.target.value)}>
              <option value="" disabled>Pick one</option>
              {info.partitions.map((p) => <option key={p.name} value={p.name}>{p.name || '(no name)'}, {count(p.jobs)} jobs</option>)}
            </select>
          </div>
        )}
        {chosen?.peak_gpus && chosen.peak_gpus !== s.pool.gpus && (
          <p className="note">At most {chosen.peak_gpus} GPUs were in use at once. The pool is set to {s.pool.gpus}.{' '}
            <button className="link" onClick={() => change({ ...s, pool: { ...s.pool, gpus: chosen.peak_gpus! } })}>Use {chosen.peak_gpus}</button>
          </p>
        )}
        {q && (
          <div className="quality">
            <p>{count(q.rows_kept)} of {count(q.rows_read)} rows used, {q.first} to {q.last}, {q.full_weeks} full weeks. {percent(q.gpu_hours_dropped_share)} of GPU-hours dropped.</p>
            {Object.keys(q.dropped).length > 0 && <p>Dropped: {Object.entries(q.dropped).map(([k, n]) => `${k} (${count(n)})`).join(', ')}.</p>}
            {q.warnings.map((w) => <p key={w}>{w}</p>)}
          </div>
        )}
        <details>
          <summary>How to export a log</summary>
          <p className="note">Slurm, with your own dates. Use at least 4 weeks, or 16 for a full reliability grade:</p>
          <pre tabIndex={0}>{SACCT}</pre>
          <Button onClick={() => { void navigator.clipboard.writeText(SACCT).then(() => setCopied(true)) }}>{copied ? 'Copied' : 'Copy command'}</Button>
          <p className="note">AdminComment holds GPU use at sites that run Jobstats. Leave it out elsewhere.</p>
          <p className="note">CSV needs a header with submit, gpus and runtime_s, or start and end in place of runtime_s. Optional: job_id, start, user, estimate_s, state, gpu_util, gpu_mem_gb, gpu_mem (average percent). Times are ISO 8601 or Unix seconds.</p>
        </details>
      </>}
    </>
  )
}
