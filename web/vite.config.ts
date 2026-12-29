import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Relative paths, so the build works from any folder on GitHub Pages.
export default defineConfig({
  base: './',
  plugins: [react()],
  assetsInclude: ['**/*.whl'],
  worker: { format: 'es' },
  server: { fs: { allow: ['..'] } },      // the research page reads ../studies
})
