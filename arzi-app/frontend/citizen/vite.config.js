import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The API serves the built app at /app. In development, Vite forwards /api to the backend.
export default defineConfig({
  base: '/app/',
  plugins: [react()],
  server: {
    port: 5175,
    host: true,
    proxy: { '/api': process.env.ARZI_API || 'http://localhost:8000' },
  },
})
