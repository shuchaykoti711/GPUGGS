/** What a visitor sees first: the menu and the opening words. vite.config.ts also writes it into the HTML, so it shows before any script loads. */
import type { ReactNode } from 'react'
import { PugHead, PugOnRack } from './pug'
import { Button, buttonClass } from './ui'

export const SOURCE = 'https://github.com/shuchaykoti711/GPUGGS'

export function Side({ page, children }: { page: string; children?: ReactNode }) {
  const on = (x: string) => (page === x ? 'page' : undefined)
  return (
    <nav className="side" aria-label="Main">
      <a className="brand" href="#"><PugHead size={36} /><span>G-PUGGs</span></a>
      <a className="nav" href="#" aria-current={on('home')}>All pools</a>
      <ul>{children}</ul>
      <a className={buttonClass()} href="#new">New pool</a>
      <a className="nav last" href="#examples" aria-current={on('examples')}>Examples</a>
      <a className="nav" href="#research" aria-current={on('research')}>Research</a>
      <a className="nav" href="#how" aria-current={on('how')}>How it works</a>
      <small className="more">More tools</small>
      <a className="nav" href="#pick" aria-current={on('pick')}>Pick a model</a>
      <a className="nav" href="#models" aria-current={on('models')}>Balancing models</a>
      <a className="nav out" href={SOURCE} target="_blank" rel="noreferrer">Star on GitHub</a>
    </nav>
  )
}

export const Welcome = ({ opening, open }: { opening: boolean; open?: () => void }) => (
  <div className="welcome">
    <div>
      <h1>Find the cheapest way to shorten your GPU queue.</h1>
      <p>See why jobs are waiting, and which fix would help most, next to buying more GPUs. It is free to use without an account, and nothing is uploaded.</p>
      <div className="go">
        <Button look="main" size="large" disabled={opening} onClick={open}>{opening ? 'Opening' : 'Open an example report'}</Button>
        <a href="#examples">All examples</a>
      </div>
    </div>
    <PugOnRack gpus={8} load={0.7} />
  </div>
)

export const First = () => <div className="app"><Side page="home" /><div className="page"><main className="home"><Welcome opening={false} /></main></div></div>
