import react from '@vitejs/plugin-react'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { defineConfig, type Plugin } from 'vite'
import { First } from './src/first'

/** Puts the opening words and the styles into the HTML, so they show before any other file is here. */
const firstPage: Plugin = {
  name: 'first-page',
  apply: 'build',
  transformIndexHtml: {
    order: 'post',
    handler(html, { bundle }) {
      const css = Object.values(bundle!).find((x) => x.type === 'asset' && x.fileName.endsWith('.css'))
      if (css?.type !== 'asset') throw new Error('The build has no styles.')
      const link = new RegExp(`<link rel="stylesheet"[^>]*${css.fileName}[^>]*>`)
      if (!link.test(html) || !html.includes('<!--first-->')) throw new Error('index.html changed, so the first page cannot be put in.')
      delete bundle![css.fileName]
      // Addresses in the styles were relative to assets/.
      const styles = String(css.source).replaceAll('url(./', 'url(./assets/')
      return html.replace(link, () => `<style>${styles}</style>`).replace('<!--first-->', () => renderToStaticMarkup(createElement(First)))
    },
  },
}

// Relative paths, so the build works from any folder on GitHub Pages.
export default defineConfig({
  base: './',
  plugins: [react(), firstPage],
  assetsInclude: ['**/*.whl'],
  worker: { format: 'es' },
  server: { fs: { allow: ['..'] } },      // the research page reads ../studies
})
