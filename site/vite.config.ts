import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// VITE_BASE is "/<repo>/" for a GitHub Pages project site, "/" for a custom domain.
export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [react()],
  worker: { format: 'es' },
  // A new id every build: data URLs carry it, so a deploy never shows data the browser cached from the last one.
  define: { __BUILD_ID__: JSON.stringify(Date.now().toString(36)) },
  build: {
    chunkSizeWarningLimit: 1200,
  },
  server: {
    proxy: process.env.VITE_PROXY_API ? { '/api': process.env.VITE_PROXY_API } : undefined,
  },
})
