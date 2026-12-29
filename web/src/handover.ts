/** From the page written into the HTML to the running app. index.html has the other half. */
const shell = () => document.getElementById('first')

/** Someone pressed the main button before the app was there. */
export const pressedEarly = () => shell()?.dataset.pressed === 'yes'

export function takeOver() {
  shell()?.remove()
  document.getElementById('root')!.hidden = false
}

/** Next time, people with pools of their own should not see the welcome flash by. */
export const remember = (own: boolean) => { try { if (own) localStorage.setItem('gpuggs-own', 'yes'); else localStorage.removeItem('gpuggs-own') } catch { /* storage is blocked */ } }

let done = () => {}
/** Settles once the example behind the main button is here. The simulator and everything else wait for it. */
export const calm = new Promise<void>((resolve) => { done = resolve })
if (typeof location === 'undefined' || location.hash.length > 1) done()
else addEventListener('hashchange', done, { once: true })
export const settle = (first: Promise<unknown>) => void first.catch(() => {}).then(done)
