import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Send /api calls to the FastAPI backend, so the browser sees one origin.
    proxy: { '/api': process.env.EDUGREET_API || 'http://127.0.0.1:8000' },
  },
})
