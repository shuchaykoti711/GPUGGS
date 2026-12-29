import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/sofia-sans/wght.css'
import '@fontsource-variable/sofia-sans-extra-condensed/wght.css'
import './openui/table.css'
import './openui/button.css'
import './openui/iconButton.css'
import './openui/callout.css'
import './openui/checkBoxItem.css'
import './theme.css'
import { App } from './App'
import './style.css'

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
