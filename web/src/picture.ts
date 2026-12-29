import { cutoffOf, rate, short, leadOf } from './format'
import type { ChoiceInputs, ChoiceResult } from './choice'
import type { PickResult } from './pick'
import type { View } from './types'

// A result as a picture to share. It is drawn on a canvas in this tab and saved as a file. Nothing is sent anywhere.

export const WIDE = 1200, HIGH = 675
const EDGE = 56, TEXT = "'Sofia Sans Variable', sans-serif", DISPLAY = "'Sofia Sans Extra Condensed Variable', 'Arial Narrow', sans-serif"
type Draw = (c: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) => void
export interface Picture { tool: string; action: string; assumes: string; fact: string; /** Where the numbers come from. */ tag: string; chart: Draw }

/** Break text into lines no wider than most. */
export function wrap(text: string, most: number, width: (s: string) => number) {
  const lines: string[] = []
  for (const word of text.split(' ')) {
    const longer = lines.length ? `${lines.at(-1)} ${word}` : word
    if (lines.length && width(longer) <= most) lines[lines.length - 1] = longer
    else lines.push(word)
  }
  return lines
}

const ink = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
/** What the browser makes of a CSS color, since a canvas cannot read variables. */
function solid(css: string) {
  const probe = document.body.appendChild(document.createElement('i'))
  probe.style.color = css
  const got = getComputedStyle(probe).color
  probe.remove()
  return got
}
function put(c: CanvasRenderingContext2D, text: string, x: number, y: number, font: string, color: string, align: CanvasTextAlign = 'left', most?: number) {
  c.font = font; c.fillStyle = color; c.textAlign = align
  c.fillText(text, x, y, most)
}
/** Text in a box, as large as fits. Returns where it ends. */
function block(c: CanvasRenderingContext2D, text: string, x: number, y: number, w: number, h: number, face: string, sizes: [number, number], color: string, gap = 1.12) {
  let size = sizes[0], lines: string[] = []
  for (; ; size -= 2) {
    c.font = face.replace('SIZE', `${size}px`)
    lines = wrap(text, w, (s) => c.measureText(s).width)
    if (lines.length * size * gap <= h || size <= sizes[1]) break
  }
  lines.forEach((line, i) => put(c, line, x, y + size * (.85 + i * gap), c.font, color))
  return y + lines.length * size * gap
}

/** One cell of a grid on whole pixels, so neighbors leave no seam. */
function fillCell(c: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, col: number, row: number, padX = 0, padY = 0) {
  const at = (from: number, size: number, i: number) => Math.round(from + size * i)
  c.fillRect(at(x, w, col) + padX, at(y, h, row) + padY, at(x, w, col + 1) - at(x, w, col) - padX, at(y, h, row + 1) - at(y, h, row) - padY)
}

export async function draw(p: Picture) {
  await Promise.all([`700 40px ${DISPLAY}`, `400 20px ${TEXT}`, `600 20px ${TEXT}`].map((f) => document.fonts.load(f)))
  const canvas = document.createElement('canvas')
  canvas.width = WIDE; canvas.height = HIGH
  const c = canvas.getContext('2d')!
  c.fillStyle = ink('--page'); c.fillRect(0, 0, WIDE, HIGH)
  const soft = ink('--ink-2'), left = 500
  put(c, p.tool, EDGE, 76, `600 22px ${TEXT}`, soft)
  put(c, p.tag, WIDE - EDGE, 76, `600 22px ${TEXT}`, ink('--accent'), 'right', 700)
  let y = block(c, p.action, EDGE, 118, left, 236, `700 SIZE ${DISPLAY}`, [64, 30], ink('--ink')) + 16
  y = block(c, p.assumes, EDGE, y, left, 120, `400 SIZE ${TEXT}`, [22, 16], ink('--ink'), 1.35) + 14
  block(c, p.fact, EDGE, y, left, Math.max(40, 590 - y), `400 SIZE ${TEXT}`, [20, 15], soft, 1.35)
  p.chart(c, 620, 118, WIDE - EDGE - 620, 460)
  put(c, 'gpuggs.pages.dev', EDGE, HIGH - 38, `600 24px ${TEXT}`, ink('--accent'))
  return canvas
}

