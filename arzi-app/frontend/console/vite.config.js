import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The API serves the built console at /console. In development, Vite forwards /api to the backend.
export default defineConfig({
  base: '/console/',
  plugins: [react()],
  server: {
    port: 5174,
    proxy: { '/api': process.env.ARZI_API || 'http://localhost:8000' },
  },
})
