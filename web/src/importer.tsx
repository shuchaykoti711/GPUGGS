import { useState } from 'react'
import { count, percent } from './format'
import type { Engine } from './useEngine'
import type { LogInfo, Part, Scenario } from './types'
import { Button, buttonClass, CheckBoxItem, Choice, Fold, RadioGroup, RadioItem } from './ui'

export const SACCT = `sacct -a -X -P -S 2026-01-01 -E 2026-07-01 \\
  --format=JobIDRaw,User,Account,Partition,QOS,Submit,Eligible,Start,End,ElapsedRaw,Timelimit,State,AllocTRES,ReqTRES,AdminComment > jobs.txt`

export const NOT_MODELED = 'Slurm priorities, fairshare and node placement are not modeled. The backtest under Accuracy shows how much that matters for your log.'

type Ready = Extract<LogInfo, { error: null }>
type Imported = Extract<Scenario['workload'], { kind: 'import' }>

/** The command that writes a log, with a button to copy it. */
export function Command() {
  const [copied, setCopied] = useState(false)
  return <>
    <pre tabIndex={0}>{SACCT}</pre>
    <Button type="button" onClick={() => { void navigator.clipboard.writeText(SACCT).then(() => setCopied(true)) }}>{copied ? 'Copied' : 'Copy command'}</Button>
    <p className="note">AdminComment holds GPU use at sites that run Jobstats. Leave it out elsewhere.</p>
  </>
}

/** The jobs of a log that belong to the pool, and the most GPUs they used at once. Peak is null until everything is picked. */
export function chosenPart(info: Ready, w: Imported): { part: Part | undefined; done: boolean; peak: number | null } {
  const part = info.partitions.length === 1 ? info.partitions[0] : info.partitions.find((p) => p.name === w.partition)
  const done = !!part && (part.types.length < 2 || !!w.gpu_type) && (!part.slices.length || w.no_slices === true)
  return { part, done, peak: done ? (part.types.find((t) => t.name === w.gpu_type) ?? part).peak_gpus : null }
}

/** Partition, GPU type and slices. Each is asked only when the log leaves it open. */
export function WhichJobs({ info, w, pick }: { info: Ready; w: Imported; pick: (w: Imported) => void }) {
  const { part } = chosenPart(info, w)
  const sliced = part?.slices.reduce((n, x) => n + x.jobs, 0) ?? 0
  return <>
    {info.partitions.length > 1 && (
      <div className="field">
        <label htmlFor="partition">The log has {info.partitions.length} partitions. Which one matches the pool?</label>
        <Choice id="partition" value={w.partition ?? null} onChange={(partition) => pick({ kind: 'import', partition })} placeholder="Pick one" options={info.partitions.map((p) => [p.name, `${p.name || '(no name)'}, ${count(p.jobs)} jobs`])} />
      </div>
    )}
    {part && part.types.length > 1 && (
      <div className="field">
        <label htmlFor="gpu-type">The log has {part.types.length} GPU types. Which one is this pool?</label>
        <Choice id="gpu-type" value={w.gpu_type ?? null} onChange={(gpu_type) => pick({ ...w, gpu_type })} placeholder="Pick one" options={[...part.types.map((t) => [t.name, `${t.name}, ${count(t.jobs)} jobs`] as const), ['all', 'Combine them']]} />
        {w.gpu_type === 'all' ? <p className="problem">A free GPU of one type may not help a job that needs another, so these answers may be wrong.</p>
          : <small>G-PUGGs models one pool of the same GPU. Count only the GPUs of this type.</small>}
      </div>
    )}
    {part && sliced > 0 && (
      <div className="field">
        <p>{count(sliced)} jobs use a slice of a GPU ({part.slices.map((x) => x.name).join(', ')}). Slices are not modeled, and counting each as a whole GPU would be wrong.</p>
        <CheckBoxItem checked={w.no_slices === true} onChange={(on) => { const { no_slices: _, ...rest } = w; pick(on ? { ...rest, no_slices: true } : rest) }} label="Leave those jobs out" />
        <small>Count only the GPUs that are not cut into slices.</small>
      </div>
    )}
  </>
}

