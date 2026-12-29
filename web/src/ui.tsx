/** OpenUI's components with this app's defaults. The components themselves are in openui/, unchanged. */
import clsx from 'clsx'
import type { ComponentProps, ReactNode } from 'react'
import './openui/table.css'
import './openui/button.css'
import './openui/iconButton.css'
import './openui/callout.css'
import './openui/checkBoxItem.css'
import './theme.css'
import { Button as OpenButton } from './openui/Button'
import { Callout } from './openui/Callout'

export { CheckBoxItem } from './openui/CheckBoxItem'
export { ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow } from './openui/Table'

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
