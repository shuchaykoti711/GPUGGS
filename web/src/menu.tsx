/** The dropdown from OpenUI, in a file of its own because ui.tsx loads it late. */
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './openui/Select'
import type { ChoiceProps } from './ui'

/** The menu may not have an empty value, and a Slurm partition may have no name, so each value gets a mark in front. */
export default function Menu({ value, options, onChange, placeholder, ...rest }: ChoiceProps) {
  return (
    <Select value={value === null ? '' : `=${value}`} onValueChange={(x) => { if (x) onChange(x.slice(1)) }}>
      <SelectTrigger {...rest}><SelectValue placeholder={placeholder} /></SelectTrigger>
      <SelectContent>{options.map(([x, words]) => <SelectItem key={x} value={`=${x}`}>{words}</SelectItem>)}</SelectContent>
    </Select>
  )
}
