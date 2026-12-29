import { useState } from 'react'
import { savePicture, type Picture } from './picture'

export function SaveImage({ name, disabled, picture }: { name: string; disabled?: boolean; picture: () => Picture }) {
  const [problem, setProblem] = useState('')
  const save = () => { setProblem(''); savePicture(name, picture()).catch((e) => setProblem((e as Error).message)) }
  return <p className="save-image"><button disabled={disabled} onClick={save}>Save image</button>{problem && <span className="problem" role="alert"> {problem}</span>}</p>
}
