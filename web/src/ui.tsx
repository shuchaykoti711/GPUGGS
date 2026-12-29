/** OpenUI's components with this app's defaults. The components themselves are in openui/, unchanged. */
import clsx from 'clsx'
import { ChevronDown } from 'lucide-react'
import { lazy, Suspense, useEffect, useState, type ComponentProps, type ReactNode } from 'react'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from './openui/Accordion'
import { Button as OpenButton } from './openui/Button'
import { Callout } from './openui/Callout'
import { Input as OpenInput } from './openui/Input'

export { CheckBoxItem } from './openui/CheckBoxItem'
export { RadioGroup } from './openui/RadioGroup'
export { RadioItem } from './openui/RadioItem'
export { ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow } from './openui/Table'
export { Tabs, TabsContent, TabsList, TabsTrigger } from './openui/Tabs'

type Look = 'normal' | 'main' | 'quiet' | 'danger'
const LOOKS = { normal: { variant: 'secondary' }, main: { variant: 'primary' }, quiet: { variant: 'tertiary' }, danger: { variant: 'primary', buttonType: 'destructive' } } as const

export const Button = ({ look = 'normal', size = 'small', ...rest }: ComponentProps<typeof OpenButton> & { look?: Look }) => <OpenButton {...LOOKS[look]} size={size} {...rest} />

/** The same look on a link or a file picker, which cannot be a button. */
export const buttonClass = (look: 'normal' | 'main' = 'normal', size: 'small' | 'large' = 'small') =>
  clsx('button openui-button-base', look === 'main' ? 'openui-button-base-primary' : 'openui-button-base-secondary', `openui-button-base-${size}`)

/** The first cell of a row, which names it. OpenUI has no part for this, so it is a header cell that looks like theirs. */
export const RowHead = ({ className, ...rest }: ComponentProps<'th'>) => <th scope="row" className={clsx('openui-table-cell', className)} {...rest} />

export const Notice = ({ bad, className, children, ...rest }: { bad?: boolean; className?: string; children: ReactNode }) =>
  <Callout variant={bad ? 'danger' : 'neutral'} role={bad ? 'alert' : undefined} className={clsx('notice', bad && 'bad', className)} description={children} {...rest} />

export const Input = (props: ComponentProps<typeof OpenInput>) => <OpenInput hasError={props['aria-invalid'] === true} {...props} />

/** A dropdown. OpenUI's menu is large, so it loads by itself, and a button of the same size holds its place. If it cannot load, the browser's own menu is used. */
const Menu = lazy(() => menu().catch(() => ({ default: ({ value, options, onChange, placeholder, ...rest }: ChoiceProps) => (
  <select className="openui-select-trigger openui-select-trigger-md" value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...rest}>
    {value === null && <option value="" disabled>{placeholder}</option>}
    {options.map(([x, words]) => <option key={x} value={x}>{words}</option>)}
  </select>
) })))
export const menu = () => import('./menu')
export interface ChoiceProps {
  value: string | null; options: readonly (readonly [value: string, words: string])[]; onChange: (value: string) => void; placeholder?: string; id?: string; 'aria-label'?: string
}
export const Choice = (props: ChoiceProps) => (
  <Suspense fallback={<button type="button" disabled className="openui-select-trigger openui-select-trigger-md" id={props.id} aria-label={props['aria-label']}>
    {props.options.find(([x]) => x === props.value)?.[1] ?? props.placeholder}<ChevronDown className="openui-select-trigger-icon" /></button>}>
    <Menu {...props} />
  </Suspense>
)

/** A section that folds. What was typed inside is kept while it is closed. It opens by itself when open turns true. */
export function Fold({ title, open = false, className, id, children }: { title: string; open?: boolean; className?: string; id?: string; children: ReactNode }) {
  const [now, setNow] = useState(open ? 'on' : '')
  useEffect(() => { if (open) setNow('on') }, [open])
  return (
    <Accordion type="single" collapsible value={now} onValueChange={setNow} className={clsx('fold', className)} id={id}>
      <AccordionItem value="on"><AccordionTrigger text={title} /><AccordionContent forceMount>{children}</AccordionContent></AccordionItem>
    </Accordion>
  )
}
