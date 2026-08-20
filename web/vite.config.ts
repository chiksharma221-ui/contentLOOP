import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // During `npm run dev`, Vite serves the frontend on its own port
    // while FastAPI runs separately on :8000 -- proxy /api/* so the
    // frontend code can just call relative paths ("/api/generate")
    // whether it's running against this dev proxy or, in production,
    // served from the same FastAPI origin (see api/main.py's
    // _mount_frontend). One code path, no environment-dependent base URL.
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
