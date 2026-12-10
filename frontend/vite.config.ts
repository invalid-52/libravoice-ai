import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  server: {
    proxy: Object.fromEntries(['/api', '/health', '/docs', '/openapi.json', '/ws'].map(path => [
      path, { target: 'http://127.0.0.1:8000', ws: path === '/ws' },
    ])),
  },
  plugins: [react(), tailwindcss()],
})