const NEEDED: Record<string, string> = { submit: 'When the job was submitted', start: 'When it started', end: 'When it ended', runtime_s: 'Run time in seconds', gpus: 'GPUs it used' }
/** Lets the person say which columns are which, and gives the file back with standard names. */
export function MatchColumns({ file, info, engine, done }: { file: File; info: LogInfo; engine: Engine; done: (file: File) => void }) {
  const [picked, setPicked] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState('')
  if (info.error === null || !info.found || !info.missing) return null
  const { found, missing } = info
  const time = missing.includes('runtime_s')
  const ask = [...missing.filter((x) => x !== 'runtime_s'), ...(time ? ['start', 'end', 'runtime_s'] : [])]
  const use = async () => {
    const log = (await file.text()).replace(/^\ufeff/, '').trimStart()
    const text = await engine.ask('look', JSON.stringify({ log, columns: picked }))
    if (text === null) return
    const got = JSON.parse(text) as LogInfo
    if (got.error !== null) return setProblem(got.error)
    done(new File([got.header!, log.slice(log.indexOf('\n'))], file.name))
  }
  return (
    <fieldset className="plain match">
      <legend>Which columns are these?</legend>
      {time && <p className="note">Pick both a start and an end, or a run time in seconds.</p>}
      {ask.map((x) => (
        <div className="field" key={x}><label htmlFor={`column-${x}`}>{NEEDED[x]}</label>
          <Choice id={`column-${x}`} value={picked[x] ?? null} placeholder="Pick a column" onChange={(name) => setPicked({ ...picked, [x]: name })} options={found.filter(Boolean).map((n) => [n, n])} /></div>
      ))}
      <Button type="button" disabled={!Object.keys(picked).length} onClick={() => void use()}>Use these columns</Button>
      {problem && <p className="problem" role="alert">{problem}</p>}
    </fieldset>
  )
}

/** Choose between synthetic jobs and a job log from this computer. */
export function WorkloadSource({ scenario: s, change, engine, synthetic, chooseLog, stored, reuseLog }: {
  scenario: Scenario; change: (s: Scenario) => void; engine: Engine; synthetic: Scenario['workload']
  chooseLog: (file: File) => void; stored: string | null; reuseLog: () => void
}) {
  const [own, setOwn] = useState(s.workload.kind === 'import')
  const [file, setFile] = useState<File | null>(null)
  const { log, readingLog, checked } = engine
  const info = log && log.error === null ? log : null
  const w: Imported = s.workload.kind === 'import' ? s.workload : { kind: 'import' }
  const peak = info && chosenPart(info, w).peak
  const q = s.workload.kind === 'import' && !readingLog && !engine.invalid ? checked?.quality : null
  const pick = (workload: Imported) => change({ ...s, workload })
  const source = (mine: boolean) => {
    setOwn(mine)
    if (!mine && s.workload.kind === 'import') change({ ...s, workload: synthetic })
    if (mine && info) pick(w)
  }
  return (
    <>
      <fieldset className="source">
        <legend className="hidden">Where jobs come from</legend>
        <RadioGroup aria-label="Jobs" value={own ? 'log' : 'describe'} onValueChange={(x) => source(x === 'log')}>
          <RadioItem value="describe" label="Describe my jobs" />
          <RadioItem value="log" label="Use my job log" />
        </RadioGroup>
      </fieldset>
      {own && <>
        <p className="note">Slurm or CSV. The file is stored in this browser with the pool and is not uploaded. Results never show user names.</p>
        <p className="note">{NOT_MODELED}</p>
        <label className={buttonClass()}>Choose file<input type="file" accept=".csv,.txt,.tsv,text/*" onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) { setFile(file); chooseLog(file) }
        }} /></label>
        {stored && !info && !readingLog && <Button onClick={reuseLog}>Use {stored}</Button>}
        {readingLog && <p className="note" role="status">Reading the file.</p>}
        {log?.error && <p className="problem" role="alert">This file cannot be used. {log.error}</p>}
        {file && log?.error && <MatchColumns key={file.name + file.size} file={file} info={log} engine={engine} done={(f) => { setFile(f); chooseLog(f) }} />}
        {info && s.workload.kind !== 'import' && !readingLog && info.partitions.length === 1 &&
          <Button onClick={() => pick(w)}>Use this log</Button>}
        {info && (s.workload.kind === 'import' || info.partitions.length > 1) && <WhichJobs info={info} w={w} pick={pick} />}
        {peak && peak !== s.pool.gpus && (
          <p className="note">At most {peak} GPUs were in use at once. The pool is set to {s.pool.gpus}.{' '}
            <button className="link" onClick={() => change({ ...s, pool: { ...s.pool, gpus: peak } })}>Use {peak}</button>
          </p>
        )}
        {q && (
          <div className="quality">
            <p>{count(q.rows_kept)} of {count(q.rows_read)} rows used, {q.first} to {q.last}, {q.full_weeks} full weeks. {percent(q.gpu_hours_dropped_share)} of GPU-hours dropped.</p>
            {!!q.left_out?.length && <p>Left out: {q.left_out.map((x) => `${count(x.jobs)} ${x.what}`).join('; ')}.</p>}
            {q.gave_up && <p>{q.gave_up.words}</p>}
            {q.warnings.map((w) => <p key={w}>{w}</p>)}
          </div>
        )}
        <Fold title="How to export a log">
          <p className="note">Slurm, with your own dates. Use at least 4 weeks, or 16 for a full reliability grade:</p>
          <Command />
          <p className="note">CSV needs a header with submit, gpus and runtime_s, or start and end in place of runtime_s. Optional: job_id, start, user, estimate_s, state, gpu_util, gpu_mem_gb, gpu_mem (average percent). Times are ISO 8601 or Unix seconds. Common other names, such as created_at and gpu_count, work too.</p>
        </Fold>
      </>}
    </>
  )
}