export async function savePicture(name: string, p: Picture) {
  const canvas = await draw(p)
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/png'))
  if (!blob) throw new Error('This browser could not make the picture.')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `gpuggs-${name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'result'}.png`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

/** The best option by demand and value of an hour, as on the Overview tab. */
export const optionMap = (view: View, k: number, colors: Record<string, number>): Draw => (c, x, y, w, h) => {
  const kinds = Object.fromEntries(view.options.map((o) => [o.id, o.kind])), soft = ink('--ink-2')
  const top = y + 62, side = 62, wide = (w - side) / view.scenarios.length, high = Math.min(64, (h - 62) / view.v_grid.length)
  put(c, 'Best move, by demand and value of an hour', x, y + 16, `600 20px ${TEXT}`, ink('--ink'))
  view.scenarios.forEach((s, i) => put(c, s.multiplier === 1 ? 'Today' : s.name, x + side + (i + .5) * wide, top - 12, `500 17px ${TEXT}`, soft, 'center', wide - 6))
  view.v_grid.forEach((v, row) => {
    put(c, rate(v), x + side - 12, top + (row + .5) * high + 6, `500 17px ${TEXT}`, soft, 'right', side - 12)
    view.scenarios.forEach((s, col) => {
      const best = leadOf(s.cells[row]), at = [x + side + col * wide, top + row * high] as const
      const sameLeft = col > 0 && leadOf(view.scenarios[col - 1].cells[row]) === best, sameAbove = row > 0 && leadOf(s.cells[row - 1]) === best
      c.fillStyle = best ? solid(`color-mix(in srgb, var(${colors[best] ? `--series-${colors[best]}` : '--series-keep'}) 52%, var(--page))`) : ink('--surface')
      fillCell(c, x + side, top, wide, high, col, row, sameLeft ? 0 : 2, sameAbove ? 0 : 2)
      const now = s.multiplier === 1 && row === k
      if (now || (!sameLeft && !sameAbove)) put(c, best ? short(best, kinds[best]) : 'None', at[0] + 9, at[1] + 26, `600 16px ${TEXT}`, best ? ink('--ink') : soft, 'left', wide - 14)
    })
  })
  const today = view.scenarios.findIndex((s) => s.multiplier === 1)
  if (today >= 0) { c.strokeStyle = ink('--ink'); c.lineWidth = 2.5; c.strokeRect(x + side + today * wide + 3, top + k * high + 3, wide - 5, high - 5) }
  if (view.scenarios.some((s) => s.cells.some((cell) => !cell.best))) put(c, `None means no option stays below ${Math.round(cutoffOf(view) * 100)}% busy.`, x + side, top + view.v_grid.length * high + 26, `400 15px ${TEXT}`, soft)
}

/** The best model for each number of tasks and energy limit. fill gives a cell's CSS color. */
export const modelMap = ({ map, models }: ChoiceResult, { limits }: ChoiceInputs, fill: (cell: [number, number][]) => string): Draw => (c, x, y, w, h) => {
  const soft = ink('--ink-2'), { cells, wide, high, most_tasks, most_energy } = map
  if (!cells) return void block(c, map.why ?? '', x, y, w, h, `400 SIZE ${TEXT}`, [20, 16], soft, 1.35)
  put(c, 'Best model at each limit', x, y + 16, `600 20px ${TEXT}`, ink('--ink'))
  const used = [...new Set(cells.flatMap((cell) => cell.map(([j]) => j)))].sort((a, b) => a - b)
  const names = used.map((j) => [models[j].label, `--series-${j + 1}`])
  if (cells.some((cell) => cell.reduce((a, [, share]) => a + share, 0) < .995)) names.push(['Left undone', '--bay'])
  names.forEach(([name, color], i) => {
    c.fillStyle = ink(color); c.fillRect(x, y + 36 + i * 24, 13, 13)
    put(c, name, x + 22, y + 48 + i * 24, `400 17px ${TEXT}`, ink('--ink'), 'left', w - 22)
  })
  const side = 76, top = y + 48 + names.length * 24, right = w - side - 22, down = h - (top - y) - 62
  cells.forEach((cell, i) => {
    c.fillStyle = solid(fill(cell))
    fillCell(c, x + side, top, right / wide, down / high, i % wide, Math.floor(i / wide))
  })
  const n = (v: number) => v.toLocaleString('en-US', { maximumFractionDigits: v >= 100 ? 0 : 1 })
  for (const t of [0, .5, 1]) {
    put(c, n(t * most_tasks), x + side + t * right, top + down + 24, `400 16px ${TEXT}`, soft, 'center')
    put(c, n(t * most_energy / 3.6), x + side - 10, top + t * down + 6, `400 16px ${TEXT}`, soft, 'right')
  }
  put(c, 'Tasks a day', x + side + right / 2, top + down + 52, `400 16px ${TEXT}`, soft, 'center')
  c.save(); c.translate(x + 14, top + down / 2); c.rotate(-Math.PI / 2); put(c, 'Energy limit, kWh a day', 0, 0, `400 16px ${TEXT}`, soft, 'center'); c.restore()
  if (limits.tasks !== null && limits.energy !== null) {
    c.beginPath(); c.arc(x + side + limits.tasks / most_tasks * right, top + limits.energy / most_energy * down, 8, 0, 7)
    c.fillStyle = ink('--ink'); c.fill(); c.lineWidth = 3; c.strokeStyle = ink('--page'); c.stroke()
  }
}

/** How the tasks are shared out, and the likely range of each score. */
export const planChart = ({ models, counts, undone }: PickResult): Draw => (c, x, y, w) => {
  const soft = ink('--ink-2'), all = counts.reduce((a, b) => a + b, undone), n = (v: number) => v.toLocaleString('en-US')
  put(c, 'The plan', x, y + 16, `600 20px ${TEXT}`, ink('--ink'))
  let from = x
  const parts = [...models.map((m, j) => [m.name, counts[j], `--series-${j + 1}`] as const), ['Left undone', undone, '--bay'] as const].filter(([, k]) => k)
  parts.forEach(([, k, color]) => {
    const to = from + w * k / all
    c.fillStyle = ink(color); c.fillRect(from, y + 34, Math.max(2, to - from - 2), 40)
    from = to
  })
  parts.forEach(([name, k, color], i) => {
    c.fillStyle = ink(color); c.fillRect(x, y + 94 + i * 26, 13, 13)
    put(c, `${name}: ${n(k)}`, x + 22, y + 106 + i * 26, `400 18px ${TEXT}`, ink('--ink'), 'left', w - 22)
  })
  const top = y + 94 + parts.length * 26 + 44
  put(c, 'Likely range of each score', x, top, `600 20px ${TEXT}`, ink('--ink'))
  const gap = Math.min(56, (y + 460 - top - 10) / models.length)
  models.forEach((m, j) => {
    const row = top + 28 + j * gap, whole = Math.round
    put(c, m.name, x, row, `400 17px ${TEXT}`, ink('--ink'), 'left', w - 210)
    put(c, `${whole(m.rate * 100)}%, likely ${whole(m.low * 100)}% to ${whole(m.high * 100)}%`, x + w, row, `400 17px ${TEXT}`, soft, 'right', 205)
    c.fillStyle = ink('--bay'); c.fillRect(x, row + 12, w, 8)
    c.fillStyle = ink(`--series-${j + 1}`); c.fillRect(x + w * m.low, row + 12, w * (m.high - m.low), 8)
    c.beginPath(); c.arc(x + w * m.rate, row + 16, 8, 0, 7); c.fillStyle = ink('--ink'); c.fill()
  })
}
