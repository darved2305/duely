import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5210, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8010' } },
  build: {
    chunkSizeWarningLimit: 700,
    rolldownOptions: {
      output: {
        /* Libraries change less often than the app, so they are cached apart. */
        codeSplitting: { groups: [{ name: 'vendor', test: /node_modules\/(\.pnpm\/)?(react|react-dom|scheduler|react-router|motion|framer-motion|zustand|@tanstack)[@/]/ }] },
      },
    },
  },
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
})
