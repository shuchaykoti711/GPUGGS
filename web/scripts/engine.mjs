// Builds the gpuggs wheel and copies the Pyodide runtime, so the app serves everything itself.
import { execFileSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = join(dirname(fileURLToPath(import.meta.url)), '..')
const root = join(web, '..')
const wheel = join(web, 'src/generated/gpuggs.whl')

const target = join(web, 'public/pyodide')
mkdirSync(target, { recursive: true })
for (const file of ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json'])
  copyFileSync(join(web, 'node_modules/pyodide', file), join(target, file))

const sources = ['pyproject.toml', ...readdirSync(join(root, 'src/gpuggs')).filter((f) => f.endsWith('.py')).map((f) => `src/gpuggs/${f}`)]
const newest = Math.max(...sources.map((f) => statSync(join(root, f)).mtimeMs))
if (existsSync(wheel) && statSync(wheel).mtimeMs > newest) {
  console.log('engine: wheel is up to date')
} else {
  const venv = join(root, '.venv/bin/python')
  const python = process.env.PYTHON ?? (existsSync(venv) ? venv : 'python3')
  const out = mkdtempSync(join(tmpdir(), 'gpuggs-'))
  try {
    execFileSync(python, ['-m', 'pip', 'wheel', root, '--no-deps', '-q', '-w', out], { stdio: 'inherit' })
    mkdirSync(dirname(wheel), { recursive: true })
    copyFileSync(join(out, readdirSync(out).find((f) => f.endsWith('.whl'))), wheel)
    console.log('engine: built wheel')
  } catch {
    console.error('engine: could not build the wheel. It needs Python 3.10 or newer with pip.\n'
      + "Create the virtual environment from docs/usage.md, or set PYTHON to a suitable interpreter.")
    process.exit(1)
  } finally {
    rmSync(out, { recursive: true, force: true })
  }
}
